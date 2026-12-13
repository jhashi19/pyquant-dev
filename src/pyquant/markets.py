from datetime import date
from math import log
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from psycopg import sql
from pydantic import AwareDatetime, BaseModel, Field

from . import requirements as req
from .contracts import MarketDetail, RequiredReason, fixing_error_responses
from .db import (
    Problem,
    action,
    audit,
    encoded,
    history,
    now,
    one,
    query_page,
    require_reason,
    rows,
    session,
    write,
)
from .irs_curves import reprice
from .reference import get_ref, setting
from .valuation import adjust, day, discount
from .version import unique_logic

router = APIRouter()
BASE = "JPY_DISCOUNT"
CREDIT = "ISSUER_Z"
COMPONENTS = {BASE: "JPY-OIS-SYN", CREDIT: "ISSUER-Z-SYN"}
PATH = "/markets/{market_id}"


class NewMarket(BaseModel):
    market_date: date
    scope: str
    observation_cutoff: AwareDatetime
    fixing_cutoff: AwareDatetime
    build_setting_id: UUID
    ref_id: UUID
    decision_ids: list[UUID]
    reason: str = Field(default_factory=str)


class Revision(BaseModel):
    expected_revision: int


class Change(Revision):
    reason: RequiredReason


class Replacement(Change):
    replace_decision_ids: list[UUID]
    remove_quote_keys: list[str] = []


class BuildInput(Revision):
    component_keys: list[
        Literal["JPY_DISCOUNT", "ISSUER_Z", "SYN_ON_FORECAST", "SYN_TERM_3M_FORECAST"]
    ] = Field(min_length=1)


class Lock(Revision):
    qa_id: UUID
    reason: str = Field(default_factory=str)


class Stop(Change):
    successor_market_id: UUID | None = None


class Ack(Change):
    check_no: int


def guard(c, id, revision, states):
    m = one(c, "SELECT * FROM market WHERE market_id=%s FOR UPDATE", (id,))
    if m["revision"] != revision or m["state"] not in states:
        raise Problem(
            "MARKET_CONFLICT",
            "マーケットデータの状態または改訂番号が変わりました",
            409,
            conflict={"current_state": m["state"], "current_revision": m["revision"]},
        )
    return m


def picks(c, id):
    return rows(
        c,
        """SELECT q.*,mq.decision_id,r.raw_line FROM market_quote mq JOIN normalized_quote q USING(quote_version_id,quote_key)
     JOIN import_row r USING(import_id,row_no) WHERE mq.market_id=%s ORDER BY quote_key""",
        (id,),
    )


def artifacts(c, id):
    return {
        r["component_key"]: r
        for r in rows(
            c,
            """SELECT a.* FROM market_component mc JOIN artifact a USING(artifact_id,component_key)
        WHERE mc.market_id=%s""",
            (id,),
        )
    }


def qa_check_accepted(check):
    return check["passed"] or (
        check["severity"] == "WARNING" and bool((check["ack_reason"] or "").strip())
    )


def build_report(c, m, cutoff, *, frozen=False, selected=None, hints=True):
    rules = setting(c, m["build_setting_id"])["rules"]
    ref = get_ref(c, m["ref_id"])
    quotes = {q["quote_key"]: q for q in picks(c, m["market_id"])}
    return req.requirements(
        c,
        req.build_uses(rules, ref, quotes, selected),
        cutoff,
        req.snapshot(c, m["fixing_set_id"]) if frozen else None,
        hints,
    )


def required_by_component(report):
    result = {}
    for r in report["items"]:
        if r["status"] != "FORECAST":
            for u in r["uses"]:
                result.setdefault(u["component_key"], set()).add(
                    (
                        r["index_id"],
                        r["tenor"],
                        r["observation_date"],
                        r["fixing_version_id"],
                    )
                )
    return result


