from copy import deepcopy
from datetime import date, datetime
from uuid import uuid4

import psycopg
import pytest
from helpers import restore_database, send
from test_fixing_api import confirm, manual, upload
from test_irs_workflow import PREVIEW, create_draft, trade_input
from workflow import EXAMPLES, ok

from pyquant import cli, db, irs, irs_curves, trades, worker
from pyquant.overnight import coupon_period, price_irs, term_observation
from pyquant.reference import TERM_BUILD, TERM_INDEX, TERM_REF

TRADE = "2024-12-27"
BEFORE = "2024-12-30"
RESET = "2024-12-31"
REGULAR = "2025-03-03"
STUB = "2025-03-28"
DISCOUNT = "JPY_TERM_DISCOUNT"
FULL = "JPY_TERM_3M"
D = "JPY_DISCOUNT"
Q = "SYN_TERM_3M_FORECAST"


def at(day, time="12:00"):
    return f"{day}T{time}+09:00"


@pytest.fixture
def term(flow, seed_stage):
    flow.clock.write_text(at(TRADE, "08:00"))
    for _ in range(2):
        cli.seed("http://testserver", 2, "term-irs")
    (ref,) = flow.get("/reference-sets?set_key=JPY_TERM")["items"]
    settings = {
        s["setting_key"]: s["setting_id"]
        for s in flow.get("/settings")["items"]
        if s["ref_id"] == ref["ref_id"]
    }
    assert set(settings) == {DISCOUNT, FULL, "TERM_IRS", "JPY_TERM_EXEC"}
    return settings | {"ref_id": ref["ref_id"]}


def terms(term, stub=False):
    body = trade_input(term)
    body.update(trade_date=TRADE, effective_from=at(TRADE, "00:00"))
    fixed = body["terms"]["fixed_leg"]
    floating = body["terms"]["float_leg"]
    fixed["rate"] = "0.03"
    floating.update(index_id="SYN-TERM", tenor="3M")
    for leg in (fixed, floating):
        leg["schedule"].update(
            start="2025-01-02", end="2025-04-02", rule_key="SYN-360-P0"
        )
        if stub:
            leg["schedule"].update(
                end="2025-05-02", frequency="3M", roll_day=2, stub="SHORT_FINAL"
            )
    if stub:
        floating["stub_rate_rule"] = "REGULAR_TENOR"
    return body


def commit(f, body):
    path, draft = create_draft(f, body)
    preview = f.post(path + "/preview")
    t = f.post(path + "/commit", {"draft_token": draft["draft_token"]})
    assert t["payments"] == preview["payments"]
    return t


def fixing_draft(f, term, *, previous=None, value="4.5", early=False):
    if previous or early:
        day, time = (RESET, "10:55") if early else (REGULAR, "12:45")
        f.clock.write_text(at(day, time))
        body = manual(
            term["ref_id"],
            index_id="SYN-TERM",
            tenor="3M",
            observation_date=RESET,
            value=value,
            unit="%",
            published_at=at(day, "10:50" if early else "12:30"),
            previous_version_id=previous,
            reason="合成公表値の訂正",
        )
    else:
        f.clock.write_text(at(RESET, "11:04"))
        batch = ok(
            upload(
                f.client, term["ref_id"], (EXAMPLES / "term_fixing.csv").read_bytes()
            ),
            202,
        )
        f.tick("FIXING_IMPORT")
        body = {
            "import_id": batch["import_id"],
            "row_no": 2,
            "previous_version_id": None,
        }
    return f.post("/fixing-versions", body, 201)


def fixing(f, term, *, previous=None, value="4.5", early=False):
    draft = fixing_draft(f, term, previous=previous, value=value, early=early)
    if not early:
        f.clock.write_text(at(REGULAR, "13:00") if previous else at(RESET, "11:05"))
    return ok(confirm(f.client, draft, previous))["fixing_version_id"]


