import logging
import signal
import threading
from uuid import uuid4

from . import irs, irs_curves
from . import requirements as req
from .db import Problem, audit, js, now, one, rows, session
from .fixing_imports import fixing_reference, parse_fixing_csv
from .markets import BASE, COMPONENTS, CREDIT, artifacts, picks
from .overnight import price_overnight_irs
from .quotes import parse_csv
from .reference import get_ref, setting
from .valuation import adjust, calibrate, day, discount, price
from .version import register_logic, worker_identity

log = logging.getLogger(__name__)
KINDS = {
    "IMPORT": "IMPORT",
    "FIXING_IMPORT": "FIXING_IMPORT",
    "BUILD": "BUILD",
    "EVAL": "EVALUATION",
}


def register(c, worker, role, logic):
    c.execute(
        "INSERT INTO worker_runtime VALUES (%s,%s,%s,clock_timestamp(),NULL)",
        (worker, logic, role),
    )


def claim(c, worker):
    run = c.execute(
        """SELECT r.* FROM run r JOIN worker_runtime w ON w.worker_id=%s WHERE r.status='QUEUED'
      AND (r.logic_id=w.logic_id OR r.kind IN ('IMPORT','FIXING_IMPORT')) AND r.kind=CASE w.role WHEN 'EVAL' THEN 'EVALUATION' ELSE w.role END
      AND w.stopped_at IS NULL AND w.last_seen_at>=clock_timestamp()-interval '30 seconds'
      AND (r.lease_until IS NULL OR r.lease_until>=clock_timestamp())
      ORDER BY r.requested_at,r.run_id LIMIT 1 FOR UPDATE OF r SKIP LOCKED""",
        (worker,),
    ).fetchone()
    if not run:
        return None
    expected = one(
        c,
        """SELECT l.version,l.git_sha,l.dirty,l.artifact_sha256,l.lock_sha256
        FROM worker_runtime w JOIN logic_version l USING(logic_id) WHERE w.worker_id=%s""",
        (worker,),
    )
    measured = worker_identity()
    if any(measured[key] != value for key, value in expected.items()):
        raise RuntimeError("Worker identity differs from its registered logic version")
    id = run["run_id"]
    n = run["attempt_no"] + 1
    a = one(
        c,
        "INSERT INTO attempt(run_id,attempt_no,worker_id,started_at) VALUES (%s,%s,%s,%s) RETURNING attempt_id",
        (id, n, worker, now()),
    )
    c.execute(
        """UPDATE run SET current_attempt_id=%s,status='RUNNING',attempt_no=%s,
      lease_until=clock_timestamp()+interval '60 seconds',started_at=coalesce(started_at,%s) WHERE run_id=%s""",
        (a["attempt_id"], n, now(), id),
    )
    audit(c, id, "RUNNING")
    return {**run, **a, "attempt_no": n}


def finish(c, r, state, why=None, success=0, failed=0, target=None):
    id = r["run_id"]
    aid = r["current_attempt_id"]
    if aid:
        c.execute(
            "UPDATE attempt SET ended_at=%s,reason=%s WHERE run_id=%s AND attempt_id=%s",
            (now(), why or state, id, aid),
        )
    publish = aid if state in ("COMPLETED", "COMPLETED_WITH_ERRORS") else None
    c.execute(
        """UPDATE run SET status=%s,reason=%s,ended_at=%s,current_attempt_id=NULL,lease_until=NULL,published_attempt_id=%s,
       success_count=%s,failed_count=%s,target_count=coalesce(%s,target_count) WHERE run_id=%s""",
        (
            state,
            why,
            now() if state != "QUEUED" else None,
            publish,
            success,
            failed,
            target,
            id,
        ),
    )
    audit(c, id, state, why or "")
    if r["kind"] == "BUILD" and state == "FAILED":
        m = c.execute(
            "UPDATE market SET state='BUILD_FAILED',current_build_id=NULL WHERE current_build_id=%s RETURNING market_id",
            (id,),
        ).fetchone()
        if m:
            audit(c, m["market_id"], "BUILD_FAILED", why or "")


def lease_clock(c):
    return one(c, "SELECT clock_timestamp() AS ts")["ts"]


def guarded(c, task):
    r = one(c, "SELECT * FROM run WHERE run_id=%s FOR UPDATE", (task["run_id"],))
    if r["current_attempt_id"] != task["attempt_id"] or r["published_attempt_id"]:
        return None
    clock = lease_clock(c)
    if r["lease_until"] is None or r["lease_until"] < clock:
        return None
    if r["status"] == "CANCEL_REQUESTED":
        finish(c, r, "CANCELLED", r["reason"])
        return None
    return r if r["status"] == "RUNNING" else None


