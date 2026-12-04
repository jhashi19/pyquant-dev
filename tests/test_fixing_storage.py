from copy import deepcopy
from io import BytesIO
from pathlib import Path

import psycopg
import pytest
from helpers import send

from pyquant import cli, db, worker
from pyquant.reference import BUILD_RULES_2, REF_RULES_2


@pytest.fixture
def seed_stage(client, monkeypatch):
    def open_request(req, timeout):
        resp = client.post(
            req.full_url, content=req.data, headers=dict(req.header_items())
        )
        resp.raise_for_status()
        return BytesIO(resp.content)

    monkeypatch.setattr(cli, "urlopen", open_request)
    return lambda stage: cli.seed("http://testserver", stage)


def test_seed_replays_and_publishes_both_formats(seed_stage):
    for stage in [1, 2, 2, 1]:
        seed_stage(stage)
    with db.session() as c:
        ref = db.one(c, "SELECT * FROM reference_set WHERE version_no=2")
        assert ref["state"] == "PUBLISHED" and ref["rules"] == REF_RULES_2
        versions = db.rows(c, "SELECT * FROM setting ORDER BY setting_key")
        assert [s["setting_key"] for s in versions] == [
            "B1",
            "B2",
            "E1",
            "E2",
            "P1",
            "P2",
        ]
        assert all(s["state"] == "PUBLISHED" for s in versions)
        assert all(
            s["ref_id"] == ref["ref_id"] for s in versions if s["version_no"] == 2
        )
        assert versions[1]["rules"] == BUILD_RULES_2
        assert db.one(c, "SELECT count(*) AS n FROM reference_set")["n"] == 2


def test_reject_unsupported_reference_and_build_rules(client, seed_stage):
    seed_stage(2)
    with db.session() as c:
        ref = str(db.one(c, "SELECT ref_id FROM reference_set")["ref_id"])
    cases = [
        (("index_conventions", "SYN-ON", "publication_lag_business_days"), True),
        (("index_conventions", "SYN-ON", "unexpected"), 1),
        (("index_conventions", "BOGUS"), "junk"),
        (("coupon_rules", "EXTRA"), 123),
        (("coupon_rules", "SYN-365-P1", "lookback"), False),
        (("qa_tolerance_bp",), False),
        (("unexpected_key",), "x"),
        (("components", "JPY_DISCOUNT", "unexpected_key"), "x"),
    ]
    for number, (path, value) in enumerate(cases, 3):
        is_ref = path[0] in {"index_conventions", "coupon_rules"}
        rules = deepcopy(REF_RULES_2 if is_ref else BUILD_RULES_2)
        parent = rules
        for part in path[:-1]:
            parent = parent[part]
        parent[path[-1]] = value
        payload = {"version_no": number, "rules": rules, "reason": "検証"}
        if is_ref:
            payload["valid_from"] = "2025-04-01T00:00:00+09:00"
            created = send(client, "/reference-sets", payload)
            assert created.status_code == 201
            response = send(
                client, f"/reference-sets/{created.json()['ref_id']}/validate"
            )
        else:
            payload.update(kind="BUILD", setting_key="B", ref_id=ref)
            created = send(client, "/settings", payload)
            assert created.status_code == 201
            response = send(client, f"/settings/{created.json()['setting_id']}/publish")
        assert response.status_code == 422, path
        assert response.json()["code"] == (
            "INVALID_REFERENCE" if is_ref else "INVALID_SETTING"
        )


def test_list_and_recover_fixing_import(client):
    with db.session() as c:
        run = db.one(
            c,
            """INSERT INTO run(kind,status,requested_at,attempt_no,lease_until)
                         VALUES ('FIXING_IMPORT','RUNNING',now(),3,now()-interval '1 minute')
                         RETURNING run_id""",
        )["run_id"]
    worker.recover()
    for query in ("", "?kind=FIXING_IMPORT"):
        response = client.get("/api/v1/runs" + query)
        assert response.status_code == 200
        (row,) = response.json()["items"]
        assert row["run_id"] == str(run)
        assert (row["count_unit"], row["display_state"], row["reason"]) == (
            "ROW",
            "FAILED",
            "IMPORT_LEASE_EXPIRED",
        )


