from uuid import uuid4

import pytest
from helpers import restore_database
from test_fixing_api import at, confirm, manual, upload
from workflow import EXAMPLES, ok

from pyquant import db

KEYS = ["JPY_DISCOUNT", "SYN_ON_FORECAST"]
PREVIEW = "/fixing-requirements/preview"


@pytest.fixture
def setup(flow, seed_stage):
    seed_stage(2)
    settings = flow.get("/settings")["items"]
    return {s["kind"]: s["setting_id"] for s in settings if s["version_no"] == 2} | {
        "ref_id": next(s["ref_id"] for s in settings if s["version_no"] == 2)
    }


def trade(f, setup):
    schedule = {
        "start": "2025-04-18",
        "end": "2025-04-22",
        "frequency": "TERM",
        "rule_key": "SYN-365-P1",
    }
    terms = {
        "fixed_leg": {"direction": "PAY", "rate": "0.0365", "schedule": schedule},
        "float_leg": {
            "direction": "RECEIVE",
            "index_id": "SYN-ON",
            "tenor": "ON",
            "spread": "0",
            "schedule": schedule,
        },
    }
    f.clock.write_text("2025-04-18T12:00:00+09:00")
    t = f.post(
        "/trades",
        {
            "product": "IRS",
            "trade_date": "2025-04-18",
            "effective_from": "2025-04-18T00:00:00+09:00",
            "ref_id": setup["ref_id"],
            "book_key": "SYN-BOOK-1",
            "cf_ccy": "JPY",
            "collateral_ccy": "JPY",
            "notional": "1000000",
            "terms": terms,
        },
        201,
    )
    path = "/trades/" + t["trade_id"] + "/versions/" + t["trade_version_id"]
    preview = f.post(path + "/preview")
    assert [p["payment_date"] for p in preview["payments"]] == ["2025-04-23"] * 2
    assert preview["payments"][1]["amount"] is None
    return f.post(path + "/commit", {"draft_token": t["draft_token"]})


def import_quotes(f, setup, csv):
    res = f.client.post(
        "/api/v1/imports",
        files={"file": ("synthetic.csv", csv)},
        data={"market_date": "2025-04-21", "build_setting_id": setup["BUILD"]},
        headers={"X-Operation-Id": str(uuid4())},
    )
    id = ok(res, 202)["import_id"]
    f.tick("IMPORT")
    return f.adopt(f.get("/imports/" + id))


def market(f, setup, cutoff):
    f.clock.write_text(at("09:30"))
    decisions = import_quotes(f, setup, (EXAMPLES / "irs_market.csv").read_bytes())
    return f.post(
        "/markets",
        {
            "market_date": "2025-04-21",
            "scope": "JPY_IRS_SYN",
            "observation_cutoff": at("09:30"),
            "fixing_cutoff": at(cutoff),
            "decision_ids": decisions,
            "build_setting_id": setup["BUILD"],
            "ref_id": setup["ref_id"],
        },
        201,
    )


def lock(f, m):
    path = "/markets/" + m["market_id"]
    built = f.build(m, KEYS)
    assert built["state"] == "QA_PENDING", built["build_attempts"]
    q = f.post(path + "/qa", {"expected_revision": m["revision"]}, 201)
    assert q["passed"] and all(abs(c["residual"]) <= 1e-6 for c in q["checks"])
    return f.post(
        path + "/lock", {"expected_revision": m["revision"], "qa_id": q["qa_id"]}
    )


def first(f, setup):
    f.clock.write_text(at("10:05"))
    batch = ok(upload(f.client, setup["ref_id"]), 202)["import_id"]
    f.tick("FIXING_IMPORT")
    draft = f.post(
        "/fixing-versions",
        {"import_id": batch, "row_no": 2, "previous_version_id": None},
        201,
    )
    f.clock.write_text(at("10:10"))
    return ok(confirm(f.client, draft))["fixing_version_id"]


