import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from helpers import restore_database, send
from workflow import EXAMPLES, ok

from pyquant import db, worker

API = "/api/v1"
VERSIONS = "/fixing-versions"
CSV = (EXAMPLES / "fixing.csv").read_bytes()
HEADER, FRIDAY = CSV.decode().splitlines()


@pytest.fixture
def r2(seed_stage, client):
    seed_stage(2)
    return client.get(API + "/reference-sets").json()["items"][0]["ref_id"]


def at(clock):
    return f"2025-04-21T{clock}+09:00"


def upload(client, ref, content=CSV, key=None):
    return client.post(
        API + "/fixing-imports",
        data={"ref_id": ref},
        files={"file": ("fixing.csv", content, "text/csv")},
        headers={"X-Operation-Id": str(key or uuid4())},
    )


def manual(ref, **changes):
    return (
        dict(
            ref_id=ref,
            index_id="SYN-ON",
            tenor="ON",
            observation_date="2025-04-18",
            value="365",
            unit="bp",
            published_at=at("10:00"),
            source="SYNTHETIC",
            previous_version_id=None,
        )
        | changes
    )


def confirm(client, draft, previous=None, key=None, **changes):
    return send(
        client,
        f"{VERSIONS}/{draft['fixing_version_id']}/confirm",
        dict(draft_token=draft["draft_token"], expected_current_version_id=previous)
        | changes,
        key=key,
    )


def test_nul_in_import_filename_or_search(client, r2):
    op = str(uuid4())
    # Send the filename bytes as supplied, bypassing httpx's form escaping.
    form = client.build_request(
        "POST",
        API + "/fixing-imports",
        data={"ref_id": r2},
        files={"file": ("bad-name.csv", CSV)},
    )
    body = form.read().replace(b"bad-name.csv", b"bad\x00name.csv")
    headers = {"Content-Type": form.headers["Content-Type"], "X-Operation-Id": op}
    response = client.post(API + "/fixing-imports", content=body, headers=headers)
    assert ok(response, 422)["issues"][0]["field"] == "filename"
    with db.session() as c:
        assert db.one(c, "SELECT count(*) n FROM run")["n"] == 0
        assert (
            db.one(
                c,
                "SELECT count(*) n FROM operation_receipt WHERE operation_id=%s",
                (op,),
            )["n"]
            == 0
        )
    ok(upload(client, r2, key=op), 202)
    assert (
        client.post(API + "/fixing-imports", content=body, headers=headers).status_code
        == 409
    )
    for path in ("/fixings", "/fixing-candidates"):
        for field in ("index_id", "tenor"):
            err = ok(client.get(API + path, params={field: "SYN\x00ON"}), 422)
            assert err["issues"][0]["field"] == field


def test_missing_row_diagnostic(flow, r2):
    f = flow
    batch = ok(upload(f.client, r2, CSV.replace(b"3.65", b"bad")), 202)["import_id"]
    task = f.tick("FIXING_IMPORT", complete=False)
    with db.session() as c:
        c.execute(
            """INSERT INTO fixing_import_row(import_id,row_no,raw_line)
                     VALUES (%s,2,%s)""",
            (batch, FRIDAY.replace("3.65", "bad")),
        )
        worker.finish_import(c, worker.guarded(c, task), 1, 0)
    error = f.post(
        VERSIONS, {"import_id": batch, "row_no": 2, "previous_version_id": None}, 422
    )
    assert error["issues"] == [
        {"code": "INVALID_FIXING_ROW", "field": "row_no", "message": error["message"]}
    ]


def test_mixed_duplicate_and_error_contract(flow, r2):
    f = flow
    bad = FRIDAY.replace(",%,", ",xyz,")
    batch = ok(upload(f.client, r2, CSV + bad.encode() + b"\n"), 202)["import_id"]
    f.tick("FIXING_IMPORT")
    detail = f.get("/fixing-imports/" + batch)
    good, invalid = detail["rows"]
    assert good["selectable"] and not invalid["selectable"]
    for row in (good, invalid):
        assert any(
            i["code"] == "DUPLICATE_KEY" and i["severity"] == "WARNING"
            for i in row["issues"]
        )
    assert detail["related_candidates"][0]["candidates"] == [
        {"import_id": batch, "row_no": 2}
    ]
    err = f.post(
        VERSIONS, {"import_id": batch, "row_no": 3, "previous_version_id": None}, 422
    )
    assert err["issues"] == invalid["issues"]
    manual_error = f.post(VERSIONS, manual(r2, unit="xyz"), 422)
    (issue,) = manual_error["issues"]
    assert (issue["severity"], issue["raw_value"]) == ("ERROR", "xyz")
    schema = f.client.get("/openapi.json").json()["components"]["schemas"]["Issue"]
    assert {"severity", "raw_value"} <= schema["properties"].keys()
    assert not {"severity", "raw_value"}.intersection(schema["required"])


