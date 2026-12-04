from datetime import date
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import AwareDatetime

from .contracts import ErrorDetail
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
from .fixing_contracts import (
    Confirmation,
    CsvDraft,
    Discard,
    DraftReceipt,
    FixingDetail,
    FixingFilterText,
    FixingPage,
    FixingState,
    ManualDraft,
    TransitionReceipt,
)
from .fixing_imports import (
    KEY,
    WRITE_HEADER,
    checked_publication_day,
    fixing_reference,
    validate_values,
)

router = APIRouter(
    responses={code: {"model": ErrorDetail} for code in (400, 404, 409, 422)}
)


def conflict(parent, conflicting_id, state, message):
    raise Problem(
        "FIXING_CONFLICT",
        message,
        409,
        conflict={
            "current_version_id": parent["current_version_id"],
            "conflicting_version_id": conflicting_id,
            "current_state": state,
        },
    )


def draft_values(c, body):
    if isinstance(body, ManualDraft):
        ref = fixing_reference(c, body.ref_id)
        values = validate_values(body.model_dump(), ref)
        if issues := values.pop("issues"):
            first = issues[0]
            raise Problem(
                first["code"], first["message"], field=first["field"], issues=issues
            )
        return {
            **values,
            "ref_id": body.ref_id,
            "source_kind": "MANUAL",
            "import_id": None,
            "row_no": None,
        }

    batch = one(
        c,
        """SELECT ref_id,status FROM fixing_import_batch JOIN run ON import_id=run_id
                      WHERE import_id=%s""",
        (body.import_id,),
    )
    if batch["status"] in ("QUEUED", "RUNNING"):
        raise Problem("IMPORT_PENDING", "取込の完了を待ってください", 409)
    row = one(
        c,
        "SELECT * FROM fixing_import_row WHERE import_id=%s AND row_no=%s",
        (body.import_id, body.row_no),
    )
    if row["normalized_value"] is None:
        raise Problem(
            "INVALID_FIXING_ROW",
            "行エラーのある原行は選択できません",
            field="row_no",
            issues=row["issue"],
        )
    return {**row, "ref_id": batch["ref_id"], "source_kind": "CSV"}


@router.post(
    "/fixing-versions",
    operation_id="createFixingDraft",
    status_code=201,
    response_model=DraftReceipt,
    openapi_extra=WRITE_HEADER,
)
def create_draft(request: Request, body: CsvDraft | ManualDraft):
    def save(c):
        values = draft_values(c, body)
        key = tuple(values[k] for k in KEY)
        c.execute(
            """INSERT INTO fixing_key(index_id,tenor,observation_date) VALUES (%s,%s,%s)
                     ON CONFLICT (index_id,tenor,observation_date) DO NOTHING""",
            key,
        )
        parent = one(
            c,
            """SELECT fixing_key_id,current_version_id FROM fixing_key
                           WHERE (index_id,tenor,observation_date)=(%s,%s,%s) FOR UPDATE""",
            key,
        )
        current = parent["current_version_id"]
        previous = body.previous_version_id
        if previous is not None and previous != current:
            other = c.execute(
                "SELECT fixing_key_id FROM fixing_version WHERE fixing_version_id=%s",
                (previous,),
            ).fetchone()
            if other and other["fixing_key_id"] != parent["fixing_key_id"]:
                raise Problem(
                    "FIXING_KEY_MISMATCH",
                    "訂正では前版と同じ業務キーを指定してください",
                    field="previous_version_id",
                )
        if isinstance(body, CsvDraft):
            occupied = c.execute(
                """SELECT fixing_version_id,state FROM fixing_version
                                    WHERE import_id=%s AND row_no=%s AND state<>'DISCARDED'""",
                (body.import_id, body.row_no),
            ).fetchone()
            if occupied:
                conflict(
                    parent,
                    occupied["fixing_version_id"],
                    occupied["state"],
                    "原行はすでに使用されています",
                )
        if previous != current:
            conflict(
                parent,
                current,
                "CONFIRMED" if current else "EMPTY",
                "現行の前版を指定してください",
            )
        reason = require_reason(body.reason) if previous else ""
        stamp = now()
        result = one(
            c,
            """INSERT INTO fixing_version(fixing_key_id,version_no,previous_version_id,ref_id,
                     source_kind,source,import_id,row_no,raw_value,raw_unit,normalized_value,published_at,recorded_at,reason)
                SELECT %(fixing_key_id)s,coalesce(max(version_no),0)+1,%(previous)s,%(ref_id)s,
                     %(source_kind)s,%(source)s,%(import_id)s,%(row_no)s,%(raw_value)s,%(raw_unit)s,
                     %(normalized_value)s,%(published_at)s,%(recorded_at)s,%(reason)s
                FROM fixing_version WHERE fixing_key_id=%(fixing_key_id)s
                RETURNING fixing_version_id,version_no,state,draft_token""",
            {
                **values,
                **parent,
                "previous": previous,
                "recorded_at": stamp,
                "reason": reason,
            },
        )
        audit(
            c,
            result["fixing_version_id"],
            "DRAFT",
            body.reason.strip(),
            recorded_at=stamp,
        )
        return result

    return write(request, body, 201, save)


