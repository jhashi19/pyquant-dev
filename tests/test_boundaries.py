from uuid import uuid4

import psycopg
import pytest
from workflow import EXAMPLES, at, ok

from pyquant import db, markets, worker
from pyquant.reference import REF_RULES
from pyquant.version import register_logic


def test_frozen_data_and_market_eligibility(flow, baseline):
    f = flow
    t, batch, m = baseline
    inputs = f.inputs(t["trade_id"])
    path = "/markets/" + m["market_id"]
    with db.session() as c:
        for statement, args in [
            (
                "UPDATE trade_version SET committed_at=NULL WHERE trade_id=%s",
                (t["trade_id"],),
            ),
            (
                "UPDATE market_quote SET decision_id=decision_id WHERE market_id=%s",
                (m["market_id"],),
            ),
            ("UPDATE qa_check SET residual=2 WHERE qa_id=%s", (m["qa_id"],)),
            (
                "UPDATE market SET locked_at=clock_timestamp() WHERE market_id=%s",
                (m["market_id"],),
            ),
        ]:
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(statement, args)
    new = f.post(
        "/reference-sets",
        dict(
            set_key="STANDARD",
            version_no=2,
            valid_from=at("15:00"),
            rules=REF_RULES,
            reason="改訂",
        ),
        201,
    )
    ref = "/reference-sets/" + new["ref_id"]
    f.time("16:00")
    f.post("/contexts/pv", {**inputs, "ref_id": new["ref_id"]}, 422)
    f.post(ref + "/validate")
    f.post(ref + "/publish")
    assert (
        f.post("/contexts/pv", {**inputs, "ref_as_of": at("15:59")})["ref_id"]
        == f.seed["ref_id"]
    )
    assert f.post("/contexts/pv", inputs)["ref_id"] == new["ref_id"]
    assert (
        f.get("/trades/" + t["trade_id"] + "/versions/" + t["trade_version_id"])[
            "ref_id"
        ]
        == f.seed["ref_id"]
    )
    assert (
        f.post("/contexts/pv", {**inputs, "market_cutoff": at("15:45")})["market_id"]
        == m["market_id"]
    )
    stale = m["quotes"][0]
    f.post(
        "/quotes/" + stale["quote_version_id"] + "/decisions",
        dict(
            decision="EXCLUDE",
            previous_decision_id=stale["decision_id"],
            reason="再検査",
        ),
        201,
    )
    assert f.get(path)["quotes"][0]["decision_id"] == stale["decision_id"]
    assert f.get("/quotes?market_date=2025-04-15&decision=ADOPT")["total"] == 1
    held = f.post("/contexts/pv", inputs)
    with db.session() as c:
        logic2 = register_logic(
            c,
            dict(
                version="0.1.1",
                git_sha="2" * 40,
                dirty=False,
                artifact_sha256="c" * 64,
                lock_sha256="b" * 64,
            ),
        )
        worker.register(c, uuid4(), "EVAL", logic2)
    assert f.post("/contexts/pv", inputs, 422)["code"] == "AMBIGUOUS_EVAL_LOGIC"
    assert (
        f.post("/jobs/pv", dict(context_id=held["context_id"]), 409)["code"]
        == "EVAL_LOGIC_UNAVAILABLE"
    )


def test_qa_failure_and_correction(flow, monkeypatch):
    f = flow
    m = f.market(f.adopt(f.import_csv((EXAMPLES / "market.csv").read_bytes())))
    m = f.build(m)
    original = markets.qa_values

    def failed(*args):
        for index, artifact, quote, model, _, tol, _ in original(*args):
            yield index, artifact, quote, model, 2e-6, tol, False

    path = "/markets/" + m["market_id"]
    monkeypatch.setattr(markets, "qa_values", failed)
    qa = f.post(path + "/qa", {"expected_revision": m["revision"]}, 201)
    assert qa["state"] == "QA_FAILED" and qa["checks"][0]["residual"] == 2e-6
    f.post(
        path + "/lock",
        {"expected_revision": m["revision"], "qa_id": qa["qa_id"], "reason": "不可"},
        409,
    )
    draft = f.post(
        path + "/return-to-draft",
        {"expected_revision": m["revision"], "reason": "訂正"},
    )
    monkeypatch.setattr(markets, "qa_values", original)
    assert f.lock(draft, "15:45")["state"] == "LOCKED"


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_nonfinite_diagnostics_and_zero(flow, baseline, monkeypatch, value):
    f = flow
    inputs = f.inputs(baseline[0]["trade_id"])
    monkeypatch.setattr(worker, "discount", lambda *args: value)
    for valuation, expected in [("2025-04-15", None), ("2026-04-15", 0)]:
        ctx = f.post("/contexts/pv", {**inputs, "valuation_date": valuation})
        jid = f.post("/jobs/pv", {"context_id": ctx["context_id"]}, 202)["job_id"]
        f.tick("EVAL")
        pv = f.get("/jobs/" + jid + "/pv")
        assert pv["items"][0]["pv"] == expected
        if expected is None:
            assert (
                pv["kind"] == "UNIT_ERRORS"
                and pv["items"][0]["diagnostic_code"] == "NON_FINITE_RESULT"
            )
        else:
            assert pv["kind"] == "OFFICIAL" and pv["coverage"]["success"] == 1