def correction(f, setup, f1):
    f.clock.write_text(at("12:45"))
    draft = f.post(
        "/fixing-versions",
        manual(
            setup["ref_id"],
            previous_version_id=f1,
            value="730",
            published_at=at("12:30"),
            reason="訂正",
        ),
        201,
    )
    f.clock.write_text(at("13:00"))
    return ok(confirm(f.client, draft, f1))["fixing_version_id"]


def test_irs_replay_and_restore(flow, setup, pgserver, tmp_path, monkeypatch):
    f = flow
    t, u = trade(f, setup), trade(f, setup)
    m = lock(f, market(f, setup, "09:30"))
    inputs = {
        "valuation_date": "2025-04-21",
        "trade_ids": [t["trade_id"], u["trade_id"]],
        "trade_as_of": at("09:30"),
        "trade_record_cutoff": at("09:30"),
        "market": {"mode": "EXPLICIT", "market_id": m["market_id"]},
        "market_cutoff": at("09:30"),
        "fixing_cutoff": at("10:05"),
        "ref_as_of": at("09:30"),
        "ref_id": setup["ref_id"],
        "pricing_setting_id": setup["PRICING"],
        "execution_setting_id": setup["EXECUTION"],
        "report_ccy": "JPY",
    }

    def preview():
        return f.post(PREVIEW, {"purpose": "PV", "conditions": inputs})

    def submit():
        c = f.post("/contexts/pv", inputs)
        j = f.post("/jobs/pv", {"context_id": c["context_id"]}, 202)
        f.tick("EVAL")
        return c, j, f.get("/jobs/" + j["job_id"] + "/pv")

    p = preview()
    assert (p["required_keys"], p["missing_keys"], p["affected_trades"]) == (2, 1, 2)
    err = f.post("/contexts/pv", inputs, 422)
    assert err["issues"][0]["fixing_requirement"] == p["items"][0]
    with db.session() as c:
        assert (
            db.one(c, "SELECT count(*) n FROM context")["n"]
            == db.one(c, "SELECT count(*) n FROM evaluation")["n"]
            == 0
        )
    f1 = first(f, setup)
    assert preview()["items"][0]["later_confirmed_version_id"] == f1
    inputs.update(trade_ids=[t["trade_id"]], fixing_cutoff=at("10:10"))
    assert [r["status"] for r in preview()["items"]] == ["ACTUAL", "FORECAST"]
    inputs["fixing_cutoff"] = at("12:00")
    c, j, r = submit()
    assert r["report_total"] == pytest.approx(100.06)
    fixed, floating = r["items"][0]["cashflows"]
    assert fixed["amount"] == pytest.approx(-400) and floating[
        "amount"
    ] == pytest.approx(500.06)
    actual, forecast = floating["observations"]
    assert actual["fixing_version_id"] == f1 and actual["days"] == 3
    assert forecast["forecast_artifact_id"] == next(
        a["artifact_id"]
        for a in m["components"]
        if a["component_key"] == "SYN_ON_FORECAST"
    )
    f2 = correction(f, setup, f1)
    inputs["fixing_cutoff"] = at("13:00")
    c2, j2, r2 = submit()
    assert j2["job_id"] != j["job_id"]
    assert r2["report_total"] == pytest.approx(400.12)
    assert (
        f.get("/fixing-sets/" + c2["fixing_set_id"])["members"][0]["fixing_version_id"]
        == f2
    )
    assert (
        f.post(PREVIEW, {"purpose": "CONTEXT", "context_id": c["context_id"]})["items"][
            0
        ]["fixing_version_id"]
        == f1
    )
    scenario = f.post(
        PREVIEW,
        {
            "purpose": "WHAT_IF",
            "source_context_id": c["context_id"],
            "valuation_date": "2025-04-22",
        },
    )
    assert [o["status"] for o in scenario["items"]] == ["ACTUAL", "MISSING"]
    assert (
        scenario["items"][0]["fixing_version_id"] == f1
        and not scenario["items"][1]["later_confirmed_version_id"]
    )
    restore_database(pgserver, tmp_path, monkeypatch)
    source = f.get("/fixing-versions/" + f1)
    assert source["row_no"] == 2 and "3.65,%" in source["raw_line"]
    # Re-register the original archived logic after restore.
    from pyquant import worker

    with db.session() as conn:
        wid = uuid4()
        worker.register(conn, wid, "EVAL", f.logic)
        f.workers["EVAL"] = wid
    replay = f.post("/jobs/" + j["job_id"] + "/replays", {}, 202)
    f.tick("EVAL")
    r3 = f.get("/jobs/" + replay["job_id"] + "/pv")
    assert (
        r3["report_total"] == pytest.approx(100.06)
        and r3["items"][0]["cashflows"] == r["items"][0]["cashflows"]
    )
    inputs["valuation_date"] = "2025-04-23"
    _, _, settled = submit()
    assert settled["report_total"] == 0 and not settled["items"][0]["cashflows"]