def test_observation_and_publication_dates(flow, r2):
    f = flow
    cases = [
        ("observation_date", "20250418", "INVALID_DATE"),
        ("observation_date", "2025-W16-5", "INVALID_DATE"),
        ("published_at", "2025-04-18T00:30:00+10:00", "PUBLICATION_BEFORE_OBSERVATION"),
    ]
    original = {"observation_date": "2025-04-18", "published_at": at("10:00:00")}
    midnight = "2025-04-17T15:00:00Z"  # Midnight on the observation date in Tokyo.
    records = [HEADER, FRIDAY.replace(original["published_at"], midnight)]
    for field, raw, code in cases:
        records.append(FRIDAY.replace(original[field], raw))
        error = f.post(VERSIONS, manual(r2, **{field: raw}), 422)
        assert (error["issues"][0]["field"], error["issues"][0]["code"]) == (
            field,
            code,
        )
    batch = ok(upload(f.client, r2, "\n".join(records).encode()), 202)["import_id"]
    f.tick("FIXING_IMPORT")
    good, *invalid = f.get("/fixing-imports/" + batch)["rows"]
    assert good["selectable"] and good["normalized_value"] == "0.0365"
    for row, (field, raw, code) in zip(invalid, cases, strict=True):
        assert row["normalized_value"] is None
        assert any(
            (i["field"], i["raw_value"], i["code"]) == (field, raw, code)
            for i in row["issues"]
        )
    f.clock.write_text(midnight)
    draft = f.post(VERSIONS, manual(r2, published_at=midnight), 201)
    ok(confirm(f.client, draft))


def test_existing_draft_with_early_publication(flow, r2):
    f = flow
    f.clock.write_text(at("10:00"))
    # The previous API accepted a Thursday publication for Friday's observation.
    with db.session() as c:
        draft = db.one(
            c,
            """WITH k AS (
                INSERT INTO fixing_key(index_id,tenor,observation_date)
                VALUES ('SYN-ON','ON','2025-04-18') RETURNING fixing_key_id)
            INSERT INTO fixing_version(fixing_key_id,version_no,ref_id,source_kind,source,
                   raw_value,raw_unit,normalized_value,published_at,recorded_at)
            SELECT fixing_key_id,1,%s,'MANUAL','SYNTHETIC','365','bp',0.0365,
                   '2025-04-17 10:00+09','2025-04-18 10:00+09' FROM k
            RETURNING fixing_version_id,draft_token""",
            (r2,),
        )
    path = f"{VERSIONS}/{draft['fixing_version_id']}"
    actions = {a["name"]: a for a in f.get(path)["actions"]}
    assert not actions["confirmFixing"]["enabled"]
    assert actions["confirmFixing"]["reason_code"] == "PUBLICATION_BEFORE_OBSERVATION"
    assert actions["discardFixing"]["enabled"]
    token = str(draft["draft_token"])
    err = f.post(
        path + "/confirm",
        {"draft_token": token, "expected_current_version_id": None},
        422,
    )
    assert err["code"] == "PUBLICATION_BEFORE_OBSERVATION"
    assert f.get(path)["draft_token"] == token
    f.post(path + "/discard", {"draft_token": token, "reason": "公表日時の修正"})