def detail(c, id):
    m = one(c, "SELECT * FROM market WHERE market_id=%s", (id,))
    quotes = picks(c, id)
    built = artifacts(c, id)
    components = []
    rules = setting(c, m["build_setting_id"])["rules"]
    for key in rules.get("components", COMPONENTS):
        a = built.get(key)
        if not a:
            components.append(
                {"component_key": key, "state": "MISSING", "artifact_id": None}
            )
            continue
        lineage = one(
            c,
            """SELECT r.logic_id AS build_logic_id,b.fixing_set_id,
                (SELECT count(*) FROM fixing_member f WHERE f.fixing_set_id=b.fixing_set_id) AS fixing_count
            FROM build b JOIN run r ON r.run_id=b.build_attempt_id WHERE build_attempt_id=%s""",
            (a["build_attempt_id"],),
        )
        parent = a["parent_artifact_id"]
        if parent:
            base = built[BASE]
            end_df = discount(
                a["origin"],
                a["end_date"],
                base["terminal_df"],
                a["annual_spread"],
                a["end_date"],
            )
            nodes = [{"node_date": a["end_date"], "adjusted_df": end_df}]
        else:
            nodes = [{"node_date": a["end_date"], "df": a["terminal_df"]}]
        components.append(
            {
                **a,
                **lineage,
                "state": "BUILT",
                "day_count": "ACT/360" if key == "SYN_TERM_3M_FORECAST" else "ACT/365F",
                "interpolation": "LOG_LINEAR_DF" if not parent else "CONSTANT_Z",
                "start_date": a["origin"],
                "nodes": nodes,
                "dependencies": [{"role": "BASE", "parent_artifact_id": parent}]
                if parent
                else [],
                "inputs": [
                    q for q in quotes if q["quote_version_id"] == a["quote_version_id"]
                ],
            }
        )
    qa = rows(
        c, "SELECT * FROM qa_run WHERE market_id=%s ORDER BY revision,qa_id", (id,)
    )
    for q in qa:
        q["checks"] = rows(
            c, "SELECT * FROM qa_check WHERE qa_id=%s ORDER BY check_no", (q["qa_id"],)
        )
    permissions = {
        "replaceMarketQuotes": m["state"] == "DRAFT",
        "startBuild": m["state"] == "DRAFT",
        "runMarketQa": m["state"] == "QA_PENDING",
        "lockMarket": m["state"] == "QA_PENDING"
        and any(
            q["qa_id"] == m["qa_id"]
            and q["checks"]
            and all(map(qa_check_accepted, q["checks"]))
            for q in qa
        ),
        "cloneMarket": m["state"] == "LOCKED",
        "stopMarket": m["state"] == "LOCKED" and not m["stopped_at"],
        "returnMarketDraft": m["state"] in ("QA_PENDING", "BUILD_FAILED", "QA_FAILED"),
        "discardMarket": m["state"]
        in ("DRAFT", "QA_PENDING", "BUILD_FAILED", "QA_FAILED"),
    }
    held = build_report(
        c, m, m["fixing_cutoff"], frozen=True, hints=m["state"] == "DRAFT"
    )
    return encoded(
        {
            **m,
            "fixing_counts": {
                key: held[key]
                for key in (
                    "required_keys",
                    "actual_keys",
                    "forecast_keys",
                    "missing_keys",
                )
            },
            "missing_fixings": [r for r in held["items"] if r["status"] == "MISSING"],
            "fixing_revisions": rows(
                c,
                """SELECT r.*,o.cutoff old_cutoff,n.cutoff new_cutoff FROM market_fixing_revision r
                     JOIN fixing_set o ON o.fixing_set_id=old_set_id JOIN fixing_set n ON n.fixing_set_id=new_set_id
                     WHERE market_id=%s ORDER BY revision""",
                (id,),
            ),
            "components": components,
            "quotes": quotes,
            "qa_runs": qa,
            "history": history(c, id),
            "job_ids": [
                r["job_id"]
                for r in rows(
                    c,
                    "SELECT job_id FROM evaluation JOIN context USING(context_id) WHERE market_id=%s",
                    (id,),
                )
            ],
            "stop": {
                "stopped_at": m["stopped_at"],
                "reason": m["stop_reason"],
                "successor_market_id": m["successor_market_id"],
            }
            if m["stopped_at"]
            else None,
            "build_attempts": rows(
                c,
                "SELECT b.*,r.status,r.reason FROM build b JOIN run r ON r.run_id=b.build_attempt_id WHERE market_id=%s ORDER BY r.requested_at",
                (id,),
            ),
            "actions": [action(k, v) for k, v in permissions.items()],
        }
    )


