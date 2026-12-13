from datetime import date, datetime, time, timedelta
from math import fsum
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, Field

from . import requirements as req
from .contracts import (
    ContextDetail,
    JobDetail,
    JobReceipt,
    PvResults,
    RequiredReason,
    RequirementReport,
    fixing_error_responses,
    submission_responses,
)
from .db import (
    Problem,
    action,
    audit,
    encoded,
    history,
    js,
    now,
    one,
    page,
    require_reason,
    rows,
    session,
    write,
)
from .irs_curves import FORECAST_KEYS
from .markets import artifacts, build_report
from .reference import setting
from .version import live_versions, unique_logic

router = APIRouter()
REPLAYABLE = {"COMPLETED", "COMPLETED_WITH_ERRORS", "CANCELLED", "FAILED"}
FINAL = REPLAYABLE | {"REJECTED"}
Key = Annotated[UUID, Header(alias="Idempotency-Key")]


class MarketSelection(BaseModel):
    mode: Literal["LATEST", "EXPLICIT"]
    scope: str | None = None
    market_id: UUID | None = None


class PvInput(BaseModel):
    valuation_date: date
    trade_ids: list[UUID] = Field(min_length=1)
    trade_as_of: AwareDatetime
    trade_record_cutoff: AwareDatetime
    market: MarketSelection
    market_cutoff: AwareDatetime
    fixing_cutoff: AwareDatetime
    ref_as_of: AwareDatetime
    ref_id: UUID | None = None
    pricing_setting_id: UUID
    execution_setting_id: UUID
    report_ccy: str | None = None


class Submit(BaseModel):
    context_id: UUID


class Cancel(BaseModel):
    reason: RequiredReason


def context_detail(c, id):
    ctx = one(
        c,
        """SELECT c.*,m.build_setting_id,m.stopped_at,m.fixing_set_id AS market_fixing_set_id,m.fixing_cutoff AS market_fixing_cutoff,
            (SELECT count(*) FROM fixing_member f WHERE f.fixing_set_id=c.fixing_set_id) AS fixing_count
            FROM context c JOIN market m USING(market_id) WHERE context_id=%s""",
        (id,),
    )
    existing = c.execute(
        "SELECT job_id FROM evaluation WHERE context_id=%s AND source_job_id IS NULL",
        (id,),
    ).fetchone()
    return {
        **ctx,
        "members": rows(
            c,
            "SELECT trade_id,trade_version_id,collateral_ccy FROM context_member WHERE context_id=%s ORDER BY trade_id",
            (id,),
        ),
        "submitted_job_id": existing["job_id"] if existing else None,
        "warnings": ["MARKET_STOPPED"] if ctx["stopped_at"] else [],
    }


