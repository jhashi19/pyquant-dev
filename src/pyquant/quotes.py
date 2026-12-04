import csv
import hashlib
import io
from datetime import date, datetime
from decimal import Decimal, DecimalException, localcontext
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, Request, UploadFile
from pydantic import AwareDatetime, BaseModel, Field

from .db import (
    Problem,
    audit,
    encoded,
    now,
    one,
    page,
    require_reason,
    rows,
    session,
    write,
)
from .reference import setting

router = APIRouter()
HEADER = ["quote_id", "value", "unit", "observed_at", "source"]


def csv_records(original, header):
    """Yield each CSV record with its physical start line and original text."""
    try:
        text = original.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise Problem("INVALID_CSV", "UTF-8のCSVを指定してください") from exc
    if "\x00" in text:
        raise Problem("INVALID_CSV", "CSVにNUL文字が含まれています")
    stream = io.StringIO(text, newline="")
    lines = stream.readlines()
    stream.seek(0)
    reader = csv.reader(stream, strict=True)
    try:
        if next(reader, None) != header:
            raise Problem("CSV_HEADER", "ヘッダーが入力規約と一致しません")
        header_end = reader.line_num
        while True:
            start = reader.line_num
            values = next(reader, None)
            if values is None:
                break
            yield (
                {
                    "row_no": start + 1,
                    "raw_line": "".join(lines[start : reader.line_num]).rstrip("\r\n"),
                },
                values,
            )
        if reader.line_num == header_end:
            raise Problem("EMPTY_CSV", "CSVにデータ行がありません")
    except csv.Error as exc:
        raise Problem("INVALID_CSV", str(exc)) from exc


def parse_csv(original, units):
    records = []
    for row, values in csv_records(original, HEADER):
        try:
            if len(values) != 5:
                raise Problem("COLUMN_COUNT", "5列が必要です", field="row")
            key, raw, unit, stamp, source = values
            if key not in units:
                raise Problem(
                    "UNKNOWN_QUOTE", "B1にクォートがありません", field="quote_id"
                )
            if not source.strip():
                raise Problem("MISSING_SOURCE", "情報源が必要です", field="source")
            if unit != units[key]:
                raise Problem(
                    "UNKNOWN_UNIT",
                    f"{key} の単位に {units[key]} を指定してください",
                    field="unit",
                )
            try:
                observed = datetime.fromisoformat(stamp)
                if observed.utcoffset() is None:
                    raise ValueError
            except ValueError:
                raise Problem(
                    "INVALID_TIMESTAMP",
                    "観測時刻にはオフセットが必要です",
                    field="observed_at",
                )
            try:
                value = Decimal(raw)
                if not value.is_finite():
                    raise ValueError
                with localcontext() as ctx:
                    ctx.prec = max(ctx.prec, len(value.as_tuple().digits))
                    normalized = value.scaleb(-2 if unit == "%" else -4)
                if (
                    normalized.adjusted() > 131071
                    or normalized.as_tuple().exponent < -16383
                ):
                    raise ValueError
            except (DecimalException, ValueError):
                raise Problem("INVALID_VALUE", "有限の十進値が必要です", field="value")
            row["quote"] = (key, raw, unit, normalized, observed, source)
        except Problem as exc:
            issue = exc.body["issues"][0]
            row["issue"] = {
                **issue,
                "raw_value": dict(zip(HEADER, values)).get(issue["field"]),
                "row_no": row["row_no"],
            }
        records.append(row)
    return records


class QuoteDecision(BaseModel):
    decision: Literal["ADOPT", "EXCLUDE"]
    reason: str = Field(
        default_factory=str,
        description="初回採用時は任意。除外・既存判断の更新時は必須。",
    )
    previous_decision_id: UUID | None = None