def choose(c, m, ids):
    chosen = {}
    for id in sorted(ids):
        q = one(
            c,
            """SELECT q.*,d.decision,d.decision_id,b.market_date FROM quote_decision d JOIN quote_version q USING(quote_version_id)
          JOIN import_batch b USING(import_id) WHERE d.decision_id=%s FOR UPDATE OF q""",
            (id,),
        )
        latest = one(
            c,
            "SELECT decision_id FROM quote_decision WHERE quote_version_id=%s ORDER BY seq DESC LIMIT 1",
            (q["quote_version_id"],),
        )
        rules = setting(c, m["build_setting_id"], "BUILD")["rules"]
        if (
            latest["decision_id"] != id
            or q["decision"] != "ADOPT"
            or q["market_date"] != m["market_date"]
            or q["observed_at"] > m["observation_cutoff"]
            or rules["units"].get(q["quote_key"]) != q["raw_unit"]
            or q["quote_key"] in chosen
        ):
            raise Problem(
                "INELIGIBLE_QUOTE",
                "採用判断・データ基準日・締切・キー重複を確認してください",
            )
        chosen[q["quote_key"]] = q
    return chosen


def put_quotes(c, id, chosen):
    for key, q in chosen.items():
        c.execute(
            """INSERT INTO market_quote VALUES (%s,%s,%s,%s) ON CONFLICT(market_id,quote_key)
          DO UPDATE SET decision_id=excluded.decision_id,quote_version_id=excluded.quote_version_id""",
            (id, key, q["quote_version_id"], q["decision_id"]),
        )


@router.post(
    "/markets",
    operation_id="createMarket",
    response_model=MarketDetail,
    status_code=201,
)
def create_market(request: Request, body: NewMarket):
    def create(c):
        ref = get_ref(c, body.ref_id)
        b = setting(c, body.build_setting_id, "BUILD")
        if (
            ref["state"] != "PUBLISHED"
            or {"scope": body.scope} not in ref["scopes"]
            or ("scope" in b["rules"] and b["rules"]["scope"] != body.scope)
            or b["ref_id"] != body.ref_id
        ):
            raise Problem(
                "INVALID_SCOPE",
                "参照データ版・構築設定・マーケットデータの対象範囲を確認してください",
            )
        logic = unique_logic(c, "BUILD")
        c.execute("LOCK TABLE fixing_version IN SHARE MODE")
        chosen = choose(c, body.model_dump(), body.decision_ids)
        report = req.requirements(
            c, req.build_uses(b["rules"], ref, chosen), body.fixing_cutoff
        )
        fixing_id = req.freeze(c, report)
        m = one(
            c,
            """INSERT INTO market(scope,market_date,ref_id,build_setting_id,build_logic_id,fixing_set_id,observation_cutoff,fixing_cutoff,state)
          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'DRAFT') RETURNING *""",
            (
                body.scope,
                body.market_date,
                body.ref_id,
                body.build_setting_id,
                logic,
                fixing_id,
                body.observation_cutoff,
                body.fixing_cutoff,
            ),
        )
        put_quotes(c, m["market_id"], chosen)
        audit(c, m["market_id"], "DRAFT", body.reason.strip())
        return detail(c, m["market_id"])

    return write(request, body, 201, create)


@router.get("/markets", operation_id="listMarkets")
def list_markets(
    market_id: UUID | None = None,
    market_date: date | None = None,
    state: str | None = None,
    usable: bool | None = None,
    sort: str = "-locked_at",
    page_number: int = 1,
    page_size: int = 50,
):
    field = sort.removeprefix("-")
    if field not in ("market_id", "market_date", "locked_at", "scope", "state"):
        raise Problem("INVALID_SORT", "マーケットデータの並び順が不正です")
    order = sql.SQL("{} {} NULLS LAST,market_id").format(
        sql.Identifier(field), sql.SQL("DESC" if sort.startswith("-") else "ASC")
    )
    with session() as c:
        return query_page(
            c,
            sql.SQL("""SELECT * FROM market WHERE market_id=coalesce(%s,market_id) AND market_date=coalesce(%s,market_date)
          AND state=coalesce(%s,state) AND (%s::boolean IS NULL OR (state='LOCKED' AND stopped_at IS NULL)=%s) ORDER BY """)
            + order,
            (market_id, market_date, state, usable, usable),
            page_number,
            page_size,
        )