def resolve_inputs(c, body):
    selected = body.market
    if (selected.mode == "LATEST" and not selected.scope) or (
        selected.mode == "EXPLICIT" and not selected.market_id
    ):
        raise Problem(
            "INVALID_MARKET_SELECTION",
            "マーケットデータの範囲または明示版を指定してください",
        )
    if selected.mode == "EXPLICIT":
        m = c.execute(
            """SELECT * FROM market WHERE market_id=%s AND state='LOCKED'
            AND stopped_at IS NULL AND market_date<=%s""",
            (selected.market_id, body.valuation_date),
        ).fetchone()
    else:
        m = c.execute(
            """SELECT m.* FROM market m JOIN LATERAL (
            SELECT max(q.observed_at) observed FROM market_quote mq JOIN quote_version q USING(quote_version_id)
            WHERE mq.market_id=m.market_id) mo ON true
            WHERE m.state='LOCKED' AND m.stopped_at IS NULL AND m.market_date<=%s AND m.scope=%s
              AND m.locked_at<=%s AND mo.observed<=%s
            ORDER BY m.market_date DESC,mo.observed DESC,m.locked_at DESC,m.market_id DESC LIMIT 1""",
            (
                body.valuation_date,
                selected.scope,
                body.market_cutoff,
                body.market_cutoff,
            ),
        ).fetchone()
    if not m:
        raise Problem(
            "NO_ELIGIBLE_MARKET",
            "条件に合うロック済みマーケットデータがありません",
            field="market",
        )
    ref = c.execute(
        """SELECT * FROM reference_set WHERE state='PUBLISHED' AND (ref_id=%s OR (%s::uuid IS NULL AND set_key='STANDARD')) AND published_at<=%s AND valid_from<=%s
      AND (valid_to IS NULL OR valid_to>%s) ORDER BY published_at DESC,version_no DESC LIMIT 1""",
        (body.ref_id, body.ref_id, body.ref_as_of, body.ref_as_of, body.ref_as_of),
    ).fetchone()
    if not ref or {"scope": m["scope"]} not in ref["rules"]["scopes"]:
        raise Problem(
            "INVALID_REFERENCE",
            "基準時点の公開参照データ版を確認してください",
            field="ref_id",
        )
    pricing = setting(c, body.pricing_setting_id, "PRICING")
    execution = setting(c, body.execution_setting_id, "EXECUTION")
    build_version = setting(c, m["build_setting_id"], "BUILD")
    build = build_version["rules"]
    if body.report_ccy not in (None, "JPY"):
        raise Problem("INVALID_REPORT_CCY", "段階1はJPYに対応します")
    members = []
    for tid in sorted(set(body.trade_ids)):
        t = c.execute(
            "SELECT * FROM trade_terms_at(%s,%s,%s)",
            (body.trade_as_of, body.trade_record_cutoff, tid),
        ).fetchone()
        if not t:
            raise Problem(
                "NO_ELIGIBLE_TRADE",
                "指定時点にコミット済みの取引版がありません",
                field="trade_ids",
            )
        is_irs = t["product"] == "IRS"
        model = "DISCOUNT_BOND_Z"
        if is_irs:
            term = one(
                c,
                "SELECT tenor FROM irs_terms WHERE trade_version_id=%s",
                (t["trade_version_id"],),
            )
            model = "TERM_IRS" if term["tenor"] == "3M" else "OVERNIGHT_IRS"
        if pricing["rules"]["model"] != model:
            raise Problem("INVALID_SETTING", "商品の価格計算設定を指定してください")
        if is_irs and (
            execution["rules"].get("format_version") != 2
            or t["ref_id"] != ref["ref_id"]
            or m["ref_id"] != ref["ref_id"]
            or build_version["ref_id"] != ref["ref_id"]
            or pricing["ref_id"] != ref["ref_id"]
            or execution["ref_id"] != ref["ref_id"]
        ):
            raise Problem(
                "INVALID_SETTING", "IRSの参照版に対応する設定を指定してください"
            )
        dates = {
            r["event_key"]: r["payment_date"]
            for r in rows(
                c,
                "SELECT event_key,max(payment_date) AS payment_date FROM payment WHERE trade_version_id=%s GROUP BY event_key",
                (t["trade_version_id"],),
            )
        }
        if (
            (
                not is_irs
                and (
                    dates["BUY_SETTLE"] > body.valuation_date
                    or t["issuer_key"] != build.get("issuer_key")
                )
            )
            or (t["cf_ccy"], t["collateral_ccy"])
            != (build["cf_ccy"], build["collateral_ccy"])
            or (
                max(dates.values()) > body.valuation_date
                and m["market_date"] != body.valuation_date
            )
        ):
            raise Problem(
                "INCOMPATIBLE_MARKET",
                "受渡日・発行体・担保・カーブ原点を確認してください",
            )
        members.append(t)
    return m, ref, members


def pv_report(c, members, body):
    return req.requirements(
        c,
        req.trade_uses(
            c, [t["trade_version_id"] for t in members], body.valuation_date
        ),
        body.fixing_cutoff,
    )