def test_fixing_history_members_and_csv_reuse(client, seed_stage):
    seed_stage(2)
    with db.session() as c:
        ref = db.one(c, "SELECT ref_id FROM reference_set WHERE version_no=2")["ref_id"]
        key = db.one(
            c,
            """INSERT INTO fixing_key(index_id,tenor,observation_date)
                         VALUES ('SYN-ON','ON','2025-04-18') RETURNING fixing_key_id""",
        )["fixing_key_id"]
        batch = db.one(
            c,
            """INSERT INTO run(kind,status,requested_at) VALUES
                            ('FIXING_IMPORT','SUCCEEDED',now()) RETURNING run_id""",
        )["run_id"]
        c.execute(
            "INSERT INTO fixing_import_batch(import_id,ref_id,filename,original) VALUES (%s,%s,'rates.csv',%s)",
            (batch, ref, b"fixture"),
        )
        c.execute(
            """INSERT INTO fixing_import_row(import_id,row_no,raw_line,index_id,tenor,observation_date,
                     raw_value,raw_unit,normalized_value,published_at,source)
                     VALUES (%s,2,'synthetic','SYN-ON','ON','2025-04-18',
                     '3.65','%%',0.0365000,'2025-04-21 10:00+09','SYNTHETIC')""",
            (batch,),
        )

        def draft(number, previous=None):
            csv = previous is None
            return db.one(
                c,
                """INSERT INTO fixing_version(fixing_key_id,version_no,previous_version_id,ref_id,
                source_kind,source,import_id,row_no,raw_value,raw_unit,normalized_value,published_at,recorded_at,reason)
                VALUES (%s,%s,%s,%s,%s,'SYNTHETIC',%s,%s,%s,'%%',%s,%s,%s,%s) RETURNING fixing_version_id""",
                (
                    key,
                    number,
                    previous,
                    ref,
                    "CSV" if csv else "MANUAL",
                    batch if csv else None,
                    2 if csv else None,
                    "3.65" if csv else "7.30",
                    "0.0365000" if csv else "0.073",
                    "2025-04-21 10:00+09" if csv else "2025-04-21 12:30+09",
                    "2025-04-21 10:05+09" if csv else "2025-04-21 12:45+09",
                    "" if csv else "訂正",
                ),
            )["fixing_version_id"]

        def confirm(version, stamp):
            c.execute(
                """UPDATE fixing_version SET state='CONFIRMED',confirmed_at=%s,draft_token=NULL
                         WHERE fixing_version_id=%s""",
                (stamp, version),
            )

        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("DELETE FROM fixing_key WHERE fixing_key_id=%s", (key,))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("INSERT INTO fixing_set(cutoff) VALUES (now())")
            c.execute("DELETE FROM fixing_set")
        discarded = draft(1)
        with pytest.raises(psycopg.errors.UniqueViolation), c.transaction():
            draft(2)
        c.execute(
            """UPDATE fixing_version SET state='DISCARDED',draft_token=NULL,discard_reason='取込確認'
                  WHERE fixing_version_id=%s""",
            (discarded,),
        )
        f1 = draft(2)
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            confirm(f1, "2025-04-21 09:59+09")
        confirm(f1, "2025-04-21 10:10+09")
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                "UPDATE fixing_key SET current_version_id=NULL WHERE fixing_key_id=%s",
                (key,),
            )
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                "UPDATE fixing_version SET state='SUPERSEDED' WHERE fixing_version_id=%s",
                (f1,),
            )
        old_set = db.one(
            c,
            """INSERT INTO fixing_set(cutoff,sealed) VALUES
                       ('2025-04-21 12:00+09',false) RETURNING fixing_set_id""",
        )["fixing_set_id"]
        c.execute("INSERT INTO fixing_member VALUES (%s,%s,%s)", (old_set, key, f1))
        c.execute(
            "UPDATE fixing_set SET sealed=true WHERE fixing_set_id=%s", (old_set,)
        )
        f2 = draft(3, f1)
        stale = draft(4, f1)
        confirm(f2, "2025-04-21 13:00+09")
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            confirm(stale, "2025-04-21 13:01+09")
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                "UPDATE fixing_version SET normalized_value=0 WHERE fixing_version_id=%s",
                (f1,),
            )
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("INSERT INTO fixing_member VALUES (%s,%s,%s)", (old_set, key, f2))
        for clock, expected in [
            ("10:09:59", []),
            ("10:10", [f1]),
            ("12:59:59", [f1]),
            ("13:00", [f2]),
        ]:
            at = db.rows(
                c,
                "SELECT fixing_version_id FROM fixings_at(%s)",
                ("2025-04-21 " + clock + "+09",),
            )
            assert [row["fixing_version_id"] for row in at] == expected
        assert (
            db.one(c, "SELECT current_version_id FROM fixing_key")["current_version_id"]
            == f2
        )
    frozen = client.get(f"/api/v1/fixing-sets/{old_set}").json()
    assert frozen["count"] == 1
    assert frozen["members"][0]["fixing_version_id"] == str(f1)
    assert frozen["members"][0]["row_no"] == 2
    assert frozen["members"][0]["normalized_value"] == "0.0365"


