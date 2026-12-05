from uuid import uuid4

import pytest
from workflow import EXAMPLES, KEYS, at

from pyquant import db, jobs, markets, worker


def test_decision_reasons_and_warning_acknowledgement(flow):
    f = flow
    batch = f.import_csv((EXAMPLES / "market.csv").read_bytes())
    decisions = []
    for row in batch["rows"]:
        path = "/quotes/" + row["quote_version_id"] + "/decisions"
        invalid = f.post(path, {"decision": "ADOPT", "reason": "a\x00b"}, 422)
        assert (
            invalid["code"] == "INVALID_FIELD"
            and invalid["issues"][0]["field"] == "reason"
        )
        assert (
            f.post(path, {"decision": "EXCLUDE", "reason": "  "}, 422)["code"]
            == "REASON_REQUIRED"
        )
        first = f.post(path, {"decision": "ADOPT"}, 201)
        assert first["reason"] == ""
        for next_decision in ("ADOPT", "EXCLUDE"):
            assert (
                f.post(
                    path,
                    {
                        "decision": next_decision,
                        "previous_decision_id": first["decision_id"],
                    },
                    422,
                )["code"]
                == "REASON_REQUIRED"
            )
        assert f.post(path, {"decision": "ADOPT"}, 409)["code"] == "DECISION_CONFLICT"
        decisions.append(first["decision_id"])
    m = f.market(decisions)
    assert m["history"][-1]["reason"] == ""
    m = f.build(m)
    path = "/markets/" + m["market_id"]
    rev = {"expected_revision": m["revision"]}
    qa = f.post(path + "/qa", rev, 201)
    lock = {**rev, "qa_id": qa["qa_id"]}
    # The initial bond checks are mandatory. Exercise the warning policy using
    # a stored warning on the current QA, including a historical whitespace memo.
    with db.session() as c:
        c.execute(
            "UPDATE qa_check SET severity='WARNING', passed=false, ack_reason=' ' WHERE qa_id=%s AND check_no=1",
            (qa["qa_id"],),
        )
    assert f.post(path + "/lock", lock, 409)["code"] == "QA_INCOMPLETE"
    ack_path = path + "/qa/" + qa["qa_id"] + "/acknowledgements"
    f.post(ack_path, {**rev, "check_no": 1, "reason": "  "}, 422)
    f.post(ack_path, {**rev, "check_no": 1, "reason": "許容範囲を照合"}, 201)
    locked = f.post(path + "/lock", lock)
    assert (
        locked["history"][-1]["event"] == "LOCKED"
        and locked["history"][-1]["reason"] == ""
    )
    assert locked["qa_runs"][0]["checks"][0]["ack_reason"] == "許容範囲を照合"


def test_market_partial_invalid_and_stale_worker(flow):
    f = flow
    content = (EXAMPLES / "market.csv").read_text().replace(",bp,", ",xyz,")
    batch = f.import_csv(content)
    assert batch["status"] == "PARTIAL" and batch["issues"][0]["field"] == "unit"
    assert (
        batch["rows"][1]["row_no"] == 3 and batch["rows"][1]["quote_version_id"] is None
    )
    m = f.build(f.market(f.adopt(batch)), [markets.BASE])
    assert m["state"] == "DRAFT" and m["components"][1]["state"] == "MISSING"
    path = "/markets/" + m["market_id"]
    f.post(
        path + "/builds",
        dict(expected_revision=m["revision"], component_keys=KEYS),
        202,
    )
    task = f.tick("BUILD", False)
    with db.session() as c:
        c.execute(
            "UPDATE run SET lease_until=clock_timestamp()-interval '1 second' WHERE run_id=%s",
            (task["run_id"],),
        )
        assert worker.guarded(c, task) is None
    worker.recover()
    m = f.get(path)
    assert m["state"] == "BUILD_FAILED"
    assert f.get("/builds/" + str(task["run_id"]))["reason"] == "BUILD_LEASE_EXPIRED"
    f.post(
        path + "/return-to-draft",
        {"expected_revision": m["revision"], "reason": "修正"},
    )
    worker.process(task)
    assert len([a for a in f.get(path)["components"] if a["artifact_id"]]) == 1