def test_import_diagnostics_and_candidates(flow, r2):
    f, client = flow, flow.client
    f.clock.write_text(at("10:05"))
    content = (
        "\ufeff"
        + "\r\n".join(
            [
                HEADER,
                FRIDAY.replace("SYNTHETIC", '"first\r\nsource"'),
                FRIDAY,
                FRIDAY.replace(",ON,", ",1M,")
                .replace(",%,", ",xyz,")
                .replace("+09:00", ""),
                FRIDAY.replace("SYN-ON", "UNKNOWN"),
                FRIDAY.replace("04-18", "04-19"),
                FRIDAY.replace("3.65", "Infinity"),
                FRIDAY.replace("04-21T", "04-20T"),
                FRIDAY + ",extra",
            ]
        )
        + "\r\n"
    ).encode()
    op = uuid4()
    receipt = upload(client, r2, content, op)
    batch = ok(receipt, 202)["import_id"]
    path = f"/fixing-imports/{batch}"
    assert receipt.headers["Location"] == API + path
    f.post(
        VERSIONS, {"import_id": batch, "row_no": 2, "previous_version_id": None}, 409
    )
    assert f.get(path)["rows"] == []
    with db.session() as c:
        assert (
            db.one(c, "SELECT original FROM fixing_import_batch")["original"] == content
        )
        assert worker.claim(c, f.workers["IMPORT"]) is None
    f.tick("FIXING_IMPORT")
    rec = f.get(path)
    assert (
        rec["status"],
        rec["target_count"],
        rec["success_count"],
        rec["failed_count"],
        rec["confirmed_count"],
    ) == ("PARTIAL", 8, 2, 6, 0)
    good, duplicate, *bad = rec["rows"]
    assert [r["row_no"] for r in rec["rows"]] == [2, 4, 5, 6, 7, 8, 9, 10]
    assert good["raw_line"].endswith('"first\r\nsource"')
    for row in (good, duplicate):
        assert row["selectable"] and row["normalized_value"] == "0.0365"
        assert (row["raw_value"], row["raw_unit"]) == ("3.65", "%")
        assert [(i["code"], i["severity"]) for i in row["issues"]] == [
            ("DUPLICATE_KEY", "WARNING")
        ]
    for row, fields in zip(
        bad,
        [
            {"tenor", "unit", "published_at"},
            {"index_id"},
            {"observation_date"},
            {"value"},
            {"published_at"},
            {"row"},
        ],
        strict=True,
    ):
        assert not row["selectable"] and row["normalized_value"] is None
        assert {i["field"] for i in row["issues"] if i["severity"] == "ERROR"} == fields
        f.post(
            VERSIONS,
            {"import_id": batch, "row_no": row["row_no"], "previous_version_id": None},
            422,
        )
    (run,) = f.get("/runs?kind=FIXING_IMPORT&has_issues=true")["items"]
    assert (run["display_state"], run["count_unit"], run["counts"]) == (
        "PARTIAL",
        "ROW",
        {"target": 8, "success": 2, "failed": 6},
    )
    assert ok(upload(client, r2, content, op), 202) == receipt.json()
    assert upload(client, r2, CSV, op).status_code == 409
    assert f.get("/fixings?state=CONFIRMED")["total"] == 0
    more = ok(upload(client, r2), 202)["import_id"]
    f.tick("FIXING_IMPORT")
    assert len(f.get(path)["related_candidates"][0]["candidates"]) == 3
    candidates = f.get("/fixing-candidates?selected=false&page_number=2&page_size=1")
    assert candidates["total"] == 3 and len(candidates["items"]) == 1
    filters = f"&import_id={more}&index_id=SYN-ON&tenor=ON&observation_date_from=2025-04-18&observation_date_to=2025-04-18"
    assert f.get("/fixing-candidates?selected=false" + filters)["total"] == 1
    assert f.get("/fixing-candidates?observation_date_from=2025-04-21")["total"] == 0
    assert f.get("/fixing-candidates?index_id=unknown")["total"] == 0
    assert f.get("/fixing-candidates?tenor=1M")["total"] == 0
    draft = f.post(
        VERSIONS, {"import_id": batch, "row_no": 4, "previous_version_id": None}, 201
    )
    assert (
        f.get("/fixing-candidates?selected=true")["items"][0]["occupying_version_id"]
        == draft["fixing_version_id"]
    )
    assert not f.get(path)["rows"][1]["selectable"]