@router.get(PATH, operation_id="getMarket", response_model=MarketDetail)
def get_market(market_id: UUID):
    with session() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return detail(c, market_id)


@router.patch(
    PATH + "/quotes", operation_id="replaceMarketQuotes", response_model=MarketDetail
)
def replace(request: Request, market_id: UUID, body: Replacement):
    def save(c):
        why = require_reason(body.reason)
        m = guard(c, market_id, body.expected_revision, ["DRAFT"])
        chosen = choose(c, m, body.replace_decision_ids)
        if set(body.remove_quote_keys) & chosen.keys():
            raise Problem("DUPLICATE_KEY", "同じキーの追加・削除があります")
        c.execute("LOCK TABLE fixing_version IN SHARE MODE")
        old_requirements = required_by_component(build_report(c, m, m["fixing_cutoff"]))
        before = {q["quote_key"]: q["quote_version_id"] for q in picks(c, market_id)}
        c.execute(
            "DELETE FROM market_quote WHERE market_id=%s AND quote_key=ANY(%s)",
            (market_id, body.remove_quote_keys),
        )
        put_quotes(c, market_id, chosen)
        changed = set(body.remove_quote_keys) | {
            k for k, q in chosen.items() if before.get(k) != q["quote_version_id"]
        }
        rules = setting(c, m["build_setting_id"])["rules"]
        specs = rules.get("components")
        invalid = (
            [k for k, spec in specs.items() if changed & spec["quotes"].keys()]
            if specs
            else [
                k
                for k, q in COMPONENTS.items()
                if q in changed or COMPONENTS[BASE] in changed
            ]
        )
        after = required_by_component(build_report(c, m, m["fixing_cutoff"]))
        dirty = set(m["refresh_required_components"]) | {
            k for k in invalid if old_requirements.get(k) != after.get(k)
        }
        c.execute(
            "DELETE FROM market_component WHERE market_id=%s AND component_key=ANY(%s)",
            (market_id, invalid),
        )
        c.execute(
            "UPDATE market SET revision=revision+1,qa_id=NULL,refresh_required_components=%s WHERE market_id=%s",
            (sorted(dirty), market_id),
        )
        audit(c, market_id, "QUOTES_REPLACED", why)
        return detail(c, market_id)

    return write(request, body, 200, save)


class FixingRevision(Revision):
    fixing_cutoff: AwareDatetime
    reason: str = ""


@router.post(
    PATH + "/fixing-set",
    operation_id="resolveBuildFixings",
    responses=fixing_error_responses,
    response_model=MarketDetail,
)
def resolve_fixings(request: Request, market_id: UUID, body: FixingRevision):
    def save(c):
        m = guard(c, market_id, body.expected_revision, ["DRAFT"])
        c.execute("LOCK TABLE fixing_version IN SHARE MODE")
        old = req.snapshot(c, m["fixing_set_id"])
        report = build_report(c, m, body.fixing_cutoff)
        req.require_complete(report)
        new_versions = {
            r["fixing_version_id"] for r in report["items"] if r["status"] == "ACTUAL"
        }
        old_versions = {r["fixing_version_id"] for r in old.values()}
        why = body.reason.strip()
        if old_versions - new_versions or (
            body.fixing_cutoff != m["fixing_cutoff"] and old_versions == new_versions
        ):
            why = require_reason(why)
        before = required_by_component(
            build_report(c, m, m["fixing_cutoff"], frozen=True, hints=False)
        )
        after = required_by_component(report)
        invalid = set(m["refresh_required_components"]) | {
            k for k in before.keys() | after.keys() if before.get(k) != after.get(k)
        }
        new_id = req.freeze(c, report)
        c.execute(
            "DELETE FROM market_component WHERE market_id=%s AND component_key=ANY(%s)",
            (market_id, list(invalid)),
        )
        c.execute(
            """UPDATE market SET fixing_set_id=%s,fixing_cutoff=%s,revision=revision+1,qa_id=NULL,
            refresh_required_components='{}' WHERE market_id=%s""",
            (new_id, body.fixing_cutoff, market_id),
        )
        c.execute(
            "INSERT INTO market_fixing_revision VALUES (%s,%s,%s,%s,%s,%s)",
            (market_id, m["revision"] + 1, m["fixing_set_id"], new_id, why, now()),
        )
        audit(c, market_id, "FIXING_SET_RESOLVED", why)
        return detail(c, market_id)

    return write(request, body, 200, save)