def recover():
    with session() as c:
        expired = rows(
            c,
            """SELECT * FROM run WHERE status IN ('QUEUED','RUNNING','CANCEL_REQUESTED')
            AND lease_until<clock_timestamp() ORDER BY run_id FOR UPDATE SKIP LOCKED""",
        )
        for r in expired:
            if r["lease_until"] >= one(c, "SELECT clock_timestamp() AS ts")["ts"]:
                continue
            if r["status"] == "CANCEL_REQUESTED":
                finish(c, r, "CANCELLED", r["reason"])
            elif r["kind"] == "BUILD":
                finish(c, r, "FAILED", "BUILD_LEASE_EXPIRED")
            else:
                why = (
                    "IMPORT_LEASE_EXPIRED"
                    if r["kind"] in ("IMPORT", "FIXING_IMPORT")
                    else "LEASE_EXPIRED"
                )
                finish(c, r, "FAILED" if r["attempt_no"] >= 3 else "QUEUED", why)


def prepare_restored_db():
    # A database backup includes historical attempts pointing to their worker IDs.
    # These registrations refer to processes on the source system.
    with session() as c:
        c.execute(
            "UPDATE worker_runtime SET stopped_at=clock_timestamp() WHERE stopped_at IS NULL"
        )
        c.execute("""UPDATE run SET lease_until=clock_timestamp()-interval '1 second'
                     WHERE lease_until IS NOT NULL AND status IN ('QUEUED','RUNNING','CANCEL_REQUESTED')""")
    recover()