def locked_draft(c, version_id, token):
    # Acquire the stable parent first. Read the draft in the next statement so
    # its state/token reflect any transaction we waited for under READ COMMITTED.
    parent = one(
        c,
        """SELECT k.* FROM fixing_version v JOIN fixing_key k USING(fixing_key_id)
                       WHERE v.fixing_version_id=%s FOR UPDATE OF k""",
        (version_id,),
    )
    draft = one(
        c, "SELECT * FROM fixing_version WHERE fixing_version_id=%s", (version_id,)
    )
    if draft["state"] != "DRAFT" or draft["draft_token"] != token:
        conflict(
            parent,
            version_id,
            draft["state"],
            "下書きの状態・トークンを確認してください",
        )
    return {**parent, **draft}


def validate_confirmation(c, draft, expected, stamp):
    previous = draft["previous_version_id"]
    if previous != expected or previous != draft["current_version_id"]:
        conflict(
            draft,
            draft["current_version_id"],
            draft["state"],
            "前版が現行版と一致しません",
        )
    if draft["published_at"] > stamp:
        raise Problem(
            "FUTURE_PUBLICATION", "公表日時より前に確定できません", field="published_at"
        )
    # Stored candidates and drafts may have been accepted before the date check was introduced.
    ref = fixing_reference(c, draft["ref_id"])
    convention = ref["index_conventions"].get(draft["index_id"])
    if convention is None:
        raise Problem("UNKNOWN_INDEX", "参照版に指数規約がありません", field="index_id")
    checked_publication_day(
        draft["published_at"], draft["observation_date"], convention
    )


@router.post(
    "/fixing-versions/{version_id}/confirm",
    operation_id="confirmFixing",
    response_model=TransitionReceipt,
    openapi_extra=WRITE_HEADER,
)
def confirm(request: Request, version_id: UUID, body: Confirmation):
    def save(c):
        draft = locked_draft(c, version_id, body.draft_token)
        stamp = now()
        validate_confirmation(c, draft, body.expected_current_version_id, stamp)
        previous = draft["previous_version_id"]
        # The Step 1a trigger also moves the parent pointer and supersedes its predecessor.
        c.execute(
            """UPDATE fixing_version SET state='CONFIRMED',confirmed_at=%s,draft_token=NULL
                     WHERE fixing_version_id=%s""",
            (stamp, version_id),
        )
        if previous:
            audit(c, previous, "SUPERSEDED", draft["reason"], recorded_at=stamp)
        audit(c, version_id, "CONFIRMED", body.reason.strip(), recorded_at=stamp)
        return {
            "fixing_version_id": version_id,
            "state": "CONFIRMED",
            "server_time": stamp,
        }

    return write(request, body, 200, save)