@router.post(
    PATH + "/builds",
    operation_id="startBuild",
    status_code=202,
    responses=fixing_error_responses,
)
def build(request: Request, market_id: UUID, body: BuildInput):
    def start(c):
        m = guard(c, market_id, body.expected_revision, ["DRAFT"])
        if m["build_logic_id"] != unique_logic(c, "BUILD"):
            raise Problem(
                "BUILD_LOGIC_UNAVAILABLE", "構築ワーカーの版が一致しません", 409
            )
        keys = list(dict.fromkeys(body.component_keys))
        allowed = setting(c, m["build_setting_id"])["rules"].get(
            "components", COMPONENTS
        )
        if set(keys) - allowed.keys():
            raise Problem("INVALID_COMPONENT", "構築設定にある構成を指定してください")
        req.require_complete(
            build_report(c, m, m["fixing_cutoff"], frozen=True, selected=keys)
        )
        if set(keys) & set(m["refresh_required_components"]):
            raise Problem(
                "FIXING_SET_REFRESH_REQUIRED",
                "構築用の確定レート集合を更新してください",
            )
        id = one(
            c,
            """INSERT INTO run(kind,status,logic_id,requested_at,target_count,lease_until)
         VALUES ('BUILD','QUEUED',%s,%s,%s,clock_timestamp()+interval '60 seconds') RETURNING run_id""",
            (m["build_logic_id"], now(), len(keys)),
        )["run_id"]
        c.execute(
            "INSERT INTO build VALUES (%s,%s,%s,%s)",
            (id, market_id, m["revision"], keys),
        )
        c.execute(
            """INSERT INTO build_input SELECT %s,quote_key,quote_version_id,decision_id
          FROM market_quote WHERE market_id=%s""",
            (id, market_id),
        )
        c.execute(
            "UPDATE market SET state='BUILDING',current_build_id=%s,qa_id=NULL WHERE market_id=%s",
            (id, market_id),
        )
        audit(c, market_id, "BUILDING")
        return {"build_attempt_id": id, "market_id": market_id, "state": "BUILDING"}

    return write(request, body, 202, start)


@router.get("/builds/{build_attempt_id}", operation_id="getBuild")
def get_build(build_attempt_id: UUID):
    with session() as c:
        b = one(
            c,
            """SELECT b.*,r.status,r.reason,r.logic_id AS build_logic_id,m.ref_id,m.build_setting_id
          FROM build b JOIN run r ON r.run_id=b.build_attempt_id JOIN market m USING(market_id) WHERE build_attempt_id=%s""",
            (build_attempt_id,),
        )
        b["fixing_count"] = one(
            c,
            "SELECT count(*) n FROM fixing_member WHERE fixing_set_id=%s",
            (b["fixing_set_id"],),
        )["n"]
        b["inputs"] = rows(
            c,
            """SELECT i.*,q.import_id,q.row_no,q.raw_value,q.raw_unit,r.raw_line FROM build_input i
            JOIN quote_version q USING(quote_version_id,quote_key) JOIN import_row r USING(import_id,row_no)
            WHERE i.build_attempt_id=%s ORDER BY quote_key""",
            (build_attempt_id,),
        )
        b["artifacts"] = rows(
            c,
            "SELECT * FROM artifact WHERE build_attempt_id=%s ORDER BY component_key",
            (build_attempt_id,),
        )
        b["attempts"] = rows(
            c,
            "SELECT * FROM attempt WHERE run_id=%s ORDER BY attempt_no",
            (build_attempt_id,),
        )
        return b