def market(f, term, day, scope=FULL, *, rate="5", partial=False, expected_error=None):
    f.clock.write_text(at(day, "09:30"))
    if day in (REGULAR, STUB):
        file = "term_discount.csv" if day == REGULAR else "term_market.csv"
        content = (EXAMPLES / file).read_text()
    else:
        ois = (
            "OIS-1230-0402,3.964160369749505"
            if day == BEFORE
            else "OIS-1231-0402,4.007246711956973"
        )
        content = f"quote_id,value,unit,observed_at,source\n{ois},%,{at(day, '09:00:00')},SYNTHETIC\n"
        if scope == FULL:
            content += f"TERM-0102-0402,{rate},%,{at(day, '09:00:00')},SYNTHETIC\n"
    if day == STUB and expected_error == "INVALID_FRA":
        content = content.replace("TERM-0402-0702", "TERM-0102-0402")
    resp = f.client.post(
        "/api/v1/imports",
        files={"file": ("term.csv", content)},
        data={"market_date": day, "build_setting_id": term[scope]},
        headers={"X-Operation-Id": str(uuid4())},
    )
    path = "/imports/" + ok(resp, 202)["import_id"]
    f.tick("IMPORT")
    decisions = f.adopt(f.get(path))
    m = f.post(
        "/markets",
        {
            "market_date": day,
            "scope": scope,
            "ref_id": term["ref_id"],
            "observation_cutoff": at(day, "09:00"),
            "fixing_cutoff": at(day, "09:00"),
            "build_setting_id": term[scope],
            "decision_ids": decisions,
        },
        201,
    )
    path = "/markets/" + m["market_id"]
    if partial:
        m = f.build(m, [D])
        assert m["state"] == "DRAFT"
        f.post(
            path + "/lock",
            {"expected_revision": m["revision"], "qa_id": str(uuid4())},
            409,
        )
    m = f.build(m, [Q] if partial else [D, Q] if scope == FULL else [D])
    if expected_error:
        (attempt,) = m["build_attempts"]
        assert (m["state"], attempt["status"]) == ("BUILD_FAILED", "FAILED")
        assert all(
            word in attempt["reason"]
            for word in (expected_error, day, Q, "TERM-0102-0402")
        )
        with db.session() as c:
            assert not c.execute(
                "SELECT FROM artifact WHERE build_attempt_id=%s",
                (attempt["build_attempt_id"],),
            ).fetchone()
        assert all(not a["artifact_id"] for a in m["components"])
        return m
    assert m["state"] == "QA_PENDING", m["build_attempts"]
    assert all(not a["fixing_count"] for a in m["components"])
    qa = f.post(path + "/qa", {"expected_revision": m["revision"]}, 201)
    assert len(qa["checks"]) == len(decisions) and qa["passed"]
    assert all(abs(c["residual"]) <= 1e-6 for c in qa["checks"])
    return f.post(
        path + "/lock", {"expected_revision": m["revision"], "qa_id": qa["qa_id"]}
    )


def inputs(f, term, trade, day, scope=FULL):
    f.clock.write_text(at(day))
    return {
        "valuation_date": day,
        "trade_ids": [trade["trade_id"]],
        "trade_as_of": at(day),
        "trade_record_cutoff": at(day),
        "market_cutoff": at(day),
        "fixing_cutoff": at(day),
        "ref_as_of": at(day),
        "ref_id": term["ref_id"],
        "market": {"mode": "LATEST", "scope": scope},
        "pricing_setting_id": term["TERM_IRS"],
        "execution_setting_id": term["JPY_TERM_EXEC"],
        "report_ccy": "JPY",
    }


def run(f, body, expected):
    ctx = f.post("/contexts/pv", body)
    job = f.post("/jobs/pv", {"context_id": ctx["context_id"]}, 202)
    f.tick("EVAL")
    r = f.get("/jobs/" + job["job_id"] + "/pv")
    assert r["report_total"] == pytest.approx(expected, rel=0, abs=1e-7), r
    assert r["items"][0]["model"] == "TERM_IRS"
    return ctx, job["job_id"], r["items"][0]["cashflows"]


def preview(f, body):
    return f.post(PREVIEW, {"purpose": "PV", "conditions": body})


