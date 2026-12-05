import hashlib
import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from uuid import UUID

import psycopg
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool


class Problem(Exception):
    def __init__(
        self,
        code,
        message,
        status=422,
        field=None,
        issue_details=None,
        *,
        issues=None,
        **extra,
    ):
        super().__init__(message)
        self.status = status
        issue = {"code": code, "message": message, **(issue_details or {})}
        if field:
            issue["field"] = field
        self.body = {
            **issue,
            "issues": issues or [issue],
            "job_id": None,
            "status": None,
            **extra,
        }


def now():
    fixture = os.getenv("PYQUANT_CLOCK_FILE")
    if fixture:
        moment = datetime.fromisoformat(Path(fixture).read_text().strip())
        if moment.utcoffset() is None:
            raise ValueError("Fixture clock requires an offset")
        return moment
    return datetime.now(timezone.utc)


def encoded(value):
    return jsonable_encoder(value, custom_encoder={Decimal: str})


def js(value):
    return Jsonb(encoded(value))


def dsn():
    return os.getenv(
        "PYQUANT_DSN", "host=127.0.0.1 port=5432 dbname=pyquant_dev user=pyquant_dev"
    )


@lru_cache(maxsize=1)
def pool():
    return ConnectionPool(
        dsn(),
        open=True,
        min_size=0,
        max_size=4,
        timeout=5,
        kwargs={
            "row_factory": dict_row,
            "options": "-c timezone=UTC -c search_path=pyquant,public",
        },
    )


@contextmanager
def session():
    with pool().connection() as conn:
        yield conn


def one(c, sql, args=()):
    row = c.execute(sql, args).fetchone()
    if row is None:
        raise Problem("NOT_FOUND", "指定されたデータがありません", 404)
    return row


def rows(c, sql, args=()):
    return c.execute(sql, args).fetchall()


def audit(c, target, event, reason="", *, recorded_at=None):
    c.execute(
        "INSERT INTO audit(object_id,event,reason,recorded_at) VALUES (%s,%s,%s,%s)",
        (target, event, reason, recorded_at or now()),
    )


def history(c, target):
    return rows(
        c,
        "SELECT event,reason,recorded_at FROM audit WHERE object_id=%s ORDER BY seq",
        (target,),
    )


def page(items, number=1, size=50):
    if number < 1 or not 1 <= size <= 500:
        raise Problem("INVALID_PAGE", "ページまたは件数が範囲外です")
    start = (number - 1) * size
    return {
        "items": items[start : start + size],
        "total": len(items),
        "page": number,
        "page_size": size,
    }


def action(name, enabled, reason="INVALID_STATE"):
    return {
        "name": name,
        "enabled": bool(enabled),
        "reason_code": None if enabled else reason,
        "message": "" if enabled else reason,
    }


def require_reason(value):
    value = value.strip()
    if not value:
        raise Problem("REASON_REQUIRED", "理由を入力してください", field="reason")
    return value


def write(request, payload, status, operation):
    key = request.headers.get("X-Operation-Id")
    try:
        key = UUID(key or "")
    except ValueError:
        raise Problem("INVALID_OPERATION_ID", "X-Operation-Id にUUIDが必要です", 400)
    body = encoded(payload)
    contents = json.dumps([request.method, request.url.path, body], sort_keys=True)
    digest = hashlib.sha256(contents.encode()).hexdigest()
    with session() as c:
        c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (str(key),))
        old = c.execute(
            "SELECT * FROM operation_receipt WHERE operation_id=%s", (key,)
        ).fetchone()
        if old:
            if old["request_hash"] != digest:
                raise Problem(
                    "OPERATION_CONFLICT", "操作IDが別の要求に使用されています", 409
                )
            return JSONResponse(old["response"], status_code=old["http_status"])
        reason = body.get("reason") if isinstance(body, dict) else None
        if isinstance(reason, str) and "\x00" in reason:
            raise Problem(
                "INVALID_FIELD", "理由にNUL文字は使用できません", field="reason"
            )
        result = encoded(operation(c))
        c.execute(
            "INSERT INTO operation_receipt VALUES (%s,%s,%s,%s)",
            (key, digest, status, js(result)),
        )
        return JSONResponse(result, status_code=status)


def migrate():
    with psycopg.connect(dsn(), options="-c timezone=UTC", row_factory=dict_row) as c:
        c.execute("SELECT pg_advisory_xact_lock(8010261)")
        c.execute("CREATE SCHEMA IF NOT EXISTS pyquant")
        c.execute("SET LOCAL search_path=pyquant,public")
        c.execute(
            "CREATE TABLE IF NOT EXISTS schema_version(name text PRIMARY KEY, sha256 text NOT NULL)"
        )
        for path in sorted((Path(__file__).parent / "migrations").glob("*.sql")):
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            old = c.execute(
                "SELECT sha256 FROM schema_version WHERE name=%s", (path.name,)
            ).fetchone()
            if old:
                if old["sha256"] != digest:
                    raise RuntimeError(f"Applied migration changed: {path.name}")
                continue
            c.execute(path.read_text())
            c.execute("INSERT INTO schema_version VALUES (%s,%s)", (path.name, digest))


def query_page(c, query, params, number, size):
    if number < 1 or not 1 <= size <= 500:
        raise Problem("INVALID_PAGE", "ページまたは件数が範囲外です")
    from psycopg import sql
    from psycopg.sql import Composable

    statement = query if isinstance(query, Composable) else sql.SQL(query)
    window = sql.SQL(
        "SELECT matched.*, count(*) OVER () AS _total FROM ({}) matched LIMIT %s OFFSET %s"
    ).format(statement)
    records = rows(c, window, (*params, size, (number - 1) * size))
    if records:
        total = records[0]["_total"]
        for item in records:
            del item["_total"]
    else:
        total = one(
            c,
            sql.SQL("SELECT count(*) AS n FROM ({}) matched").format(statement),
            params,
        )["n"]
    return {"items": records, "total": total, "page": number, "page_size": size}