def test_import_retry_and_limit(flow):
    f = flow
    for expire_count in (1, 3):
        response = f.client.post(
            "/api/v1/imports",
            files={"file": ("input.csv", (EXAMPLES / "market.csv").read_bytes())},
            data={"market_date": "2025-04-15", "build_setting_id": f.seed["BUILD"]},
            headers={"X-Operation-Id": str(uuid4())},
        )
        iid = ok(response, 202)["import_id"]
        for _ in range(expire_count):
            stale = f.tick("IMPORT", False)
            with db.session() as c:
                c.execute(
                    "UPDATE run SET lease_until=clock_timestamp()-interval '1s' WHERE run_id=%s",
                    (iid,),
                )
            worker.recover()
            worker.process(stale)
        if expire_count == 1:
            f.tick("IMPORT")
            assert len(f.get("/imports/" + iid)["rows"]) == 2
        else:
            b = f.get("/imports/" + iid)
            assert (
                b["status"] == "FAILED"
                and b["reason"] == "IMPORT_LEASE_EXPIRED"
                and b["rows"] == []
            )


def test_idempotent_concurrent_submissions(flow, baseline):
    from concurrent.futures import ThreadPoolExecutor

    from helpers import send

    f = flow
    ctx = f.post("/contexts/pv", f.inputs(baseline[0]["trade_id"]))
    key = uuid4()

    def start(_):
        return send(f.client, "/jobs/pv", {"context_id": ctx["context_id"]}, key=key)

    with ThreadPoolExecutor(max_workers=2) as threads:
        replies = list(threads.map(start, range(2)))
    assert sorted(r.status_code for r in replies) == [200, 202]
    assert len({r.json()["job_id"] for r in replies}) == 1
    other = f.post("/contexts/pv", f.inputs(baseline[0]["trade_id"]))
    assert (
        f.post("/jobs/pv", dict(context_id=other["context_id"]), 409, key=key)["code"]
        == "IDEMPOTENCY_CONFLICT"
    )


def test_worker_ttl_and_lease_boundaries(flow, baseline, monkeypatch):
    from datetime import timedelta

    from pyquant.version import live_versions

    f = flow
    ctx = f.post("/contexts/pv", f.inputs(baseline[0]["trade_id"]))
    jid = f.post("/jobs/pv", {"context_id": ctx["context_id"]}, 202)["job_id"]
    task = f.tick("EVAL", False)
    with db.session() as c:
        last = db.one(
            c,
            "SELECT last_seen_at FROM worker_runtime WHERE worker_id=%s",
            (f.workers["EVAL"],),
        )["last_seen_at"]
        assert live_versions(c, "EVAL", as_of=last + timedelta(seconds=30)) == [f.logic]
        assert (
            live_versions(c, "EVAL", as_of=last + timedelta(seconds=30, microseconds=1))
            == []
        )
        end = db.one(c, "SELECT lease_until FROM run WHERE run_id=%s", (jid,))[
            "lease_until"
        ]
        monkeypatch.setattr(worker, "lease_clock", lambda c: end)
        assert worker.guarded(c, task)["status"] == "RUNNING"
        monkeypatch.setattr(
            worker, "lease_clock", lambda c: end + timedelta(microseconds=1)
        )
        assert worker.guarded(c, task) is None


def test_expired_staged_cf_never_published(flow, baseline):
    f = flow
    t, _, m = baseline
    ctx = f.post("/contexts/pv", f.inputs(t["trade_id"]))
    jid = f.post("/jobs/pv", {"context_id": ctx["context_id"]}, 202)["job_id"]
    path = "/jobs/" + jid
    task = f.tick("EVAL", False)
    aid = task["attempt_id"]
    with db.session() as c:
        c.execute(
            """INSERT INTO unit_result(job_id,attempt_id,trade_id,trade_version_id,result_ccy,pv)
          VALUES (%s,%s,%s,%s,'JPY',12)""",
            (jid, aid, t["trade_id"], t["trade_version_id"]),
        )
        c.execute(
            """INSERT INTO pv_cf VALUES (%s,%s,%s,'JPY',%s,'BUY_SETTLE',1,'2025-04-14',12,%s,1,12)""",
            (
                jid,
                aid,
                t["trade_id"],
                t["trade_version_id"],
                m["components"][1]["artifact_id"],
            ),
        )
        c.execute(
            "UPDATE run SET lease_until=clock_timestamp()-interval '1 second' WHERE run_id=%s",
            (jid,),
        )
    assert f.get(path)["progress"]["completed"] == 1
    assert f.client.get("/api/v1" + path + "/pv").status_code == 409
    worker.recover()
    f.tick("EVAL")
    stale = f.get(path + "/attempts/" + str(aid) + "/diagnostics")
    assert not stale["official"] and stale["cashflows"][0]["event_key"] == "BUY_SETTLE"
    result = f.get(path + "/pv")
    assert [cf["event_key"] for cf in result["items"][0]["cashflows"]] == ["REDEEM"]
    assert f.post(path + "/cancel", {"reason": "完了と競合"})["status"] == "COMPLETED"