def test_migrate_populated_stage_one(database):
    # Install the original schema in an isolated namespace in the test DB.
    migrations = sorted((Path(db.__file__).parent / "migrations").glob("*.sql"))
    with db.session() as c:
        c.execute("CREATE SCHEMA stage_one")
        c.execute("SET LOCAL search_path=stage_one,public")
        for path in migrations[:3]:
            c.execute(path.read_text())
        ref = db.one(
            c,
            """INSERT INTO reference_set(set_key,version_no,valid_from,state,rules,reason)
                  VALUES ('STANDARD',1,now(),'PUBLISHED','{}','seed') RETURNING ref_id""",
        )["ref_id"]
        trade = db.one(
            c,
            """INSERT INTO trade_version(product,version_state,ref_id,effective_from,committed_at,
                  notional,redemption_amount,purchase_amount,trade_date,settlement_date,maturity_date,
                  side,book_key,issuer_key,cf_ccy,collateral_ccy,payment_rule)
                  VALUES ('DISCOUNT_BOND','COMMITTED',%s,now(),now(),1000000,1000000,975000,
                  '2025-04-10','2025-04-14','2026-04-15','BUY','BOOK','ISSUER','JPY','JPY','MF')
                  RETURNING trade_version_id""",
            (ref,),
        )["trade_version_id"]
        c.execute(
            "INSERT INTO payment VALUES (%s,'REDEEM',1,'2026-04-15','2026-04-15','JPY',1000000)",
            (trade,),
        )
        original = db.one(
            c, "INSERT INTO fixing_set(cutoff) VALUES (now()) RETURNING *"
        )
        c.execute(
            """WITH cfg AS (INSERT INTO setting(kind,setting_key,version_no,ref_id,state,rules,reason)
                    VALUES ('BUILD','B1',1,%s,'PUBLISHED','{}','seed') RETURNING setting_id),
                logic AS (INSERT INTO logic_version(version,git_sha,dirty,artifact_sha256,lock_sha256)
                    VALUES ('test','stage-one',false,'artifact','lock') RETURNING logic_id),
                m AS (INSERT INTO market(scope,market_date,ref_id,build_setting_id,build_logic_id,
                       fixing_set_id,observation_cutoff,fixing_cutoff,state)
                    SELECT 'JPY_SYN','2025-04-15',%s,setting_id,logic_id,%s,now(),now(),'DRAFT'
                    FROM cfg,logic RETURNING market_id),
                r AS (INSERT INTO run(kind,status,requested_at) VALUES ('BUILD','SUCCEEDED',now()) RETURNING run_id)
                INSERT INTO build SELECT run_id,market_id,1,ARRAY['JPY_DISCOUNT'] FROM r,m""",
            (ref, ref, original["fixing_set_id"]),
        )
        for path in migrations[3:5]:
            c.execute(path.read_text())
        # 005 admitted this incomplete historical version. 006 must identify it
        # and roll back, leaving the existing bond and its payments intact.
        upgrade = migrations[5].read_text()
        with (
            pytest.raises(
                psycopg.errors.CheckViolation, match="complete fixed and floating terms"
            ),
            c.transaction(),
        ):
            c.execute(
                """INSERT INTO trade_version(product,version_state,committed_at,ref_id,effective_from,
                       notional,trade_date,book_key,cf_ccy,collateral_ccy)
                       SELECT 'IRS','SUPERSEDED',committed_at,ref_id,effective_from,notional,trade_date,
                       book_key,cf_ccy,collateral_ccy FROM trade_version WHERE trade_version_id=%s""",
                (trade,),
            )
            c.execute(upgrade)
        for path in migrations[5:]:
            c.execute(path.read_text())
        row = db.one(c, "SELECT * FROM payment WHERE trade_version_id=%s", (trade,))
        assert (row["amount"], row["leg"], row["period_no"]) == (1000000, None, None)
        assert db.one(c, "SELECT * FROM fixing_set") == {**original, "sealed": True}
        assert db.rows(c, "SELECT * FROM fixing_member") == []
        new_set = db.one(
            c, "INSERT INTO fixing_set(cutoff) VALUES (now()) RETURNING fixing_set_id"
        )
        c.execute("UPDATE market SET fixing_set_id=%s", (new_set["fixing_set_id"],))
        assert (
            db.one(c, "SELECT fixing_set_id FROM build")["fixing_set_id"]
            == original["fixing_set_id"]
        )