def test_stub_and_lineage(flow, term):
    f = flow
    t = commit(f, terms(term, True))
    other = market(f, term, BEFORE)
    f1 = fixing(f, term)
    overnight = manual(
        term["ref_id"], observation_date=RESET, published_at=at("2025-01-01", "10:00")
    )
    f.clock.write_text(at("2025-01-01", "10:05"))
    draft = f.post("/fixing-versions", overnight, 201)
    on_id = ok(confirm(f.client, draft))["fixing_version_id"]
    m = market(f, term, STUB, partial=True)
    body = inputs(f, term, t, STUB)
    report = preview(f, body)
    assert [r["status"] for r in report["items"]] == ["ACTUAL", "FORECAST"]
    (use,) = report["items"][1]["uses"]
    assert (use["index_value_date"], use["index_maturity_date"], use["days"]) == (
        "2025-04-02",
        "2025-07-02",
        30,
    )
    ctx, job, cf = run(f, body, 3321.41316987)
    (member,) = f.get("/fixing-sets/" + ctx["fixing_set_id"])["members"]
    assert member["fixing_version_id"] == f1
    assert len(cf) == 4
    assert cf[0]["discount_factor"] == pytest.approx(0.99 ** (5 / 35), abs=1e-10, rel=0)
    assert [x["discounted_amount"] for x in cf[2:]] == pytest.approx([-2475, 3300])
    (obs,) = cf[3]["observations"]
    assert (obs["observation_date"], obs["next_business_date"]) == (
        "2025-03-31",
        "2025-04-01",
    )
    assert obs["forecast_from_date"] == obs["index_value_date"] == "2025-04-02"
    assert obs["forecast_to_date"] == obs["index_maturity_date"] == "2025-07-02"
    curve = next(a for a in m["components"] if a["component_key"] == Q)
    assert (obs["forecast_artifact_id"], obs["build_attempt_id"]) == (
        curve["artifact_id"],
        curve["build_attempt_id"],
    )
    assert curve["inputs"][0]["raw_line"].startswith("TERM-0402-0702,4,%")
    with db.session() as c:
        for market_data, key in [(m, D), (other, Q)]:
            bad = next(
                a["artifact_id"]
                for a in market_data["components"]
                if a["component_key"] == key
            )
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(
                    "UPDATE pv_observation SET forecast_artifact_id=%s WHERE job_id=%s AND period_no=2",
                    (bad, job),
                )
        # Same observation date, but SYN-ON/ON is not the contract index.
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                "UPDATE pv_observation SET fixing_version_id=%s WHERE job_id=%s AND period_no=1",
                (on_id, job),
            )
        # A genuine member of the same snapshot cannot price a different reset.
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                """UPDATE pv_observation SET forecast_artifact_id=NULL,fixing_set_id=%s,
                     fixing_version_id=%s WHERE job_id=%s AND period_no=2""",
                (ctx["fixing_set_id"], f1, job),
            )


def test_prediction_deadline(flow, term):
    f = flow
    t = commit(f, terms(term))
    fixed, floating = t["payments"]
    assert float(fixed["amount"]) == -7500 and floating["amount"] is None
    (obs,) = floating["observations"]
    assert (
        obs["observation_date"] == RESET and obs["next_business_date"] == "2025-01-01"
    )
    assert obs["tenor"] == "3M"
    market(f, term, BEFORE, DISCOUNT)
    err = f.post("/contexts/pv", inputs(f, term, t, BEFORE, DISCOUNT), 422)
    assert (err["code"], err["index_id"], err["tenor"]) == (
        "MISSING_CURVE",
        "SYN-TERM",
        "3M",
    )
    market(f, term, BEFORE)
    body = inputs(f, term, t, BEFORE)
    ctx, _, cashflows = run(f, body, 4950)
    assert f.get("/fixing-sets/" + ctx["fixing_set_id"])["members"] == []
    assert cashflows[1]["amount"] == pytest.approx(12500)
    market(f, term, RESET)
    body = inputs(f, term, t, RESET)
    for clock, status in [
        ("10:59:59.999999", "FORECAST"),
        ("11:00", "MISSING"),
        ("11:04", "MISSING"),
    ]:
        body["fixing_cutoff"] = at(RESET, clock)
        (item,) = preview(f, body)["items"]
        assert item["status"] == status
        assert item["uses"][0]["index_maturity_date"] == "2025-04-02"
        if status == "MISSING":
            assert f.post("/contexts/pv", body, 422)["code"] == "MISSING_FIXING"
    draft = fixing_draft(f, term)
    assert preview(f, body)["items"][0]["status"] == "MISSING"
    assert f.post("/contexts/pv", body, 422)["code"] == "MISSING_FIXING"
    f.clock.write_text(at(RESET, "11:05"))
    f1 = ok(confirm(f.client, draft, None))["fixing_version_id"]
    assert preview(f, body)["items"][0]["status"] == "MISSING"
    body["fixing_cutoff"] = at(RESET, "11:05")
    assert preview(f, body)["items"][0]["fixing_version_id"] == f1
    run(f, body, 2475)