@router.post("/imports", operation_id="createImport", status_code=202)
def create_import(
    request: Request,
    file: UploadFile = File(),
    market_date: date = Form(),
    build_setting_id: UUID = Form(),
):
    original = file.file.read()
    if not original:
        raise Problem("EMPTY_FILE", "ファイルが空です")

    def create(c):
        setting(c, build_setting_id, "BUILD")
        id = one(
            c,
            "INSERT INTO run(kind,status,requested_at) VALUES ('IMPORT','QUEUED',%s) RETURNING run_id",
            (now(),),
        )["run_id"]
        c.execute(
            "INSERT INTO import_batch VALUES (%s,%s,%s,%s,%s)",
            (id, market_date, build_setting_id, file.filename, original),
        )
        audit(c, id, "QUEUED")
        return {"import_id": id, "status": "QUEUED"}

    response = write(
        request,
        [
            file.filename,
            market_date,
            build_setting_id,
            hashlib.sha256(original).hexdigest(),
        ],
        202,
        create,
    )
    response.headers["Location"] = "/api/v1/imports/" + str(
        __import__("json").loads(response.body)["import_id"]
    )
    return response


@router.get("/imports/{import_id}", operation_id="getImport")
def get_import(import_id: UUID):
    with session() as c:
        batch = one(
            c,
            """SELECT import_id,filename,market_date,build_setting_id,r.status,r.attempt_no,r.reason,r.target_count,r.success_count,r.failed_count
          FROM import_batch b JOIN run r ON r.run_id=b.import_id WHERE import_id=%s""",
            (import_id,),
        )
        items = rows(
            c,
            """SELECT i.row_no,i.raw_line,i.issue,q.quote_version_id,q.quote_key,q.raw_value,q.raw_unit,q.normalized_value,
          q.observed_at,q.source FROM import_row i LEFT JOIN normalized_quote q USING(import_id,row_no) WHERE i.import_id=%s ORDER BY row_no""",
            (import_id,),
        )
        for item in items:
            item["decisions"] = rows(
                c,
                "SELECT * FROM quote_decision WHERE quote_version_id=%s ORDER BY seq DESC",
                (item["quote_version_id"],),
            )
            item["normalized_unit"] = "decimal" if item["quote_version_id"] else None
        return encoded(
            {
                **batch,
                "rows": items,
                "issues": [
                    {**i["issue"], "import_id": import_id} for i in items if i["issue"]
                ],
            }
        )


@router.post(
    "/quotes/{quote_version_id}/decisions", operation_id="decideQuote", status_code=201
)
def decide(request: Request, quote_version_id: UUID, body: QuoteDecision):
    def save(c):
        one(
            c,
            "SELECT * FROM quote_version WHERE quote_version_id=%s FOR UPDATE",
            (quote_version_id,),
        )
        latest = c.execute(
            "SELECT decision_id FROM quote_decision WHERE quote_version_id=%s ORDER BY seq DESC LIMIT 1",
            (quote_version_id,),
        ).fetchone()
        if (latest and latest["decision_id"]) != body.previous_decision_id:
            raise Problem("DECISION_CONFLICT", "先行する判断を確認してください", 409)
        why = (
            body.reason.strip()
            if latest is None and body.decision == "ADOPT"
            else require_reason(body.reason)
        )
        return one(
            c,
            "INSERT INTO quote_decision(quote_version_id,decision,reason,decided_at) VALUES (%s,%s,%s,%s) RETURNING *",
            (quote_version_id, body.decision, why, now()),
        )

    return write(request, body, 201, save)


@router.get("/quotes", operation_id="listQuotes")
def list_quotes(
    market_date: date,
    decision: Literal["ADOPT"],
    quote_key: str | None = None,
    observation_cutoff: AwareDatetime | None = None,
    page_number: int = 1,
    page_size: int = 50,
):
    with session() as c:
        data = rows(
            c,
            """SELECT q.*,d.decision_id,'decimal' AS normalized_unit FROM normalized_quote q JOIN import_batch b USING(import_id)
        JOIN LATERAL (SELECT decision_id,decision FROM quote_decision WHERE quote_version_id=q.quote_version_id ORDER BY seq DESC LIMIT 1) d ON true
        WHERE b.market_date=%s AND d.decision=%s AND q.quote_key=coalesce(%s,q.quote_key) AND q.observed_at<=coalesce(%s,q.observed_at)
        ORDER BY q.quote_key,q.observed_at DESC,q.quote_version_id""",
            (market_date, decision, quote_key, observation_cutoff),
        )
        return encoded(page(data, page_number, page_size))