def test_corrected_market_and_replay(flow, baseline):
    f = flow
    t, batch, m = baseline
    assert batch["rows"][0]["normalized_value"] == "0.01"
    assert m["components"][0]["nodes"][0]["df"] == pytest.approx(
        0.990098876056846, abs=1e-10
    )
    assert m["components"][1]["nodes"][0]["adjusted_df"] == pytest.approx(
        0.98, abs=1e-10
    )
    path = "/markets/" + m["market_id"]
    for endpoint, extra, method in [
        ("quotes", dict(replace_decision_ids=[], reason="変更"), "PATCH"),
        ("qa", {}, "POST"),
        ("builds", dict(component_keys=KEYS), "POST"),
    ]:
        f.post(
            path + "/" + endpoint,
            dict(expected_revision=m["revision"], **extra),
            409,
            method=method,
        )
    inputs = f.inputs(t["trade_id"])
    f.time("16:00")
    f.post("/contexts/pv", {**inputs, "market_cutoff": at("15:44")}, 422)
    ctx = f.post("/contexts/pv", inputs)
    held = f.post("/contexts/pv", inputs)
    assert ctx["market_id"] == m["market_id"] and ctx["fixing_count"] == 0
    f.time("16:05")
    key = uuid4()
    start = dict(context_id=ctx["context_id"])
    j = f.post("/jobs/pv", start, 202, key=key)["job_id"]
    assert f.post("/jobs/pv", start, key=key)["job_id"] == j
    assert f.post("/jobs/pv", start, 409)["code"] == "CONTEXT_CONSUMED"
    f.tick("EVAL")
    original = f.get("/jobs/" + j + "/pv")["items"][0]
    assert (
        original["pv"] == pytest.approx(980000, abs=0.01)
        and len(original["cashflows"]) == 1
    )
    assert original["clean"] == pytest.approx(98, abs=1e-6)
    clone = f.post(
        path + "/clones", dict(expected_revision=m["revision"], reason="訂正"), 201
    )
    fixed = f.import_csv((EXAMPLES / "corrected.csv").read_bytes())
    m2path = "/markets/" + clone["market_id"]
    change = dict(
        expected_revision=clone["revision"],
        replace_decision_ids=f.adopt(fixed),
        reason="+10bp",
    )
    updated = f.post(m2path + "/quotes", change, method="PATCH")
    assert (
        f.post(m2path + "/quotes", change, 409, method="PATCH")["conflict"][
            "current_revision"
        ]
        == updated["revision"]
    )
    m2 = f.lock(updated, "16:20")
    assert m2["components"][0]["artifact_id"] == m["components"][0]["artifact_id"]
    assert m2["components"][1]["inputs"][0]["import_id"] == fixed["import_id"]
    f.time("16:25")
    f.post(
        path + "/stop",
        dict(
            expected_revision=m["revision"],
            successor_market_id=m2["market_id"],
            reason="入力訂正",
        ),
    )
    rejected = f.post("/jobs/pv", dict(context_id=held["context_id"]), 409)
    assert rejected["job_id"] and rejected["status"] == "REJECTED"
    assert not f.post("/jobs/" + rejected["job_id"] + "/replays", status=409)["job_id"]
    f.post("/contexts/pv", inputs, 422)
    explicit = {
        **inputs,
        "market": {"mode": "EXPLICIT", "market_id": m2["market_id"], "scope": "OTHER"},
        "market_cutoff": at("14:59"),
    }
    selected = f.post("/contexts/pv", explicit)
    assert selected["market_id"] == m2["market_id"]
    assert selected["requested"]["market_cutoff"] == explicit["market_cutoff"]
    assert (
        f.post(
            "/contexts/pv",
            {**explicit, "market": {"mode": "EXPLICIT", "market_id": m["market_id"]}},
            422,
        )["code"]
        == "NO_ELIGIBLE_MARKET"
    )
    f.time("16:30")
    c2 = f.post("/contexts/pv", {**inputs, "market_cutoff": at("16:30")})
    j2 = f.post("/jobs/pv", dict(context_id=c2["context_id"]), 202)["job_id"]
    f.tick("EVAL")
    assert f.get("/jobs/" + j2 + "/pv")["items"][0]["pv"] == pytest.approx(
        979020.489837, abs=0.01
    )
    f.time("16:35")
    rp = "/jobs/" + j + "/replays"
    key = uuid4()
    j3 = f.post(rp, status=202, key=key)["job_id"]
    assert f.post(rp, key=key)["job_id"] == j3
    f.tick("EVAL")
    assert f.get("/jobs/" + j3 + "/pv")["items"][0]["pv"] == original["pv"]
    assert f.get("/jobs/" + j3)["context_id"] == ctx["context_id"]
    assert f.get("/runs?kind=BUILD")["total"] == 2


def test_cancellation_and_expired_attempt(flow, baseline, monkeypatch):
    f = flow
    inputs = f.inputs(baseline[0]["trade_id"])

    def submit():
        ctx = f.post("/contexts/pv", inputs)["context_id"]
        return "/jobs/" + f.post("/jobs/pv", {"context_id": ctx}, 202)["job_id"]

    path = submit()
    f.post(path + "/cancel", {"reason": "　"}, 422)
    # The old cancellation API accepted a whitespace-only reason. Preserve
    # that receipt on an exact retry, but require a reason for a new request.
    legacy_key = uuid4()
    with monkeypatch.context() as old:
        old.setattr(jobs, "require_reason", lambda text: text)
        original = f.post(path + "/cancel", {"reason": "　"}, key=legacy_key)
    assert f.post(path + "/cancel", {"reason": "　"}, key=legacy_key) == original
    f.post(path + "/cancel", {"reason": "　"}, 422)
    path = submit()
    assert f.post(path + "/cancel", {"reason": "取消"})["status"] == "CANCELLED"
    assert f.get(path)["attempts"] == []
    path = submit()
    stale = f.tick("EVAL", False)
    with db.session() as c:
        c.execute(
            "UPDATE run SET lease_until=clock_timestamp()-interval '1 second' WHERE run_id=%s",
            (stale["run_id"],),
        )
    worker.recover()
    assert f.get(path)["status"] == "QUEUED"
    task = f.tick("EVAL", False)
    worker.process(stale)
    assert f.get(path)["current_attempt_id"] == str(task["attempt_id"])
    worker.process(task)
    assert f.get(path)["published_attempt_id"] == str(task["attempt_id"])
    assert len(f.get(path + "/pv")["items"][0]["cashflows"]) == 1
    path = submit()
    task = f.tick("EVAL", False)
    assert (
        f.post(path + "/cancel", {"reason": "取消"}, 202)["status"]
        == "CANCEL_REQUESTED"
    )
    worker.process(task)
    assert f.get(path + "/pv")["kind"] == "NO_RESULT"