def test_actual_and_replay(flow, term, pgserver, tmp_path, monkeypatch):
    f = flow
    t = commit(f, terms(term))
    u = commit(f, terms(term, True))
    f1 = fixing(f, term)
    m = market(f, term, REGULAR, DISCOUNT)
    body = inputs(f, term, t, REGULAR, DISCOUNT)
    both = body | {"trade_ids": [t["trade_id"], u["trade_id"]]}
    a, b = preview(f, both)["items"]
    assert (len(a["uses"]), a["status"], len(b["uses"]), b["status"]) == (
        2,
        "ACTUAL",
        1,
        "FORECAST",
    )
    assert f.post("/contexts/pv", both, 422)["code"] == "MISSING_CURVE"
    for field in ("pricing_setting_id", "execution_setting_id", "ref_id"):
        other = {
            "pricing_setting_id": "PRICING",
            "execution_setting_id": "EXECUTION",
            "ref_id": "ref_id",
        }[field]
        bad = body | {field: f.seed[other]}
        assert f.post(PREVIEW, {"purpose": "PV", "conditions": bad}, 422)["code"] in (
            "INVALID_SETTING",
            "INVALID_REFERENCE",
        )
        f.post("/contexts/pv", bad, 422)
    with db.session() as c:
        for table in ("context", "evaluation"):
            assert not c.execute("SELECT 1 FROM " + table).fetchone()
    ctx, job, cf = run(f, body, 2475)
    assert ctx["market_id"] == m["market_id"]
    assert cf[0]["discount_artifact_id"] == m["components"][0]["artifact_id"]
    (actual,) = cf[1]["observations"]
    assert (
        actual["fixing_version_id"] == f1 and actual["index_value_date"] == "2025-01-02"
    )
    assert all(
        actual[k] is None
        for k in (
            "forecast_from_date",
            "forecast_to_date",
            "build_attempt_id",
            "forecast_artifact_id",
        )
    )
    assert f.get("/fixing-versions/" + f1)["row_no"] == 2
    body["market"] = {"mode": "EXPLICIT", "market_id": m["market_id"]}
    assert run(f, body, 2475)[0]["market_id"] == m["market_id"]
    f2 = fixing(f, term, previous=f1)
    body["fixing_cutoff"] = at(REGULAR, "13:00")
    assert run(f, body, 3712.50)[2][1]["observations"][0]["fixing_version_id"] == f2
    body["valuation_date"] = "2025-04-02"
    assert not preview(f, body)["items"] and not run(f, body, 0)[2]
    restore_database(pgserver, tmp_path, monkeypatch)
    assert f.get("/jobs/" + job + "/pv")["report_total"] == pytest.approx(2475)
    with db.session() as c:
        f.workers["EVAL"] = uuid4()
        worker.register(c, f.workers["EVAL"], "EVAL", f.logic)
    attempts = f.get("/markets/" + m["market_id"])["build_attempts"]
    replay = f.post("/jobs/" + job + "/replays", {}, 202)
    f.tick("EVAL")
    assert f.get("/jobs/" + replay["job_id"] + "/pv")["items"][0]["cashflows"] == cf
    assert f.get("/markets/" + m["market_id"])["build_attempts"] == attempts