class PvPreview(BaseModel):
    purpose: Literal["PV"]
    conditions: PvInput


class BuildPreview(BaseModel):
    purpose: Literal["BUILD"]
    market_id: UUID
    fixing_cutoff: AwareDatetime


class ContextPreview(BaseModel):
    purpose: Literal["CONTEXT"]
    context_id: UUID


class ScenarioPreview(BaseModel):
    purpose: Literal["WHAT_IF"]
    source_context_id: UUID
    valuation_date: date


@router.post(
    "/fixing-requirements/preview",
    operation_id="previewFixingRequirements",
    response_model=RequirementReport,
    responses=fixing_error_responses,
    response_model_exclude_unset=True,
)
def preview_requirements(
    body: PvPreview | BuildPreview | ContextPreview | ScenarioPreview,
):
    with session() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        if isinstance(body, PvPreview):
            _, _, members = resolve_inputs(c, body.conditions)
            return pv_report(c, members, body.conditions)
        if isinstance(body, BuildPreview):
            m = one(c, "SELECT * FROM market WHERE market_id=%s", (body.market_id,))
            return build_report(c, m, body.fixing_cutoff)
        scenario = isinstance(body, ScenarioPreview)
        ctx = context_detail(c, body.source_context_id if scenario else body.context_id)
        valuation = body.valuation_date if scenario else ctx["valuation_date"]
        if valuation < ctx["valuation_date"]:
            raise Problem(
                "INVALID_VALUATION_DATE",
                "元の評価日以降を指定してください",
                field="valuation_date",
            )
        before = None
        if valuation > ctx["valuation_date"]:
            before = datetime.combine(
                valuation + timedelta(days=1), time.min, ZoneInfo("Asia/Tokyo")
            )
        return req.requirements(
            c,
            req.trade_uses(
                c, [t["trade_version_id"] for t in ctx["members"]], valuation
            ),
            ctx["fixing_cutoff"],
            req.snapshot(c, ctx["fixing_set_id"]),
            False,
            before=before,
        )


@router.post(
    "/contexts/pv",
    operation_id="confirmPv",
    response_model=ContextDetail,
    responses=fixing_error_responses,
)
def confirm(request: Request, body: PvInput):
    def resolve(c):
        c.execute(
            "LOCK TABLE trade_version,market,worker_runtime,setting,reference_set,fixing_version IN SHARE MODE"
        )
        m, ref, members = resolve_inputs(c, body)
        report = pv_report(c, members, body)
        req.require_complete(report)
        available = artifacts(c, m["market_id"])
        for r in report["items"]:
            key = (r["index_id"], r["tenor"])
            if r["status"] == "FORECAST" and FORECAST_KEYS.get(key) not in available:
                raise Problem(
                    "MISSING_CURVE",
                    f"{key[0]}/{key[1]} の予測曲線が不足しています",
                    issue_details={"index_id": key[0], "tenor": key[1]},
                )
        logic = unique_logic(c, "EVAL")
        fixing_id = req.freeze(c, report)
        id = one(
            c,
            """INSERT INTO context(market_id,fixing_set_id,ref_id,pricing_setting_id,execution_setting_id,eval_logic_id,
            valuation_date,trade_as_of,trade_record_cutoff,market_cutoff,fixing_cutoff,ref_as_of,report_ccy,requested,resolved_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING context_id""",
            (
                m["market_id"],
                fixing_id,
                ref["ref_id"],
                body.pricing_setting_id,
                body.execution_setting_id,
                logic,
                body.valuation_date,
                body.trade_as_of,
                body.trade_record_cutoff,
                body.market_cutoff,
                body.fixing_cutoff,
                body.ref_as_of,
                body.report_ccy,
                js(body),
                now(),
            ),
        )["context_id"]
        for t in members:
            c.execute(
                "INSERT INTO context_member VALUES (%s,%s,%s,%s)",
                (id, t["trade_id"], t["trade_version_id"], t["collateral_ccy"]),
            )
        return context_detail(c, id)

    return write(request, body, 200, resolve)


