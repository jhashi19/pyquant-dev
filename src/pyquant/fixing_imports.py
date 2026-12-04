import hashlib
import json
import re
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, DecimalException
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, File, Form, Request, UploadFile

from .contracts import ErrorDetail
from .db import Problem, audit, encoded, now, one, query_page, rows, session, write
from .fixing_contracts import (
    CandidatePage,
    FixingFilterText,
    FixingImport,
    ImportReceipt,
)
from .quotes import csv_records
from .reference import get_ref
from .valuation import business

router = APIRouter(
    responses={code: {"model": ErrorDetail} for code in (400, 404, 409, 422)}
)
# write() validates this header and serializes all operations sharing the ID.
WRITE_HEADER = {
    "parameters": [
        {
            "in": "header",
            "name": "X-Operation-Id",
            "required": True,
            "schema": {"type": "string", "format": "uuid"},
        }
    ]
}
KEY = ("index_id", "tenor", "observation_date")
HEADER = [*KEY, "value", "unit", "published_at", "source"]
UNIT_SCALE = {"%": 2, "bp": 4, "decimal": 0}


def fixing_reference(c, ref_id):
    ref = get_ref(c, ref_id)
    if ref["state"] != "PUBLISHED" or not ref.get("index_conventions"):
        raise Problem(
            "INVALID_REFERENCE",
            "指数規約のある公開参照版を指定してください",
            field="ref_id",
        )
    return ref


def checked_publication_day(published, observation, convention):
    day = published.astimezone(ZoneInfo(convention["timezone"])).date()
    if observation is not None and day < observation:
        raise Problem(
            "PUBLICATION_BEFORE_OBSERVATION",
            "公表日時は指数の現地日で観測日以降を指定してください",
            field="published_at",
        )
    return day


def validate_values(raw, ref):
    issues = []

    def issue(field, code, message):
        issues.append(
            {
                "severity": "ERROR",
                "field": field,
                "code": code,
                "message": message,
                "raw_value": raw.get(field),
            }
        )

    def check_day(field, value):
        try:
            if not business(value, ref["calendar"]):
                issue(field, "NON_BUSINESS_DAY", "営業日を指定してください")
        except Problem as exc:
            issue(field, exc.body["code"], str(exc))

    convention = ref["index_conventions"].get(raw.get("index_id"))
    if convention is None:
        issue("index_id", "UNKNOWN_INDEX", "参照版に指数規約がありません")
    elif convention["tenor"] != raw.get("tenor"):
        issue("tenor", "UNKNOWN_TENOR", "指数のテナーを確認してください")

    observation = published = normalized = None
    try:
        raw_date = raw.get("observation_date", "")
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw_date):
            raise ValueError
        observation = date.fromisoformat(raw_date)
        check_day("observation_date", observation)
    except ValueError:
        issue(
            "observation_date",
            "INVALID_DATE",
            "観測日をYYYY-MM-DD形式で指定してください",
        )
    try:
        published = datetime.fromisoformat(raw.get("published_at", ""))
        if published.utcoffset() is None:
            raise ValueError
        if convention:
            check_day(
                "published_at",
                checked_publication_day(published, observation, convention),
            )
    except Problem as exc:
        issue("published_at", exc.body["code"], str(exc))
    except (ValueError, OverflowError):
        published = None
        issue("published_at", "INVALID_TIMESTAMP", "公表日時にはオフセットが必要です")

    scale = UNIT_SCALE.get(raw.get("unit"))
    if scale is None:
        issue(
            "unit", "UNKNOWN_UNIT", "単位は %、bp、decimal のいずれかを指定してください"
        )
    try:
        value = raw.get("value", "")
        if not re.fullmatch(
            r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", value
        ):
            raise ValueError
        number = Decimal(value)
        sign, digits, exponent = number.as_tuple()
        # Shift the decimal point exactly, independently of the Decimal context precision.
        exponent -= scale or 0
        if exponent < -16383 or len(digits) + exponent > 131072:
            raise ValueError
        normalized = Decimal((sign, digits, exponent))
    except (DecimalException, ValueError, OverflowError):
        issue("value", "INVALID_VALUE", "保存可能な有限の十進値を指定してください")
    if not raw.get("source", "").strip():
        issue("source", "MISSING_SOURCE", "情報源を指定してください")

    return {
        "index_id": raw.get("index_id"),
        "tenor": raw.get("tenor"),
        "observation_date": observation,
        "raw_value": raw.get("value"),
        "raw_unit": raw.get("unit"),
        "normalized_value": None if issues else normalized,
        "published_at": published,
        "source": raw.get("source"),
        "issues": issues,
    }


def parse_fixing_csv(original, ref):
    records = []
    counts = Counter()
    for record, values in csv_records(original, HEADER):
        row = {**record, **validate_values(dict(zip(HEADER, values)), ref)}
        if len(values) != len(HEADER):
            row["issues"].append(
                {
                    "severity": "ERROR",
                    "field": "row",
                    "code": "COLUMN_COUNT",
                    "message": "7列が必要です",
                    "raw_value": row["raw_line"],
                }
            )
            row["normalized_value"] = None
        counts[tuple(row[k] for k in KEY)] += 1
        records.append(row)
    for row in records:
        key = tuple(row[k] for k in KEY)
        if all(key) and counts[key] > 1:
            row["issues"].append(
                {
                    "severity": "WARNING",
                    "field": "observation_date",
                    "code": "DUPLICATE_KEY",
                    "message": "同じファイルに同じ指数・テナー・観測日の行があります",
                    "raw_value": key[2].isoformat(),
                }
            )
    return records