@router.post(
    "/fixing-versions/{version_id}/discard",
    operation_id="discardFixing",
    response_model=TransitionReceipt,
    openapi_extra=WRITE_HEADER,
)
def discard(request: Request, version_id: UUID, body: Discard):
    def save(c):
        locked_draft(c, version_id, body.draft_token)
        reason = require_reason(body.reason)
        c.execute(
            """UPDATE fixing_version SET state='DISCARDED',draft_token=NULL,discard_reason=%s
                     WHERE fixing_version_id=%s""",
            (reason, version_id),
        )
        stamp = now()
        audit(c, version_id, "DISCARDED", reason, recorded_at=stamp)
        return {
            "fixing_version_id": version_id,
            "state": "DISCARDED",
            "server_time": stamp,
        }

    return write(request, body, 200, save)


VERSION_FIELDS = """k.index_id,k.tenor,k.observation_date,v.fixing_version_id,v.version_no,v.previous_version_id,
    v.ref_id,v.source_kind,v.source,v.import_id,v.row_no,v.raw_value,v.raw_unit,trim_scale(v.normalized_value) AS normalized_value,
    v.published_at,v.recorded_at,v.confirmed_at,v.reason,v.discard_reason,v.draft_token"""


@router.get("/fixings", operation_id="listFixings", response_model=FixingPage)
def list_fixings(
    index_id: FixingFilterText | None = None,
    tenor: FixingFilterText | None = None,
    observation_date_from: date | None = None,
    observation_date_to: date | None = None,
    state: FixingState | None = None,
    as_of: AwareDatetime | None = None,
    page_number: int = 1,
    page_size: int = 50,
):
    # fixings_at includes later superseded versions. At the cutoff each selected version was CONFIRMED.
    source, state_expr = (
        ("fixings_at(%s)", "'CONFIRMED'::text")
        if as_of
        else ("fixing_version", "v.state")
    )
    query = f"""SELECT {VERSION_FIELDS},{state_expr} AS state FROM {source} v JOIN fixing_key k USING(fixing_key_id)
                WHERE k.index_id=coalesce(%s,k.index_id) AND k.tenor=coalesce(%s,k.tenor)
                  AND k.observation_date BETWEEN coalesce(%s,k.observation_date) AND coalesce(%s,k.observation_date)
                  AND {state_expr}=coalesce(%s,{state_expr})
                ORDER BY k.index_id,k.tenor,k.observation_date,v.version_no DESC"""
    params = ([as_of] if as_of else []) + [
        index_id,
        tenor,
        observation_date_from,
        observation_date_to,
        state,
    ]
    with session() as c:
        return encoded(query_page(c, query, params, page_number, page_size))


@router.get(
    "/fixing-versions/{version_id}",
    operation_id="getFixingVersion",
    response_model=FixingDetail,
)
def get_version(version_id: UUID):
    with session() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        version = one(
            c,
            f"""SELECT {VERSION_FIELDS},v.state,k.fixing_key_id,k.current_version_id,r.raw_line
                         FROM fixing_version v JOIN fixing_key k USING(fixing_key_id)
                         LEFT JOIN fixing_import_row r ON (v.import_id,v.row_no)=(r.import_id,r.row_no)
                         WHERE v.fixing_version_id=%s""",
            (version_id,),
        )
        version["version_history"] = rows(
            c,
            """SELECT fixing_version_id,version_no,previous_version_id,state,
                  source_kind,import_id,row_no,recorded_at,confirmed_at FROM fixing_version
                  WHERE fixing_key_id=%s ORDER BY version_no""",
            (version["fixing_key_id"],),
        )
        version["fixing_set_ids"] = [
            r["fixing_set_id"]
            for r in rows(
                c,
                """SELECT fixing_set_id FROM fixing_member
                     WHERE fixing_version_id=%s ORDER BY fixing_set_id""",
                (version_id,),
            )
        ]
        version["history"] = history(c, version_id)
        draft = version["state"] == "DRAFT"
        confirm_action = action("confirmFixing", draft)
        if draft:
            try:
                validate_confirmation(c, version, version["previous_version_id"], now())
            except Problem as exc:
                confirm_action = action("confirmFixing", False, exc.body["code"])
        version["actions"] = [
            confirm_action,
            action("discardFixing", draft),
        ]
        return encoded(version)