def import_file(task):
    id = task["run_id"]
    with session() as c:
        batch = one(c, "SELECT * FROM import_batch WHERE import_id=%s", (id,))
        units = setting(c, batch["build_setting_id"])["rules"]["units"]
    records = parse_csv(batch["original"], units)
    with session() as c:
        current = guarded(c, task)
        if not current:
            return
        ok = 0
        for r in records:
            c.execute(
                "INSERT INTO import_row VALUES (%s,%s,%s,%s)",
                (
                    id,
                    r["row_no"],
                    r["raw_line"],
                    js(r["issue"]) if "issue" in r else None,
                ),
            )
            if "quote" in r:
                c.execute(
                    """INSERT INTO quote_version(import_id,row_no,quote_key,raw_value,raw_unit,normalized_value,observed_at,source)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (id, r["row_no"], *r["quote"]),
                )
                ok += 1
        finish_import(c, current, len(records), ok)


def finish_import(c, current, total, ok):
    finish(
        c,
        current,
        "SUCCEEDED" if ok == total else "PARTIAL" if ok else "FAILED",
        "ROW_ERRORS" if ok < total else None,
        ok,
        total - ok,
        total,
    )


def import_fixings(task):
    import_id = task["run_id"]
    with session() as c:
        batch = one(
            c,
            "SELECT ref_id, original FROM fixing_import_batch WHERE import_id=%s",
            (import_id,),
        )
        ref = fixing_reference(c, batch["ref_id"])
    records = parse_fixing_csv(batch["original"], ref)
    with session() as c:
        current = guarded(c, task)
        if not current:
            return
        with c.cursor() as cursor:
            cursor.executemany(
                """INSERT INTO fixing_import_row(import_id,row_no,raw_line,index_id,tenor,observation_date,
                       raw_value,raw_unit,normalized_value,published_at,source,issue)
                   VALUES (%(import_id)s,%(row_no)s,%(raw_line)s,%(index_id)s,%(tenor)s,%(observation_date)s,
                       %(raw_value)s,%(raw_unit)s,%(normalized_value)s,%(published_at)s,%(source)s,%(issue)s)""",
                (
                    {
                        **row,
                        "import_id": import_id,
                        "issue": js(row["issues"]) if row["issues"] else None,
                    }
                    for row in records
                ),
            )
        if current["lease_until"] < lease_clock(c):
            # The parent lock excludes renewal while rows are being written.
            c.rollback()
            return
        finish_import(
            c,
            current,
            len(records),
            sum(row["normalized_value"] is not None for row in records),
        )


def build_market(task):
    id = task["run_id"]
    with session() as c:
        build = one(c, "SELECT * FROM build WHERE build_attempt_id=%s", (id,))
        mid = build["market_id"]
        m = one(c, "SELECT * FROM market WHERE market_id=%s", (mid,))
        existing = artifacts(c, mid)
        selected = {q["quote_key"]: q for q in picks(c, mid)}
        rules = setting(c, m["build_setting_id"], "BUILD")["rules"]
        ref = get_ref(c, m["ref_id"])
        cal = ref["calendar"]
        snapshot = req.snapshot(c, build["fixing_set_id"])
    t = m["market_date"]
    specs = rules.get("components", {})
    end = None if specs else adjust(day(rules["end"]), cal)
    new = {}
    for key in specs or COMPONENTS:
        if key not in build["component_keys"] or key in existing:
            continue
        quote = selected.get(COMPONENTS.get(key))
        if not specs and not quote:
            raise Problem("MISSING_QUOTE", f"{COMPONENTS[key]} を採用してください")
        df = spread = parent = iterations = None
        if specs:
            quote, end, df, iterations = irs_curves.calibrate_component(
                specs[key], selected, ref, t, m["fixing_cutoff"], snapshot
            )
        elif key == BASE:
            df, iterations = calibrate(
                t, day(rules["start"]), end, float(quote["normalized_value"]), cal
            )
        else:
            dep = existing.get(BASE) or new.get(BASE)
            if not dep:
                raise Problem("MISSING_CURVE", "基準カーブの構築が必要です")
            parent = dep["artifact_id"]
            spread = quote["normalized_value"]
            discount(t, end, dep["terminal_df"], spread, end)
        new[key] = {
            "artifact_id": uuid4(),
            "component_key": key,
            "build_attempt_id": id,
            "parent_artifact_id": parent,
            "quote_version_id": quote["quote_version_id"],
            "origin": t,
            "end_date": end,
            "terminal_df": df,
            "annual_spread": spread,
            "iterations": iterations,
        }
    with session() as c:
        r = guarded(c, task)
        if not r:
            return
        m = one(c, "SELECT * FROM market WHERE market_id=%s FOR UPDATE", (mid,))
        if (
            m["state"] != "BUILDING"
            or m["current_build_id"] != id
            or m["revision"] != build["revision"]
        ):
            raise Problem("STALE_BUILD", "構築対象が更新されました")
        for key, a in new.items():
            c.execute(
                """INSERT INTO artifact VALUES (%(artifact_id)s,%(component_key)s,%(build_attempt_id)s,%(parent_artifact_id)s,%(quote_version_id)s,
                %(origin)s,%(end_date)s,%(terminal_df)s,%(annual_spread)s,%(iterations)s)""",
                a,
            )
            c.execute(
                "INSERT INTO market_component VALUES (%s,%s,%s)",
                (mid, key, a["artifact_id"]),
            )
        state = (
            "QA_PENDING"
            if set(existing) | set(new) == set(specs or COMPONENTS)
            and not m["refresh_required_components"]
            else "DRAFT"
        )
        c.execute(
            "UPDATE market SET state=%s,current_build_id=NULL WHERE market_id=%s",
            (state, mid),
        )
        audit(c, mid, state)
        finish(c, r, "SUCCEEDED", success=len(build["component_keys"]))


def evaluate(task):
    id = task["run_id"]
    aid = task["attempt_id"]
    with session() as c:
        ctx = one(
            c,
            "SELECT ctx.* FROM evaluation e JOIN context ctx USING(context_id) WHERE job_id=%s",
            (id,),
        )
        built = artifacts(c, ctx["market_id"])
        members = rows(
            c,
            "SELECT tv.* FROM context_member cm JOIN trade_version tv USING(trade_version_id,trade_id) WHERE context_id=%s ORDER BY trade_id",
            (ctx["context_id"],),
        )
        irs_inputs = {
            t["trade_version_id"]: irs.valuation_inputs(c, t, ctx, built)
            for t in members
            if t["product"] == "IRS"
        }
        snapshot = req.snapshot(c, ctx["fixing_set_id"]) if irs_inputs else {}
        payments = rows(
            c,
            "SELECT p.* FROM payment p JOIN context_member cm USING(trade_version_id) WHERE context_id=%s ORDER BY payment_date",
            (ctx["context_id"],),
        )
    by_version = {}
    for p in payments:
        by_version.setdefault(p["trade_version_id"], []).append(p)

    def lookup(d):
        if BASE not in built or CREDIT not in built:
            raise Problem("MISSING_CURVE", "信用調整済みカーブがありません")
        base, credit = built[BASE], built[CREDIT]
        return discount(
            base["origin"],
            base["end_date"],
            base["terminal_df"],
            credit["annual_spread"],
            d,
            credit["artifact_id"],
        ), credit["artifact_id"]

    success = 0
    for t in members:
        tid, vid, ccy = t["trade_id"], t["trade_version_id"], t["cf_ccy"]
        try:
            if vid in irs_inputs:
                result = price_overnight_irs(**irs_inputs[vid], snapshot=snapshot)
                payment_keys = {(p["leg"], p["period_no"]): p for p in by_version[vid]}
                for cf in result["cashflows"]:
                    payment = payment_keys[cf["leg"], cf["period_no"]]
                    cf.update(
                        event_key=payment["event_key"], payment_no=payment["payment_no"]
                    )
            else:
                result = price(
                    t, by_version.get(vid, []), ctx["valuation_date"], lookup
                )
            code = None
        except (Problem, ArithmeticError) as exc:
            result = None
            code = exc.body["code"] if isinstance(exc, Problem) else "NON_FINITE_RESULT"
        with session() as c:
            if not guarded(c, task):
                return
            bond = result.get("bond_price", {}) if result else {}
            c.execute(
                """INSERT INTO unit_result VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    id,
                    aid,
                    tid,
                    vid,
                    ccy,
                    result["pv"] if result else None,
                    code,
                    bond.get("settlement_date"),
                    bond.get("clean"),
                    bond.get("dirty"),
                    bond.get("accrued"),
                ),
            )
            if result:
                for cf in result["cashflows"]:
                    c.execute(
                        "INSERT INTO pv_cf VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            id,
                            aid,
                            tid,
                            ccy,
                            vid,
                            cf["event_key"],
                            cf["payment_no"],
                            cf["payment_date"],
                            cf["amount"],
                            cf["discount_artifact_id"],
                            cf["discount_factor"],
                            cf["discounted_amount"],
                        ),
                    )
                    for obs in cf.get("observations", []):
                        c.execute(
                            """INSERT INTO pv_observation VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                            (
                                id,
                                aid,
                                tid,
                                ccy,
                                cf["event_key"],
                                cf["payment_no"],
                                obs["observation_no"],
                                vid,
                                cf["period_no"],
                                obs["rate"],
                                ctx["fixing_set_id"]
                                if obs["fixing_version_id"]
                                else None,
                                obs["fixing_version_id"],
                                obs["forecast_artifact_id"],
                            ),
                        )
                success += 1
    with session() as c:
        r = guarded(c, task)
        if not r:
            return
        count = one(
            c,
            "SELECT count(*) n FROM unit_result WHERE job_id=%s AND attempt_id=%s",
            (id, aid),
        )["n"]
        if count != r["target_count"]:
            raise RuntimeError("Incomplete output units")
        failed = count - success
        state = (
            "COMPLETED"
            if not failed
            else "COMPLETED_WITH_ERRORS"
            if success
            else "FAILED"
        )
        finish(c, r, state, None if success else "ALL_UNITS_FAILED", success, failed)


def process(task):
    try:
        {
            "IMPORT": import_file,
            "FIXING_IMPORT": import_fixings,
            "BUILD": build_market,
            "EVALUATION": evaluate,
        }[task["kind"]](task)
    except Exception as exc:
        log.exception("Run %s failed", task["run_id"])
        with session() as c:
            r = guarded(c, task)
            if r:
                retry = (
                    not isinstance(exc, Problem)
                    and r["kind"] != "BUILD"
                    and r["attempt_no"] < 3
                )
                why = (
                    (exc.body["code"] + ": " + str(exc))
                    if isinstance(exc, Problem)
                    else "WORKER_ERROR"
                )
                finish(c, r, "QUEUED" if retry else "FAILED", why)


def work(role):
    identity = worker_identity()
    wid = uuid4()
    with session() as c:
        register(c, wid, role, register_logic(c, identity))
    stop = threading.Event()

    previous_term = signal.signal(signal.SIGTERM, lambda *_: stop.set())

    def notify():
        while not stop.wait(10):
            try:
                with session() as c:
                    c.execute(
                        "UPDATE worker_runtime SET last_seen_at=clock_timestamp() WHERE worker_id=%s AND stopped_at IS NULL",
                        (wid,),
                    )
                    task = c.execute(
                        """SELECT r.run_id,a.attempt_id FROM run r JOIN attempt a ON a.attempt_id=r.current_attempt_id
                      WHERE a.worker_id=%s AND r.status IN ('RUNNING','CANCEL_REQUESTED')""",
                        (wid,),
                    ).fetchone()
                    if task and guarded(c, task):
                        c.execute(
                            "UPDATE run SET lease_until=clock_timestamp()+interval '60 seconds' WHERE run_id=%s",
                            (task["run_id"],),
                        )
            except Exception:
                log.exception("Worker heartbeat failed")

    thread = threading.Thread(target=notify, daemon=True)
    thread.start()
    try:
        while not stop.is_set():
            with session() as c:
                task = claim(c, wid)
            if task:
                process(task)
            else:
                stop.wait(0.3)
    finally:
        stop.set()
        thread.join()
        signal.signal(signal.SIGTERM, previous_term)
        with session() as c:
            c.execute(
                "UPDATE worker_runtime SET stopped_at=clock_timestamp() WHERE worker_id=%s",
                (wid,),
            )