@pytest.mark.parametrize(
    "reverse,rate,expected", [(True, "4", -2475), (False, "-1", -9900), (False, "4", 0)]
)
def test_sign_and_early_fixing(flow, term, reverse, rate, expected):
    f = flow
    body = terms(term)
    if expected == 0:
        body["terms"]["fixed_leg"]["rate"] = "0.04"
    if reverse:
        body["terms"]["float_leg"]["direction"] = "PAY"
        body["terms"]["fixed_leg"]["direction"] = "RECEIVE"
    t = commit(f, body)
    f1 = fixing(f, term, value=rate, early=True)
    market(f, term, REGULAR, DISCOUNT)
    cond = inputs(f, term, t, REGULAR, DISCOUNT)
    cond["fixing_cutoff"] = at(RESET, "10:56")
    assert preview(f, cond)["items"][0]["fixing_version_id"] == f1
    assert len(run(f, cond, expected)[2]) == 2


@pytest.mark.parametrize("day,rate", [(STUB, "4"), (BEFORE, "-400")])
def test_failed_fra_build(flow, term, day, rate):
    market(flow, term, day, rate=rate, expected_error="INVALID_FRA")


def test_failed_curve_domain(flow, term):
    rules = deepcopy(TERM_BUILD)
    rules["components"][Q]["quotes"]["TERM-0102-0402"] = ["2054-01-02", "2054-04-02"]
    setting = flow.post(
        "/settings",
        {
            "kind": "BUILD",
            "setting_key": FULL,
            "version_no": 2,
            "ref_id": term["ref_id"],
            "rules": rules,
            "reason": "合成FRAの係数上限試験",
        },
        201,
    )
    term[FULL] = setting["setting_id"]
    flow.post("/settings/" + term[FULL] + "/publish", {})
    market(flow, term, BEFORE, rate="-399.9999", expected_error="CURVE_DOMAIN")


def test_term_dates_and_curve_domain():
    def dates(start, end):
        cal = TERM_REF["calendar"]
        p = coupon_period(date.fromisoformat(start), date.fromisoformat(end), cal, 0)
        obs = term_observation(p, cal, TERM_INDEX)
        return str(obs.index_value_date), str(obs.index_maturity_date)

    assert dates("2025-02-02", "2025-05-02") == ("2025-02-03", "2025-05-05")
    assert dates("2025-02-28", "2025-05-28") == ("2025-02-28", "2025-05-30")
    with pytest.raises(db.Problem) as exc:
        irs_curves.fra_terminal_df(
            date(2024, 12, 30), date(2054, 1, 2), date(2054, 4, 2), -3.999999
        )
    assert exc.value.body["code"] == "CURVE_DOMAIN"


def test_rule_validation(flow, term):
    f = flow
    for stub, field, bad in [
        (True, "stub_rate_rule", None),
        (False, "stub_rate_rule", "LINEAR"),
        (False, "schedule.frequency", "6M"),
        (False, "lookback", 1),
        (False, "lockout", 1),
        (False, "observation_shift", 1),
    ]:
        b = terms(term, stub)
        leg = b["terms"]["float_leg"]
        if field.startswith("schedule."):
            leg["schedule"]["frequency"] = bad
        else:
            leg[field] = bad
        path, t = create_draft(f, b)
        for action in ("preview", "commit"):
            err = f.post(path + "/" + action, {"draft_token": t["draft_token"]}, 422)
            assert (
                err["code"] == "INVALID_FIELD"
                and err["issues"][0]["field"] == "terms.float_leg." + field
            )
        assert f.get(path)["draft_token"] == t["draft_token"]
        valid = terms(term, stub)["terms"]["float_leg"]
        valid.update(
            stub_rate_rule="REGULAR_TENOR", lookback=0, lockout=0, observation_shift=0
        )
        t = ok(
            send(
                f.client,
                path,
                {"terms": {"float_leg": valid}, "draft_token": t["draft_token"]},
                method="PATCH",
            )
        )
        f.post(path + "/preview")
        saved = f.post(path + "/commit", {"draft_token": t["draft_token"]})
        assert saved["terms"]["float_leg"]["stub_rate_rule"] == "REGULAR_TENOR"