@router.get(
    "/contexts/{context_id}", operation_id="getContext", response_model=ContextDetail
)
def get_context(context_id: UUID):
    with session() as c:
        return context_detail(c, context_id)


def receipt(c, id, code):
    r = one(
        c,
        "SELECT e.job_id,e.context_id,e.source_job_id,r.status,r.reason FROM evaluation e JOIN run r ON r.run_id=e.job_id WHERE e.job_id=%s",
        (id,),
    )
    if r["status"] == "REJECTED":
        message = "稼働中の評価ロジック版が確認済みの版と一致しません"
        if r["reason"] == "MARKET_STOPPED":
            stopped = one(
                c,
                "SELECT stop_reason FROM context JOIN market USING(market_id) WHERE context_id=%s",
                (r["context_id"],),
            )
            message = "マーケットデータの利用停止: " + stopped["stop_reason"]
        exc = Problem(r["reason"], message, 409, job_id=str(id))
        exc.body["status"] = "REJECTED"
        return JSONResponse(exc.body, 409)
    r.pop("reason")
    return JSONResponse(encoded(r), code)


def submit(key, target, replay):
    op = "REPLAY" if replay else "PV"
    with session() as c:
        c.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (op + str(key),)
        )
        prior = c.execute(
            "SELECT * FROM evaluation WHERE operation=%s AND request_key=%s", (op, key)
        ).fetchone()
        if prior:
            if prior["source_job_id" if replay else "context_id"] != target:
                raise Problem(
                    "IDEMPOTENCY_CONFLICT", "同じキーに異なる依頼が指定されました", 409
                )
            return receipt(c, prior["job_id"], 200)
        cid = target
        if replay:
            src = one(
                c,
                "SELECT e.context_id,r.status FROM evaluation e JOIN run r ON r.run_id=e.job_id WHERE job_id=%s FOR UPDATE OF r",
                (target,),
            )
            if src["status"] not in REPLAYABLE:
                raise Problem(
                    "SOURCE_JOB_NOT_REPLAYABLE", "この元ジョブは再実行対象外です", 409
                )
            cid = src["context_id"]
        ctx = one(
            c,
            "SELECT c.*,m.stopped_at,m.stop_reason FROM context c JOIN market m USING(market_id) WHERE context_id=%s FOR UPDATE OF c,m",
            (cid,),
        )
        if (
            not replay
            and c.execute(
                "SELECT 1 FROM evaluation WHERE context_id=%s AND source_job_id IS NULL",
                (cid,),
            ).fetchone()
        ):
            raise Problem("CONTEXT_CONSUMED", "確認済み条件は使用済みです", 409)
        c.execute("LOCK TABLE worker_runtime IN SHARE MODE")
        versions = live_versions(c, "EVAL")
        why = None
        if not replay and ctx["stopped_at"]:
            why = "MARKET_STOPPED"
        elif ctx["eval_logic_id"] not in versions or (
            not replay and len(versions) != 1
        ):
            why = "EVAL_LOGIC_UNAVAILABLE"
        count = one(
            c, "SELECT count(*) n FROM context_member WHERE context_id=%s", (cid,)
        )["n"]
        state = "REJECTED" if why else "QUEUED"
        id = one(
            c,
            """INSERT INTO run(kind,status,logic_id,requested_at,ended_at,target_count,reason)
         VALUES ('EVALUATION',%s,%s,%s,%s,%s,%s) RETURNING run_id""",
            (state, ctx["eval_logic_id"], now(), now() if why else None, count, why),
        )["run_id"]
        c.execute(
            "INSERT INTO evaluation VALUES (%s,%s,%s,%s,%s)",
            (id, cid, target if replay else None, op, key),
        )
        for status in ("RECEIVED", "VALIDATING", state):
            audit(c, id, status, why or "")
        return receipt(c, id, 202)