@pytest.fixture
def irs_draft(seed_stage):
    seed_stage(2)
    with db.session() as c:
        rid = db.one(c, "SELECT ref_id FROM reference_set WHERE version_no=2")["ref_id"]
        trade = db.one(
            c,
            """INSERT INTO trade_version(product,ref_id,book_key,cf_ccy,collateral_ccy,
            notional,trade_date,effective_from) VALUES ('IRS',%s,'SYN-BOOK-1','JPY','JPY',
            1000000,'2025-04-18','2025-04-18 00:00+09') RETURNING trade_version_id,trade_id""",
            (rid,),
        )
        vid, tid = trade["trade_version_id"], trade["trade_id"]
        c.execute("INSERT INTO irs_terms(trade_version_id) VALUES (%s)", (vid,))
        c.execute(
            """UPDATE irs_terms SET receive_float=true,spread=0,index_id='SYN-ON',tenor='ON',
                          fixed_schedule='{}',float_schedule='{}' WHERE trade_version_id=%s""",
            (vid,),
        )
        for leg, amount in [("FIXED", -400), ("FLOAT", None)]:
            c.execute(
                "INSERT INTO irs_period VALUES (%s,%s,1,'2025-04-18','2025-04-22','2025-04-23')",
                (vid, leg),
            )
            c.execute(
                "INSERT INTO payment VALUES (%s,%s,1,'2025-04-22','2025-04-23','JPY',%s,%s,1)",
                (vid, leg, amount, leg),
            )
        for no, start, end in [
            (1, "2025-04-18", "2025-04-21"),
            (2, "2025-04-21", "2025-04-22"),
        ]:
            c.execute(
                """INSERT INTO irs_observation VALUES (%s,'FLOAT',1,%s,'SYN-ON',%s,%s,%s,%s,%s)""",
                (vid, no, start, end, start, end, end + " 10:00+09"),
            )
    return rid, vid, tid