def test_draft_validation_and_future_publication(flow, r2):
    f, client = flow, flow.client
    f.clock.write_text(at("09:00"))
    assert upload(client, f.seed["ref_id"]).status_code == 422
    ref = f.post(
        "/reference-sets",
        {
            "version_no": 3,
            "valid_from": at("00:00"),
            "reason": "合成",
            "rules": f.get("/reference-sets/" + r2)["rules"],
        },
        201,
    )
    assert upload(client, ref["ref_id"]).status_code == 422
    for changes in (
        {"ref_id": ref["ref_id"]},
        {"value": 3.65},
        {"value": "1e999999"},
        {"value": "NaN"},
        {"unit": "bps"},
        {"tenor": ""},
        {"observation_date": "2025-04-19"},
        {"source": " "},
        {"source": "invalid\x00source"},
        {"published_at": "2025-04-21T09:00"},
        {"observation_date": "2066-01-04"},
        {"import_id": str(uuid4()), "row_no": 2},
    ):
        f.post(VERSIONS, manual(r2, **changes), 422)
    draft = f.post(VERSIONS, manual(r2), 201)
    path = f"{VERSIONS}/{draft['fixing_version_id']}"
    assert f.get(path)["normalized_value"] == "0.0365"
    assert f.get(path)["import_id"] is None and f.get(path)["row_no"] is None
    assert confirm(client, draft).status_code == 422
    f.clock.write_text(at("10:10"))
    assert confirm(client, draft, draft_token=str(uuid4())).status_code == 409
    assert confirm(client, draft, str(uuid4())).status_code == 409
    ok(confirm(client, draft))
    previous = draft["fixing_version_id"]
    f.post(VERSIONS, manual(r2, previous_version_id=previous, reason=" "), 422)
    f.post(
        VERSIONS,
        manual(
            r2,
            previous_version_id=previous,
            observation_date="2025-04-17",
            reason="訂正",
        ),
        422,
    )
    assert (
        f.post(VERSIONS, manual(r2), 409)["conflict"]["current_version_id"] == previous
    )
    assert len(f.get(path)["history"]) == 2


def wait_for_parent_waiters(c, count):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        c.execute("SELECT pg_stat_clear_snapshot()")
        waiting = db.one(
            c,
            """SELECT count(*) AS n FROM pg_stat_activity WHERE datname=current_database()
                            AND wait_event_type='Lock' AND query LIKE '%%FOR UPDATE OF k%%'""",
        )
        if waiting["n"] == count:
            return
        time.sleep(0.01)
    pytest.fail(f"expected {count} confirmation(s) waiting for the fixing parent")