def qa_values(c, m, built):
    rules = setting(c, m["build_setting_id"])["rules"]
    calendar = get_ref(c, m["ref_id"])["calendar"]
    if "components" in rules:
        quotes = {q["quote_key"]: q for q in picks(c, m["market_id"])}
        ref = get_ref(c, m["ref_id"])
        snapshot = req.snapshot(c, m["fixing_set_id"])
        for i, (key, spec) in enumerate(sorted(rules["components"].items()), 1):
            q, model = reprice(
                spec, quotes, ref, m["fixing_cutoff"], snapshot, built[key]
            )
            input_bp = float(q["normalized_value"]) * 10000
            model_bp = model * 10000
            residual = model_bp - input_bp
            tol = rules["qa_tolerance_bp"]
            yield (
                i,
                built[key]["artifact_id"],
                input_bp,
                model_bp,
                residual,
                tol,
                abs(residual) <= tol,
            )
        return
    base = built[BASE]
    t, end, df = m["market_date"], base["end_date"], base["terminal_df"]
    start = adjust(day(rules["start"]), calendar)
    rate = (discount(t, end, df, 0, start) / df - 1) * 365 / (end - start).days
    credit = built[CREDIT]
    adj = discount(t, end, df, credit["annual_spread"], end)
    spread = -log(adj / df) * 365 / (end - t).days
    quotes = {q["quote_key"]: q for q in picks(c, m["market_id"])}
    for index, (key, model) in enumerate(((BASE, rate), (CREDIT, spread)), 1):
        q = quotes[COMPONENTS[key]]
        input_bp = float(q["normalized_value"]) * 10000
        model_bp = model * 10000
        residual = model_bp - input_bp
        tol = rules["qa_tolerance_bp"]
        yield (
            index,
            built[key]["artifact_id"],
            input_bp,
            model_bp,
            residual,
            tol,
            abs(residual) <= tol,
        )


@router.post(PATH + "/qa", operation_id="runMarketQa", status_code=201)
def qa(request: Request, market_id: UUID, body: Revision):
    def save(c):
        m = guard(c, market_id, body.expected_revision, ["QA_PENDING"])
        checks = list(qa_values(c, m, artifacts(c, market_id)))
        passed = all(x[-1] for x in checks)
        id = one(
            c,
            "INSERT INTO qa_run(market_id,revision,passed) VALUES (%s,%s,%s) RETURNING qa_id",
            (market_id, m["revision"], passed),
        )["qa_id"]
        for check in checks:
            c.execute(
                """INSERT INTO qa_check(qa_id,check_no,artifact_id,input_value,model_value,residual,tolerance,passed,unit,severity)
              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'bp','REQUIRED')""",
                (id, *check),
            )
        state = "QA_PENDING" if passed else "QA_FAILED"
        c.execute(
            "UPDATE market SET state=%s,qa_id=%s WHERE market_id=%s",
            (state, id, market_id),
        )
        audit(c, market_id, state)
        return {
            "qa_id": id,
            "market_id": market_id,
            "state": state,
            "passed": passed,
            "checks": rows(
                c, "SELECT * FROM qa_check WHERE qa_id=%s ORDER BY check_no", (id,)
            ),
        }

    return write(request, body, 201, save)


@router.post(
    PATH + "/qa/{qa_id}/acknowledgements", operation_id="ackWarning", status_code=201
)
def ack(request: Request, market_id: UUID, qa_id: UUID, body: Ack):
    def save(c):
        why = require_reason(body.reason)
        m = guard(c, market_id, body.expected_revision, ["QA_PENDING"])
        if m["qa_id"] != qa_id:
            raise Problem("STALE_QA", "QAが更新されています", 409)
        return one(
            c,
            "UPDATE qa_check SET ack_reason=%s WHERE qa_id=%s AND check_no=%s AND severity='WARNING' RETURNING *",
            (why, qa_id, body.check_no),
        )

    return write(request, body, 201, save)


@router.post(PATH + "/lock", operation_id="lockMarket", response_model=MarketDetail)
def lock(request: Request, market_id: UUID, body: Lock):
    def save(c):
        m = guard(c, market_id, body.expected_revision, ["QA_PENDING"])
        built = artifacts(c, market_id)
        required = setting(c, m["build_setting_id"], "BUILD")["rules"].get(
            "components", COMPONENTS
        )
        current = {a["artifact_id"] for a in built.values()}
        checks = rows(
            c,
            """SELECT q.* FROM qa_check q JOIN qa_run r USING(qa_id)
            WHERE r.qa_id=%s AND r.market_id=%s AND r.revision=%s""",
            (body.qa_id, market_id, m["revision"]),
        )
        if (
            m["qa_id"] != body.qa_id
            or m["refresh_required_components"]
            or built.keys() != required.keys()
            or {q["artifact_id"] for q in checks} != current
            or not all(map(qa_check_accepted, checks))
        ):
            raise Problem("QA_INCOMPLETE", "現行の構築物でQAを完了してください", 409)
        c.execute(
            "UPDATE market SET state='LOCKED',locked_at=%s WHERE market_id=%s",
            (now(), market_id),
        )
        audit(c, market_id, "LOCKED", body.reason.strip())
        return detail(c, market_id)

    return write(request, body, 200, save)