@router.post(
    "/fixing-imports",
    operation_id="createFixingImport",
    status_code=202,
    response_model=ImportReceipt,
    openapi_extra=WRITE_HEADER,
)
def create_import(
    request: Request,
    file: Annotated[UploadFile, File()],
    ref_id: Annotated[UUID, Form()],
):
    original = file.file.read()

    def create(c):
        if "\x00" in file.filename:
            raise Problem(
                "INVALID_FIELD", "ファイル名にNUL文字が含まれています", field="filename"
            )
        if not original:
            raise Problem("EMPTY_FILE", "ファイルが空です")
        fixing_reference(c, ref_id)
        run = one(
            c,
            """INSERT INTO run(kind,status,requested_at) VALUES ('FIXING_IMPORT','QUEUED',%s)
                        RETURNING run_id AS import_id,status""",
            (now(),),
        )
        c.execute(
            """INSERT INTO fixing_import_batch(import_id,ref_id,filename,original)
                     VALUES (%s,%s,%s,%s)""",
            (run["import_id"], ref_id, file.filename, original),
        )
        audit(c, run["import_id"], "QUEUED")
        return run

    response = write(
        request,
        [file.filename, ref_id, hashlib.sha256(original).hexdigest()],
        202,
        create,
    )
    response.headers["Location"] = (
        "/api/v1/fixing-imports/" + json.loads(response.body)["import_id"]
    )
    return response


CANDIDATES = """
    SELECT r.import_id,r.row_no,b.ref_id,r.raw_line,r.index_id,r.tenor,r.observation_date,r.raw_value,r.raw_unit,
           trim_scale(r.normalized_value) AS normalized_value,r.published_at,r.source,coalesce(r.issue,'[]') AS issues,
           k.current_version_id,v.fixing_version_id AS occupying_version_id,
           (r.normalized_value IS NOT NULL AND v.fixing_version_id IS NULL) AS selectable
    FROM fixing_import_row r JOIN fixing_import_batch b USING(import_id)
    LEFT JOIN fixing_key k USING(index_id,tenor,observation_date)
    LEFT JOIN fixing_version v ON (v.import_id,v.row_no)=(r.import_id,r.row_no) AND v.state<>'DISCARDED'
"""


@router.get(
    "/fixing-imports/{import_id}",
    operation_id="getFixingImport",
    response_model=FixingImport,
)
def get_import(import_id: UUID):
    with session() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        batch = one(
            c,
            """SELECT b.import_id,b.filename,b.ref_id,r.status,r.attempt_no,r.reason,
                         r.target_count,r.success_count,r.failed_count,
                         (SELECT count(*) FROM fixing_version WHERE import_id=b.import_id AND confirmed_at IS NOT NULL)
                            AS confirmed_count
                         FROM fixing_import_batch b JOIN run r ON r.run_id=b.import_id WHERE b.import_id=%s""",
            (import_id,),
        )
        batch["rows"] = rows(
            c, CANDIDATES + " WHERE r.import_id=%s ORDER BY r.row_no", (import_id,)
        )
        batch["related_candidates"] = rows(
            c,
            """SELECT index_id,tenor,observation_date,
            jsonb_agg(jsonb_build_object('import_id',r.import_id,'row_no',r.row_no) ORDER BY r.import_id,r.row_no) AS candidates
            FROM fixing_import_row r JOIN (SELECT DISTINCT index_id,tenor,observation_date FROM fixing_import_row
                WHERE import_id=%s) keys USING(index_id,tenor,observation_date)
            WHERE r.normalized_value IS NOT NULL GROUP BY index_id,tenor,observation_date
            ORDER BY index_id,tenor,observation_date""",
            (import_id,),
        )
        return encoded(batch)


@router.get(
    "/fixing-candidates",
    operation_id="listFixingCandidates",
    response_model=CandidatePage,
)
def list_candidates(
    index_id: FixingFilterText | None = None,
    tenor: FixingFilterText | None = None,
    observation_date_from: date | None = None,
    observation_date_to: date | None = None,
    import_id: UUID | None = None,
    selected: bool | None = None,
    page_number: int = 1,
    page_size: int = 50,
):
    with session() as c:
        query = (
            CANDIDATES
            + """
            WHERE r.normalized_value IS NOT NULL AND r.index_id=coalesce(%s,r.index_id) AND r.tenor=coalesce(%s,r.tenor)
              AND r.observation_date BETWEEN coalesce(%s,r.observation_date) AND coalesce(%s,r.observation_date)
              AND r.import_id=coalesce(%s,r.import_id)
              AND (%s::boolean IS NULL OR (v.fixing_version_id IS NOT NULL)=%s)
            ORDER BY r.index_id,r.tenor,r.observation_date,r.import_id,r.row_no"""
        )
        return encoded(
            query_page(
                c,
                query,
                (
                    index_id,
                    tenor,
                    observation_date_from,
                    observation_date_to,
                    import_id,
                    selected,
                    selected,
                ),
                page_number,
                page_size,
            )
        )