@router.post(
    "/jobs/pv",
    operation_id="startPv",
    status_code=202,
    response_model=JobReceipt,
    responses=submission_responses,
)
def start_pv(body: Submit, idempotency_key: Key):
    return submit(idempotency_key, body.context_id, False)


@router.post(
    "/jobs/{source_job_id}/replays",
    operation_id="replayJob",
    status_code=202,
    response_model=JobReceipt,
    responses=submission_responses,
)
def replay(source_job_id: UUID, idempotency_key: Key):
    return submit(idempotency_key, source_job_id, True)


def job_detail(c, id):
    r = one(
        c,
        """SELECT r.*,e.*,ctx.market_id,m.stop_reason FROM run r JOIN evaluation e ON e.job_id=r.run_id JOIN context ctx USING(context_id) JOIN market m USING(market_id) WHERE job_id=%s""",
        (id,),
    )
    done = r["success_count"] + r["failed_count"]
    if r["current_attempt_id"]:
        done = one(
            c,
            "SELECT count(*) AS n FROM unit_result WHERE job_id=%s AND attempt_id=%s",
            (id, r["current_attempt_id"]),
        )["n"]
    eligible = r["status"] in REPLAYABLE
    available = r["logic_id"] in live_versions(c, "EVAL")
    return {
        **r,
        "coverage": {
            "success": r["success_count"],
            "target": r["target_count"],
            "failed": r["failed_count"],
            "unit": "TRADE",
        },
        "progress": {
            "completed": done,
            "target": r["target_count"],
        },
        "attempts": rows(
            c, "SELECT * FROM attempt WHERE run_id=%s ORDER BY attempt_no", (id,)
        ),
        "history": history(c, id),
        "actions": [
            action(
                "replay",
                eligible and available,
                "EVAL_LOGIC_UNAVAILABLE" if eligible else "SOURCE_JOB_NOT_REPLAYABLE",
            ),
            action("cancel", r["status"] in ("QUEUED", "RUNNING")),
        ],
    }


@router.get("/jobs/{job_id}", operation_id="getJob", response_model=JobDetail)
def get_job(job_id: UUID):
    with session() as c:
        return job_detail(c, job_id)


@router.post(
    "/jobs/{job_id}/cancel", operation_id="cancelJob", response_model=JobDetail
)
def cancel(request: Request, job_id: UUID, body: Cancel):
    def save(c):
        why = require_reason(body.reason)
        r = one(
            c,
            "SELECT r.status FROM run r JOIN evaluation e ON r.run_id=e.job_id WHERE job_id=%s FOR UPDATE OF r",
            (job_id,),
        )
        if r["status"] in ("QUEUED", "RUNNING"):
            audit(c, job_id, "CANCEL_REQUESTED", why)
            state = "CANCELLED" if r["status"] == "QUEUED" else "CANCEL_REQUESTED"
            c.execute(
                "UPDATE run SET status=%s,reason=%s,ended_at=%s WHERE run_id=%s",
                (state, why, now() if state == "CANCELLED" else None, job_id),
            )
            if state == "CANCELLED":
                audit(c, job_id, state, why)
        return job_detail(c, job_id)

    response = write(request, body, 200, save)
    import json

    if json.loads(response.body)["status"] == "CANCEL_REQUESTED":
        response.status_code = 202
    return response