def test_started_build_replacement(flow, setup):
    f = flow
    m = market(f, setup, "10:05")
    path = "/markets/" + m["market_id"]
    lines = (EXAMPLES / "irs_market.csv").read_text().splitlines()
    started = import_quotes(
        f,
        setup,
        lines[0]
        + "\n"
        + lines[1].replace("JPY-OIS-SYN,0", "JPY-OIS-STARTED-SYN,4.5630475")
        + "\n",
    )
    m = f.post(
        path + "/quotes",
        {
            "replace_decision_ids": started,
            "remove_quote_keys": ["JPY-OIS-SYN"],
            "reason": "開始済み",
            "expected_revision": 1,
        },
        method="PATCH",
    )
    assert (
        m["refresh_required_components"] == ["JPY_DISCOUNT"]
        and len(m["missing_fixings"]) == 1
    )
    err = f.post(
        path + "/builds", {"expected_revision": 2, "component_keys": KEYS}, 422
    )
    assert err["code"] == "MISSING_FIXING" and not f.get(path)["build_attempts"]
    assert f.build(m, [KEYS[1]])["state"] == "DRAFT"
    f1 = first(f, setup)
    m = f.post(
        path + "/fixing-set", {"expected_revision": 2, "fixing_cutoff": at("10:10")}
    )
    assert not m["refresh_required_components"] and m["revision"] == 3
    m = lock(f, m)
    base = next(a for a in m["components"] if a["component_key"] == KEYS[0])
    assert base["terminal_df"] == pytest.approx(1 / 1.0002)
    clone = f.post(path + "/clones", {"expected_revision": 3, "reason": "訂正"}, 201)
    correction(f, setup, f1)
    route = "/markets/" + clone["market_id"] + "/fixing-set"
    body = {"expected_revision": 1, "fixing_cutoff": at("13:00")}
    assert f.post(route, body, 422)["code"] == "REASON_REQUIRED"
    updated = f.post(route, body | {"reason": "訂正版を反映"})
    assert (
        updated["revision"] == 2 and updated["fixing_set_id"] != clone["fixing_set_id"]
    )
    build = f.get("/builds/" + base["build_attempt_id"])
    old = f.get("/fixing-sets/" + build["fixing_set_id"])
    assert (
        old["members"][0]["fixing_version_id"] == f1
        and old["members"][0]["row_no"] == 2
    )
    # Removing a started quote can leave zero missing rows and a stale set.
    replaced = f.post(
        "/markets/" + clone["market_id"] + "/quotes",
        {
            "expected_revision": 2,
            "replace_decision_ids": [],
            "remove_quote_keys": ["JPY-OIS-STARTED-SYN"],
            "reason": "構築対象を変更",
        },
        method="PATCH",
    )
    assert replaced["missing_fixings"] == [] and replaced[
        "refresh_required_components"
    ] == ["JPY_DISCOUNT"]
    assert (
        f.post(
            "/markets/" + clone["market_id"] + "/builds",
            {"expected_revision": 3, "component_keys": KEYS},
            422,
        )["code"]
        == "FIXING_SET_REFRESH_REQUIRED"
    )
    assert (
        f.post(route, {"expected_revision": 3, "fixing_cutoff": at("13:00")}, 422)[
            "code"
        ]
        == "REASON_REQUIRED"
    )
    clean = f.post(
        route,
        {"expected_revision": 3, "fixing_cutoff": at("13:00"), "reason": "実績を除去"},
    )
    assert clean["revision"] == 4 and not clean["refresh_required_components"]
    assert f.get("/fixing-sets/" + clean["fixing_set_id"])["count"] == 0