def change_state(c, id, body, target):
    why = require_reason(body.reason)
    states = ["QA_PENDING", "QA_FAILED", "BUILD_FAILED"]
    if target == "DISCARDED":
        states.append("DRAFT")
    guard(c, id, body.expected_revision, states)
    c.execute(
        "UPDATE market SET state=%s,qa_id=NULL,revision=revision+1 WHERE market_id=%s",
        (target, id),
    )
    audit(c, id, target, why)
    return detail(c, id)


@router.post(
    PATH + "/return-to-draft",
    operation_id="returnMarketDraft",
    response_model=MarketDetail,
)
def return_draft(request: Request, market_id: UUID, body: Change):
    return write(
        request, body, 200, lambda c: change_state(c, market_id, body, "DRAFT")
    )


@router.post(
    PATH + "/discard", operation_id="discardMarket", response_model=MarketDetail
)
def discard(request: Request, market_id: UUID, body: Change):
    return write(
        request, body, 200, lambda c: change_state(c, market_id, body, "DISCARDED")
    )


@router.post(
    PATH + "/clones",
    operation_id="cloneMarket",
    response_model=MarketDetail,
    status_code=201,
)
def clone(request: Request, market_id: UUID, body: Change):
    def save(c):
        why = require_reason(body.reason)
        m = guard(c, market_id, body.expected_revision, ["LOCKED"])
        logic = unique_logic(c, "BUILD")
        id = one(
            c,
            """INSERT INTO market(parent_market_id,scope,market_date,ref_id,build_setting_id,build_logic_id,fixing_set_id,observation_cutoff,fixing_cutoff,state)
          SELECT market_id,scope,market_date,ref_id,build_setting_id,%s,fixing_set_id,observation_cutoff,fixing_cutoff,'DRAFT'
          FROM market WHERE market_id=%s RETURNING market_id""",
            (logic, market_id),
        )["market_id"]
        c.execute(
            "INSERT INTO market_quote SELECT %s,quote_key,quote_version_id,decision_id FROM market_quote WHERE market_id=%s",
            (id, market_id),
        )
        if logic == m["build_logic_id"]:
            c.execute(
                "INSERT INTO market_component SELECT %s,component_key,artifact_id FROM market_component WHERE market_id=%s",
                (id, market_id),
            )
        audit(c, id, "CLONED", why)
        return detail(c, id)

    return write(request, body, 201, save)


@router.post(PATH + "/stop", operation_id="stopMarket", response_model=MarketDetail)
def stop(request: Request, market_id: UUID, body: Stop):
    def save(c):
        m = guard(c, market_id, body.expected_revision, ["LOCKED"])
        if m["stopped_at"]:
            raise Problem("MARKET_STOPPED", "利用停止済みです", 409)
        why = require_reason(body.reason)
        if body.successor_market_id:
            succ = one(
                c,
                "SELECT * FROM market WHERE market_id=%s",
                (body.successor_market_id,),
            )
            if (
                succ["state"] != "LOCKED"
                or succ["stopped_at"]
                or succ["scope"] != m["scope"]
                or succ["market_id"] == market_id
            ):
                raise Problem(
                    "INVALID_SUCCESSOR",
                    "利用可能な同一範囲の後継マーケットデータを指定してください",
                )
        c.execute(
            "UPDATE market SET stopped_at=%s,stop_reason=%s,successor_market_id=%s WHERE market_id=%s",
            (now(), why, body.successor_market_id, market_id),
        )
        audit(c, market_id, "STOPPED", why)
        return detail(c, market_id)

    return write(request, body, 200, save)