@router.get("/jobs/{job_id}/pv", operation_id="getPvResults", response_model=PvResults)
def results(job_id: UUID):
    with session() as c:
        job = job_detail(c, job_id)
        if job["status"] not in FINAL:
            raise Problem("RESULT_PENDING", "評価が進行中です", 409)
        attempt = job["published_attempt_id"]
        kind = "OFFICIAL" if attempt else "NO_RESULT"
        if job["status"] == "FAILED" and job["reason"] == "ALL_UNITS_FAILED":
            attempt = job["attempts"][-1]["attempt_id"]
            kind = "UNIT_ERRORS"
        items = rows(
            c,
            """SELECT u.*,tv.product,i.tenor FROM unit_result u JOIN trade_version tv USING(trade_version_id,trade_id)
            LEFT JOIN irs_terms i USING(trade_version_id) WHERE job_id=%s AND attempt_id=%s ORDER BY trade_id""",
            (job_id, attempt),
        )
        for r in items:
            r["cashflows"] = rows(
                c,
                """SELECT cf.*,result_ccy AS ccy,p.leg,p.period_no,p.period_no AS period FROM pv_cf cf JOIN payment p USING(trade_version_id,event_key,payment_no)
                WHERE job_id=%s AND attempt_id=%s AND trade_id=%s AND result_ccy=%s ORDER BY cf.payment_date,event_key,payment_no""",
                (job_id, attempt, r["trade_id"], r["result_ccy"]),
            )
            for cf in r["cashflows"]:
                if cf["leg"] == "FLOAT":
                    cf["observations"] = rows(
                        c,
                        """SELECT o.index_id,o.tenor,o.index_value_date,o.index_maturity_date,o.observation_date,o.next_business_date,o.due_at,
                       o.applied_from AS from_date,o.applied_to AS to_date,o.applied_to-o.applied_from AS days,
                       CASE WHEN p.forecast_artifact_id IS NOT NULL THEN coalesce(o.index_value_date,o.observation_date) END AS forecast_from_date,
                       CASE WHEN p.forecast_artifact_id IS NOT NULL THEN coalesce(o.index_maturity_date,o.next_business_date) END AS forecast_to_date,
                       p.rate,p.fixing_version_id,p.forecast_artifact_id,a.build_attempt_id,
                       CASE WHEN p.fixing_version_id IS NULL THEN 'FORECAST' ELSE 'ACTUAL' END AS status
                       FROM pv_observation p JOIN irs_observation o USING(trade_version_id,period_no,observation_no)
                       LEFT JOIN artifact a ON a.artifact_id=p.forecast_artifact_id
                       WHERE job_id=%s AND attempt_id=%s AND trade_id=%s AND result_ccy=%s AND event_key=%s AND payment_no=%s
                       ORDER BY observation_no""",
                        (
                            job_id,
                            attempt,
                            r["trade_id"],
                            r["result_ccy"],
                            cf["event_key"],
                            cf["payment_no"],
                        ),
                    )
            r["bond_price"] = (
                {k: r[k] for k in ("settlement_date", "clean", "dirty", "accrued")}
                | {"unit": "PER_100"}
                if r["pv"] is not None and r["product"] == "DISCOUNT_BOND"
                else None
            )
            r["status"] = "SUCCESS" if r["pv"] is not None else "FAILED"
            tenor = r.pop("tenor")
            r["model"] = (
                "TERM_IRS"
                if tenor == "3M"
                else "OVERNIGHT_IRS"
                if tenor == "ON"
                else "DISCOUNT_BOND_Z"
            )
            r["collateral_ccy"] = one(
                c,
                "SELECT collateral_ccy FROM context_member WHERE context_id=%s AND trade_id=%s",
                (job["context_id"], r["trade_id"]),
            )["collateral_ccy"]
        report_ccy = one(
            c,
            "SELECT report_ccy FROM context WHERE context_id=%s",
            (job["context_id"],),
        )["report_ccy"]
        amounts = {}
        for unit in items:
            if unit["pv"] is not None:
                amounts.setdefault(unit["result_ccy"], []).append(unit["pv"])
        totals = {ccy: fsum(values) for ccy, values in amounts.items()}
        return encoded(
            {
                "kind": kind,
                "job_id": job_id,
                "context_id": job["context_id"],
                "coverage": job["coverage"],
                "reason": job["reason"],
                "report_ccy": report_ccy,
                "totals_by_ccy": totals,
                "report_total": totals.get(report_ccy),
                "items": items,
            }
        )