def test_irs_invalid_terms_and_partial_draft(flow, setup):
    f = flow
    committed = trade(f, setup)
    body = {
        key: committed[key]
        for key in (
            "product",
            "trade_date",
            "effective_from",
            "book_key",
            "notional",
            "cf_ccy",
            "collateral_ccy",
            "ref_id",
        )
    }
    t = f.post("/trades", body, 201)
    path = "/trades/" + t["trade_id"] + "/versions/" + t["trade_version_id"]
    assert (
        f.post(path + "/preview", status=422)["issues"][0]["field"] == "terms.fixed_leg"
    )
    terms = committed["terms"]
    terms["float_leg"]["schedule"]["observation_shift"] = 2
    t = f.post(path, {"draft_token": t["draft_token"], "terms": terms}, method="PATCH")
    for route in ("preview", "commit"):
        assert (
            f.post(path + "/" + route, {"draft_token": t["draft_token"]}, 422)[
                "issues"
            ][0]["field"]
            == "terms.float_leg.schedule.observation_shift"
        )
    assert not f.get(path)["payments"]
    del terms["float_leg"]["schedule"]["observation_shift"]
    terms["float_leg"]["tenor"] = "3M"
    f.post(path, {"draft_token": t["draft_token"], "terms": terms}, method="PATCH")
    assert (
        f.post(path + "/preview", status=422)["issues"][0]["field"]
        == "terms.float_leg.tenor"
    )


@pytest.mark.parametrize(
    "stub,ends",
    [
        ("SHORT_FINAL", ["2025-02-28", "2025-03-31", "2025-04-15"]),
        ("LONG_FINAL", ["2025-02-28", "2025-04-15"]),
        ("SHORT_INITIAL", ["2025-02-17", "2025-03-17", "2025-04-15"]),
        ("LONG_INITIAL", ["2025-03-17", "2025-04-15"]),
    ],
)
def test_irs_monthly_periods(flow, setup, stub, ends):
    f = flow
    template = trade(f, setup)
    fields = (
        "product",
        "trade_date",
        "effective_from",
        "book_key",
        "notional",
        "cf_ccy",
        "collateral_ccy",
        "ref_id",
        "terms",
    )
    body = {k: template[k] for k in fields}
    for leg in body["terms"].values():
        leg["schedule"].update(
            start="2025-01-31", end="2025-04-15", frequency="1M", stub=stub
        )
        if stub.endswith("FINAL"):
            leg["schedule"]["roll_day"] = "EOM"
    d = f.post("/trades", body, 201)
    path = "/trades/" + d["trade_id"] + "/versions/" + d["trade_version_id"]
    for result in (
        f.post(path + "/preview"),
        f.post(path + "/commit", {"draft_token": d["draft_token"]}),
    ):
        for leg in ("FIXED", "FLOAT"):
            payments = sorted(
                (p for p in result["payments"] if p["leg"] == leg),
                key=lambda p: p["period_no"],
            )
            assert [p["end_date"] for p in payments] == ends
            assert [p["payment_no"] for p in payments] == list(range(1, len(ends) + 1))