def test_infrastructure_failure_retry_and_cancel_recovery(flow, baseline, monkeypatch):
    f = flow
    inputs = f.inputs(baseline[0]["trade_id"])

    def submit():
        context = f.post("/contexts/pv", inputs)
        return f.post("/jobs/pv", {"context_id": context["context_id"]}, 202)["job_id"]

    jid = submit()

    def fail(task):
        raise OSError("synthetic infrastructure failure")

    monkeypatch.setattr(worker, "evaluate", fail)
    for _ in range(3):
        f.tick("EVAL")
    assert f.get("/jobs/" + jid)["status"] == "FAILED"
    result = f.get("/jobs/" + jid + "/pv")
    assert result["kind"] == "NO_RESULT" and result["items"] == []
    jid = submit()
    f.tick("EVAL", False)
    f.post("/jobs/" + jid + "/cancel", {"reason": "期限前に取消"}, 202)
    with db.session() as c:
        c.execute(
            "UPDATE run SET lease_until=clock_timestamp()-interval '1 second' WHERE run_id=%s",
            (jid,),
        )
    worker.recover()
    j = f.get("/jobs/" + jid)
    assert j["status"] == "CANCELLED" and len(j["attempts"]) == 1


def test_trade_list_resolves_one_version_then_filters(flow, baseline):
    f = flow
    t, _, _ = baseline
    first = t["trade_version_id"]
    with db.session() as c:
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                "UPDATE trade_version SET version_state='SUPERSEDED',notional=1 WHERE trade_version_id=%s",
                (first,),
            )
        c.execute(
            "UPDATE trade_version SET version_state='SUPERSEDED' WHERE trade_version_id=%s",
            (first,),
        )
        version = db.one(
            c,
            """INSERT INTO trade_version SELECT (jsonb_populate_record(NULL::trade_version,
            to_jsonb(v)||jsonb_build_object('trade_version_id',gen_random_uuid(),'version_no',2,
            'version_state','COMMITTED','book_key','SYN-BOOK-2','committed_at','2025-04-16T17:00:00+09:00'))).*
            FROM trade_version v WHERE trade_version_id=%s RETURNING trade_version_id""",
            (first,),
        )["trade_version_id"]
        c.execute(
            """INSERT INTO trade_effective_slice VALUES
            (%s,%s,%s,tstzrange('2025-04-10T00:00:00+09:00','2025-04-12T00:00:00+09:00','[)')),
            (%s,%s,%s,tstzrange('2025-04-12T00:00:00+09:00',NULL,'[)'))""",
            (version, t["trade_id"], first, version, t["trade_id"], version),
        )

    def items(**params):
        return f.client.get("/api/v1/trades", params=params).json()["items"]

    assert [v["version_no"] for v in items()] == [2]
    later = "2025-04-16T17:00:00+09:00"
    assert [
        v["version_no"]
        for v in items(record_cutoff=at("16:00"), business_at=at("16:00"))
    ] == [1]
    assert [
        v["version_no"] for v in items(record_cutoff=later, business_at=at("16:00"))
    ] == [2]
    assert [
        v["version_no"]
        for v in items(record_cutoff=later, business_at="2025-04-11T12:00:00+09:00")
    ] == [1]
    assert not items(
        record_cutoff=later, business_at=at("16:00"), book_key="SYN-BOOK-1"
    )


def test_publication_constraint_and_identity_recheck(flow, baseline, monkeypatch):
    f = flow
    ctx = f.post("/contexts/pv", f.inputs(baseline[0]["trade_id"]))
    job = f.post("/jobs/pv", {"context_id": ctx["context_id"]}, 202)["job_id"]
    identity = worker.worker_identity()
    with db.session() as c:
        for state in ("COMPLETED", "COMPLETED_WITH_ERRORS"):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute("UPDATE run SET status=%s WHERE run_id=%s", (state, job))
        for field in ("artifact_sha256", "lock_sha256", "git_sha"):
            monkeypatch.setattr(
                worker,
                "worker_identity",
                lambda: {**identity, field: "0" * len(identity[field])},
            )
            with pytest.raises(RuntimeError, match="registered logic"):
                worker.claim(c, f.workers["EVAL"])
    assert f.get("/jobs/" + job)["status"] == "QUEUED"
    assert not f.get("/jobs/" + job)["attempts"]