def test_irs_published_schedule(irs_draft):
    _, vid, _ = irs_draft
    commit_trade = "UPDATE trade_version SET version_state='COMMITTED', committed_at=now() WHERE trade_version_id=%s"
    with db.session() as c:
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                """INSERT INTO trade_version(product,version_state,committed_at,ref_id,effective_from,
                       notional,trade_date,book_key,cf_ccy,collateral_ccy)
                       SELECT product,'SUPERSEDED',now(),ref_id,effective_from,notional,trade_date,
                       book_key,cf_ccy,collateral_ccy FROM trade_version WHERE trade_version_id=%s""",
                (vid,),
            )
        # Both states visible to historical pricing require complete terms.
        for state in ("COMMITTED", "SUPERSEDED"):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(
                    "UPDATE trade_version SET version_state=%s, committed_at=now() WHERE trade_version_id=%s",
                    (state, vid),
                )
        c.execute(
            "UPDATE irs_terms SET fixed_rate=0.0365 WHERE trade_version_id=%s", (vid,)
        )
        for edits in [
            "observation_date='2020-01-01',next_business_date='2020-01-02',applied_from='2020-01-01',applied_to='2020-01-02'",
            "observation_date='2025-04-18'",
            "applied_from='2025-04-20',observation_date='2025-04-20'",
        ]:
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(
                    "UPDATE irs_observation SET "
                    + edits
                    + " WHERE trade_version_id=%s AND observation_no=2",
                    (vid,),
                )
                c.execute(commit_trade, (vid,))
        for start, end in [
            ("2025-04-21", "2025-04-24"),
            ("2025-04-10", "2025-04-15"),
            ("2025-04-23", "2025-04-24"),
        ]:
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(
                    "INSERT INTO irs_period VALUES (%s,'FIXED',2,%s,%s,%s)",
                    (vid, start, end, end),
                )
                c.execute(
                    "INSERT INTO payment VALUES (%s,'FIXED',2,%s,%s,'JPY',-100,'FIXED',2)",
                    (vid, end, end),
                )
                c.execute(commit_trade, (vid,))
        # A split fixed schedule is valid alongside the single floating coupon.
        c.execute(
            "UPDATE irs_period SET end_date='2025-04-21',payment_date='2025-04-22' WHERE trade_version_id=%s AND leg='FIXED'",
            (vid,),
        )
        c.execute(
            "UPDATE payment SET unadjusted_date='2025-04-21',payment_date='2025-04-22',amount=-300 WHERE trade_version_id=%s AND leg='FIXED'",
            (vid,),
        )
        c.execute(
            "INSERT INTO irs_period VALUES (%s,'FIXED',2,'2025-04-21','2025-04-22','2025-04-23')",
            (vid,),
        )
        c.execute(
            "INSERT INTO payment VALUES (%s,'FIXED',2,'2025-04-22','2025-04-23','JPY',-100,'FIXED',2)",
            (vid,),
        )
        c.execute(commit_trade, (vid,))
        c.execute(
            "UPDATE trade_version SET version_state='SUPERSEDED' WHERE trade_version_id=%s",
            (vid,),
        )
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE payment SET amount=0 WHERE trade_version_id=%s", (vid,))