@router.get(
    "/jobs/{job_id}/attempts/{attempt_id}/diagnostics",
    operation_id="getAttemptDiagnostics",
)
def diagnostics(job_id: UUID, attempt_id: UUID):
    with session() as c:
        a = one(
            c,
            "SELECT * FROM attempt WHERE run_id=%s AND attempt_id=%s",
            (job_id, attempt_id),
        )
        return {
            **a,
            "official": False,
            "cashflows": rows(
                c,
                "SELECT * FROM pv_cf WHERE job_id=%s AND attempt_id=%s ORDER BY trade_id,payment_date",
                (job_id, attempt_id),
            ),
            "items": rows(
                c,
                "SELECT * FROM unit_result WHERE job_id=%s AND attempt_id=%s",
                (job_id, attempt_id),
            ),
        }


DISPLAY = {
    "RECEIVED": "WAITING",
    "VALIDATING": "WAITING",
    "QUEUED": "WAITING",
    "RUNNING": "IN_PROGRESS",
    "CANCEL_REQUESTED": "CANCELLING",
    "REJECTED": "REJECTED",
    "CANCELLED": "CANCELLED",
    "COMPLETED": "DONE",
    "SUCCEEDED": "DONE",
    "PARTIAL": "PARTIAL",
    "COMPLETED_WITH_ERRORS": "PARTIAL",
    "FAILED": "FAILED",
}


@router.get("/runs", operation_id="listRuns")
def runs(
    kind: str | None = None,
    display_state: str | None = None,
    market_id: UUID | None = None,
    trade_id: UUID | None = None,
    book_key: str | None = None,
    valuation_date: date | None = None,
    requested_date: date | None = None,
    has_issues: bool | None = None,
    page_number: int = 1,
    page_size: int = 50,
):
    with session() as c:
        data = rows(
            c,
            """SELECT r.*,r.status native_status,coalesce(ctx.market_id,b.market_id) market_id,ctx.valuation_date
         FROM run r LEFT JOIN build b ON b.build_attempt_id=r.run_id LEFT JOIN evaluation e ON e.job_id=r.run_id LEFT JOIN context ctx USING(context_id)
         WHERE kind=coalesce(%s,kind) AND (%s::uuid IS NULL OR coalesce(ctx.market_id,b.market_id)=%s)
         AND (%s::date IS NULL OR ctx.valuation_date=%s) AND (%s::date IS NULL OR (r.requested_at AT TIME ZONE 'Asia/Tokyo')::date=%s)
         AND ((%s::uuid IS NULL AND %s::text IS NULL) OR EXISTS (SELECT 1 FROM context_member cm JOIN trade_version tv USING(trade_version_id)
              WHERE cm.context_id=e.context_id AND cm.trade_id=coalesce(%s,cm.trade_id) AND tv.book_key=coalesce(%s,tv.book_key)))
         ORDER BY r.requested_at DESC,r.run_id DESC""",
            (
                kind,
                market_id,
                market_id,
                valuation_date,
                valuation_date,
                requested_date,
                requested_date,
                trade_id,
                book_key,
                trade_id,
                book_key,
            ),
        )
        matched = []
        for r in data:
            r["display_state"] = DISPLAY[r["status"]]
            r["count_unit"] = {
                "EVALUATION": "TRADE",
                "IMPORT": "ROW",
                "FIXING_IMPORT": "ROW",
                "BUILD": "COMPONENT",
            }[r["kind"]]
            r["counts"] = {
                "success": r["success_count"],
                "failed": r["failed_count"],
                "target": r["target_count"],
            }
            if display_state and r["display_state"] != display_state:
                continue
            if (
                has_issues is not None
                and (r["display_state"] in ("PARTIAL", "REJECTED", "FAILED"))
                != has_issues
            ):
                continue
            matched.append(r)
        return page(matched, page_number, page_size)