def test_history_concurrent_correction_and_csv_reuse(
    flow, r2, pgserver, tmp_path, monkeypatch
):
    f, client = flow, flow.client
    f.clock.write_text(at("10:05"))
    batch = ok(upload(client, r2), 202)["import_id"]
    f.tick("FIXING_IMPORT")
    csv = {"import_id": batch, "row_no": 2, "previous_version_id": None}
    first = f.post(VERSIONS, csv, 201)
    f1 = first["fixing_version_id"]
    f.clock.write_text(at("10:10"))
    op = uuid4()
    accepted = ok(confirm(client, first, key=op, reason="初回照合"))
    assert ok(confirm(client, first, key=op, reason="初回照合")) == accepted
    assert confirm(client, first, key=op, reason="別内容").status_code == 409
    assert f.get(f"{VERSIONS}/{f1}")["reason"] == ""
    assert f.get(f"{VERSIONS}/{f1}")["history"][-1]["reason"] == "初回照合"

    f.clock.write_text(at("12:45"))
    correction = f.post(
        VERSIONS,
        manual(
            r2,
            value="7.30",
            unit="%",
            published_at=at("12:30"),
            previous_version_id=f1,
            reason="公表値訂正",
        ),
        201,
    )
    f2 = correction["fixing_version_id"]
    second_batch = ok(upload(client, r2, CSV.replace(b"3.65", b"7.31")), 202)[
        "import_id"
    ]
    f.tick("FIXING_IMPORT")
    revision = {
        **csv,
        "import_id": second_batch,
        "previous_version_id": f1,
        "reason": "訂正候補",
    }
    create_key = uuid4()
    loser = f.post(VERSIONS, revision, 201, key=create_key)
    loser_path = f"{VERSIONS}/{loser['fixing_version_id']}"
    assert (
        f.post(VERSIONS, {**revision, "reason": "別内容"}, 409, key=create_key)["code"]
        == "OPERATION_CONFLICT"
    )
    assert (
        f.post(VERSIONS, revision, 409)["conflict"]["conflicting_version_id"]
        == loser["fixing_version_id"]
    )

    f.clock.write_text(at("13:00"))
    win_op, lose_op = uuid4(), uuid4()
    with ThreadPoolExecutor(2) as threads:
        # Queue both HTTP requests behind an independent lock in a known order.
        with db.session() as c:
            c.execute("SELECT FROM fixing_key FOR UPDATE")
            a = threads.submit(confirm, client, correction, f1, win_op)
            wait_for_parent_waiters(c, 1)
            b = threads.submit(confirm, client, loser, f1, lose_op)
            wait_for_parent_waiters(c, 2)
        assert ok(a.result())["state"] == "CONFIRMED"
        assert ok(b.result(), 409)["conflict"]["current_version_id"] == f2
    with db.session() as c:
        assert (
            db.one(
                c,
                "SELECT count(*) AS n FROM operation_receipt WHERE operation_id IN (%s,%s)",
                (win_op, lose_op),
            )["n"]
            == 1
        )
        assert (
            db.one(
                c,
                "SELECT count(*) AS n FROM operation_receipt WHERE operation_id=%s",
                (win_op,),
            )["n"]
            == 1
        )
        assert (
            db.one(
                c, "SELECT count(*) AS n FROM fixing_version WHERE state='CONFIRMED'"
            )["n"]
            == 1
        )
    second = f.get(f"{VERSIONS}/{f2}")
    assert (second["reason"], second["normalized_value"]) == ("公表値訂正", "0.073")
    assert second["previous_version_id"] == f1
    assert [e["event"] for e in f.get(loser_path)["history"]] == ["DRAFT"]
    for clock, expected in [
        ("10:09:59.999999", []),
        ("10:10", [f1]),
        ("12:00", [f1]),
        ("12:59:59", [f1]),
        ("13:00", [f2]),
    ]:
        items = ok(
            client.get(
                API + "/fixings", params={"as_of": at(clock), "state": "CONFIRMED"}
            )
        )["items"]
        assert [i["fixing_version_id"] for i in items] == expected
    assert f.get(f"{VERSIONS}/{f1}")["raw_line"] == FRIDAY
    assert f.get(f"/fixing-imports/{batch}")["rows"][0]["current_version_id"] == f2
    assert f.get("/fixings?state=SUPERSEDED")["items"][0]["fixing_version_id"] == f1
    assert (
        f.get(
            "/fixings?state=DRAFT&index_id=SYN-ON&tenor=ON&observation_date_to=2025-04-18"
        )["total"]
        == 1
    )

    discard = {"draft_token": loser["draft_token"], "reason": "先行確定のため破棄"}
    f.post(loser_path + "/discard", {**discard, "reason": " "}, 422)
    f.post(loser_path + "/discard", {**discard, "draft_token": str(uuid4())}, 409)
    discard_key = uuid4()
    discarded = f.post(loser_path + "/discard", discard, key=discard_key)
    assert f.post(loser_path + "/discard", discard, key=discard_key) == discarded
    assert f.get(loser_path)["draft_token"] is None
    assert (
        f.get(f"/fixing-candidates?import_id={second_batch}&selected=false")["total"]
        == 1
    )
    assert f.post(VERSIONS, revision, 201, key=create_key) == loser
    assert confirm(client, loser, f1).status_code == 409
    f.clock.write_text(at("13:01"))
    new = f.post(VERSIONS, {**revision, "previous_version_id": f2}, 201)
    ok(confirm(client, new, f2))
    new_id = new["fixing_version_id"]
    assert (
        f.post(VERSIONS, {**revision, "previous_version_id": new_id}, 409)["conflict"][
            "conflicting_version_id"
        ]
        == new_id
    )
    latest = f.post(
        VERSIONS, manual(r2, previous_version_id=new_id, reason="再照合"), 201
    )
    ok(confirm(client, latest, new_id))
    assert (
        f.post(
            VERSIONS,
            {**revision, "previous_version_id": latest["fixing_version_id"]},
            409,
        )["conflict"]["conflicting_version_id"]
        == new_id
    )
    assert f.get("/runs?kind=FIXING_IMPORT")["total"] == 2
    with db.session() as c:
        snapshot = db.one(
            c,
            "INSERT INTO fixing_set(cutoff,sealed) VALUES (%s,false) RETURNING fixing_set_id",
            (at("12:00"),),
        )["fixing_set_id"]
        c.execute(
            "INSERT INTO fixing_member SELECT %s,fixing_key_id,fixing_version_id FROM fixings_at(%s)",
            (snapshot, at("12:00")),
        )
        c.execute(
            "UPDATE fixing_set SET sealed=true WHERE fixing_set_id=%s", (snapshot,)
        )
    restore_database(pgserver, tmp_path, monkeypatch)
    original = f.get(f"{VERSIONS}/{f1}")
    assert original["fixing_set_ids"] == [str(snapshot)]
    assert original["raw_line"] == FRIDAY and original["row_no"] == 2
    assert f.get(f"/fixing-sets/{snapshot}")["members"][0]["fixing_version_id"] == f1
    record = f.get(f"/fixing-imports/{second_batch}")
    assert (
        record["target_count"] == record["confirmed_count"] == len(record["rows"]) == 1
    )
    assert [
        (v["fixing_version_id"], v["state"])
        for v in original["version_history"]
        if v["import_id"] == second_batch
    ] == [(loser["fixing_version_id"], "DISCARDED"), (new_id, "SUPERSEDED")]