def test_term_observation_constraints(flow, term):
    path, draft = create_draft(flow, terms(term, True))
    vid = draft["trade_version_id"]
    with db.session() as c:
        trade = trades.trade_detail(c, draft["trade_id"], vid)
        payments = irs.contract(c, trade)
        irs.store_schedule(c, trade, payments)
        for p in payments:
            c.execute(
                """INSERT INTO payment VALUES (%(trade_version_id)s,%(event_key)s,
                %(payment_no)s,%(unadjusted_date)s,%(payment_date)s,%(ccy)s,%(amount)s,
                %(leg)s,%(period_no)s)""",
                p,
            )
        for bad in (
            "next_business_date=observation_date",
            "next_business_date=index_value_date",
            "index_maturity_date=NULL",
            "index_value_date=applied_from+1",
            "observation_no=2",
        ):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(
                    "UPDATE irs_observation SET " + bad + " WHERE trade_version_id=%s",
                    (vid,),
                )
        with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
            c.execute(
                """WITH orig AS (DELETE FROM irs_observation WHERE trade_version_id=%s RETURNING *)
                INSERT INTO irs_observation (trade_version_id,period_no,observation_no,index_id,
                    observation_date,next_business_date,applied_from,applied_to,due_at)
                SELECT trade_version_id,period_no,1,index_id,applied_from,applied_to,
                    applied_from,applied_to,due_at FROM orig""",
                (vid,),
            )
        c.execute(
            "UPDATE irs_terms SET entered_terms=NULL WHERE trade_version_id=%s", (vid,)
        )
        finalize = """UPDATE trade_version SET version_state='COMMITTED',
                    committed_at=now() WHERE trade_version_id=%s"""
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                "UPDATE irs_terms SET stub_rate_rule=NULL WHERE trade_version_id=%s",
                (vid,),
            )
            c.execute(finalize, (vid,))
        c.execute(finalize, (vid,))
    assert flow.get(path)["terms"]["float_leg"]["stub_rate_rule"] == "REGULAR_TENOR"


def test_term_coupon_uses_only_required_dates():
    cal = TERM_REF["calendar"]
    p = coupon_period(date(2025, 4, 2), date(2025, 5, 2), cal, 0)
    obs = term_observation(p, cal, TERM_INDEX)

    def discount(d):
        assert d == p.end
        return 0.99, "D"

    calls = []

    def forecast(d):
        calls.append(d)
        return (1.0 if d == p.start else 1 / (1 + 0.04 * 91 / 360)), "Q"

    params = {
        "notional": 1000000,
        "fixed_rate": 0.03,
        "spread": 0.001,
        "receive_float": True,
        "fixed_periods": [p],
        "float_periods": [p],
        "calendar": cal,
        "index": TERM_INDEX,
        "valuation_date": date(2025, 3, 28),
        "cutoff": datetime.fromisoformat(at(STUB)),
        "snapshot": {},
        "discount_df": discount,
        "forecast_df": forecast,
    }
    expected = 0.99 * 1000000 * (0.04 + 0.001 - 0.03) * 30 / 360
    assert price_irs(**params)["pv"] == pytest.approx(expected, abs=1e-7, rel=0)
    assert calls == [date(2025, 4, 2), date(2025, 7, 2)]
    calls.clear()
    params.update(
        snapshot={obs.key: {"fixing_version_id": "F1", "normalized_value": 0.04}},
        cutoff=obs.due_at,
    )
    assert price_irs(**params)["pv"] == pytest.approx(expected, abs=1e-7, rel=0)
    assert not calls
    params.update(valuation_date=p.payment_date, snapshot={}, discount_df=None)
    assert price_irs(**params) == {"cashflows": [], "pv": 0}
    assert not calls