def test_irs_commit_and_trial_observation(flow, baseline, irs_draft):
    rid, vid, tid = irs_draft
    _, _, market = baseline
    with db.session() as c:
        c.execute(
            "UPDATE irs_terms SET fixed_rate=0.0365 WHERE trade_version_id=%s", (vid,)
        )
        c.execute(
            "UPDATE trade_version SET version_state='COMMITTED', committed_at=now() WHERE trade_version_id=%s",
            (vid,),
        )
        key = db.one(
            c,
            """INSERT INTO fixing_key(index_id,tenor,observation_date)
            VALUES ('SYN-ON','ON','2025-04-18') RETURNING fixing_key_id""",
        )["fixing_key_id"]
        fid = db.one(
            c,
            """INSERT INTO fixing_version(fixing_key_id,version_no,ref_id,source_kind,source,
            raw_value,raw_unit,normalized_value,published_at,recorded_at)
            VALUES (%s,1,%s,'MANUAL','SYN','3.65','%%',0.0365000,'2025-04-21 10:00+09','2025-04-21 10:05+09')
            RETURNING fixing_version_id""",
            (key, rid),
        )["fixing_version_id"]
        c.execute(
            """UPDATE fixing_version SET state='CONFIRMED',draft_token=NULL,confirmed_at='2025-04-21 10:10+09'
                     WHERE fixing_version_id=%s""",
            (fid,),
        )
        fs = db.one(
            c,
            """INSERT INTO fixing_set(cutoff,sealed) VALUES ('2025-04-21 12:00+09',false)
                     RETURNING fixing_set_id""",
        )["fixing_set_id"]
        c.execute("INSERT INTO fixing_member VALUES (%s,%s,%s)", (fs, key, fid))
        c.execute("UPDATE fixing_set SET sealed=true WHERE fixing_set_id=%s", (fs,))
        # Exercise the trial storage directly; the IRS job endpoint belongs to a later step.
        ctx = db.one(
            c,
            """INSERT INTO context(market_id,fixing_set_id,ref_id,pricing_setting_id,execution_setting_id,
            eval_logic_id,valuation_date,trade_as_of,trade_record_cutoff,market_cutoff,fixing_cutoff,ref_as_of,requested,resolved_at)
            SELECT %s,%s,%s,p.setting_id,e.setting_id,%s,'2025-04-21',now(),now(),now(),'2025-04-21 12:00+09',now(),'{}',now()
            FROM setting p,setting e WHERE p.setting_key='P2' AND e.setting_key='E2' RETURNING context_id""",
            (market["market_id"], fs, rid, flow.logic),
        )["context_id"]
        c.execute("INSERT INTO context_member VALUES (%s,%s,%s,'JPY')", (ctx, tid, vid))
        job = db.one(
            c,
            "INSERT INTO run(kind,status,requested_at) VALUES ('EVALUATION','RUNNING',now()) RETURNING run_id",
        )["run_id"]
        c.execute(
            "INSERT INTO evaluation VALUES (%s,%s,NULL,'PV',gen_random_uuid())",
            (job, ctx),
        )
        attempt = db.one(
            c,
            """INSERT INTO attempt(run_id,attempt_no,worker_id,started_at)
                          VALUES (%s,1,%s,now()) RETURNING attempt_id""",
            (job, flow.workers["EVAL"]),
        )["attempt_id"]
        c.execute(
            """INSERT INTO unit_result(job_id,attempt_id,trade_id,trade_version_id,result_ccy,pv)
                     VALUES (%s,%s,%s,%s,'JPY',100.06)""",
            (job, attempt, tid, vid),
        )
        discount_id = next(
            a["artifact_id"]
            for a in market["components"]
            if a["component_key"] == "JPY_DISCOUNT"
        )
        c.execute(
            """INSERT INTO pv_cf VALUES (%s,%s,%s,'JPY',%s,'FLOAT',1,'2025-04-23',500.06,%s,1,500.06)""",
            (job, attempt, tid, vid, discount_id),
        )

        def record(no):
            c.execute(
                """INSERT INTO pv_observation VALUES (%s,%s,%s,'JPY','FLOAT',1,%s,%s,1,0.0365,%s,%s,NULL)""",
                (job, attempt, tid, no, vid, fs, fid),
            )

        record(1)
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            record(2)  # Friday's actual cannot be attached to Monday's observation.