@pytest.mark.parametrize("exhausted", [False, True])
def test_expired_fixing_import_attempts(flow, r2, exhausted):
    f = flow
    batch = ok(upload(f.client, r2), 202)["import_id"]
    path = "/fixing-imports/" + batch
    for number in range(1, 4):
        task = f.tick("FIXING_IMPORT", complete=False)
        assert task["attempt_no"] == number
        if number > 1:
            worker.process(stale)
            assert f.get(path)["rows"] == []
        if not exhausted and number == 3:
            worker.process(task)
            break
        with db.session() as c:
            c.execute(
                "UPDATE run SET lease_until=clock_timestamp()-interval '1 second' WHERE run_id=%s",
                (batch,),
            )
        worker.process(task)
        assert f.get(path)["target_count"] == 0
        worker.recover()
        stale = task
        rec = f.get(path)
        assert rec["status"] == ("FAILED" if number == 3 else "QUEUED")
        assert rec["reason"] == "IMPORT_LEASE_EXPIRED" and rec["rows"] == []
    worker.process(stale)
    rec = f.get(path)
    assert (
        rec["target_count"]
        == rec["success_count"]
        == len(rec["rows"])
        == (0 if exhausted else 1)
    )
    with db.session() as c:
        assert db.one(c, "SELECT original FROM fixing_import_batch")["original"] == CSV
        reasons = [
            a["reason"]
            for a in db.rows(c, "SELECT reason FROM attempt ORDER BY attempt_no")
        ]
        assert reasons == ["IMPORT_LEASE_EXPIRED"] * 2 + [
            "IMPORT_LEASE_EXPIRED" if exhausted else "SUCCEEDED"
        ]


def test_expiry_during_row_publication_rolls_back(flow, r2, monkeypatch):
    f = flow
    batch = ok(upload(f.client, r2), 202)["import_id"]
    task = f.tick("FIXING_IMPORT", complete=False)
    with db.session() as c:
        lease = db.one(c, "SELECT lease_until FROM run WHERE run_id=%s", (batch,))[
            "lease_until"
        ]
    clocks = iter([lease, lease + timedelta(microseconds=1)])
    monkeypatch.setattr(worker, "lease_clock", lambda c: next(clocks))
    worker.process(task)
    detail = f.get("/fixing-imports/" + batch)
    assert (
        detail["status"] == "RUNNING"
        and detail["rows"] == []
        and detail["target_count"] == 0
    )


@pytest.mark.parametrize(
    "contents,reason,failed",
    [
        (b"wrong header\n", "CSV_HEADER", 0),
        (CSV.replace(b"3.65", b"NaN"), "ROW_ERRORS", 1),
    ],
)
def test_failed_fixing_import(flow, r2, contents, reason, failed):
    f = flow
    batch = ok(upload(f.client, r2, contents), 202)["import_id"]
    f.tick("FIXING_IMPORT")
    record = f.get("/fixing-imports/" + batch)
    assert record["status"] == "FAILED" and record["reason"].startswith(reason)
    assert record["failed_count"] == record["target_count"] == failed
    assert record["attempt_no"] == 1 and f.get("/fixing-candidates")["total"] == 0


def test_local_fixing_workflow(database, wheel_archive, tmp_path):
    import subprocess
    import sys

    from test_browser import ROOT, environment, service, wait_for

    from pyquant.cli import seed

    env = environment(wheel_archive)
    url = env["PYQUANT_API_URL"]
    log = tmp_path / "fixing-launcher.log"
    with service([ROOT / "scripts/run-local"], env, log) as server:
        wait_for(url + API + "/system/version", server, log)
        seed(url, 2)
        subprocess.run(
            [
                sys.executable,
                EXAMPLES / "fixing_workflow.py",
                "--api",
                url,
                "--clock",
                database,
            ],
            check=True,
            timeout=45,
        )
