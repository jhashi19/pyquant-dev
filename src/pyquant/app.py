import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg import IntegrityError

from . import fixing_imports, fixings, jobs, markets, quotes, reference, trades
from .db import Problem, encoded
from .worker import recover


@asynccontextmanager
async def lifespan(app):
    async def sweep():
        while True:
            try:
                await asyncio.to_thread(recover)
            except Exception:
                logging.getLogger(__name__).exception("Lease recovery failed")
            await asyncio.sleep(10)

    task = asyncio.create_task(sweep())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="pyquant", version="0.1.0", lifespan=lifespan)
for router in (
    reference.router,
    trades.router,
    quotes.router,
    fixing_imports.router,
    fixings.router,
    markets.router,
    jobs.router,
):
    app.include_router(router, prefix="/api/v1")


@app.exception_handler(Problem)
async def problem_handler(request: Request, exc: Problem):
    return JSONResponse(encoded(exc.body), status_code=exc.status)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    if any(
        e["type"] == "json_invalid" or e["loc"][:1] == ("header",) for e in exc.errors()
    ):
        problem = Problem(
            "INVALID_REQUEST", "JSON本文または要求ヘッダーの形式を確認してください", 400
        )
        return JSONResponse(problem.body, 400)
    issues = []
    for error in exc.errors():
        loc = error["loc"]
        field = str(loc[-1])
        if "terms" in loc:
            parts = loc[loc.index("terms") :]
            field = ".".join(map(str, parts))
        issue = {"field": field, "message": error["msg"], "code": "INVALID_FIELD"}
        issues.append(issue)
    return JSONResponse(
        {
            "code": "INVALID_FIELD",
            "message": "入力項目を確認してください",
            "issues": issues,
            "job_id": None,
            "status": None,
        },
        422,
    )


@app.exception_handler(IntegrityError)
async def integrity_handler(request: Request, exc: IntegrityError):
    conflict = exc.sqlstate in ("23505", "23P01")
    error = Problem(
        "CONFLICT" if conflict else "INVALID_FIELD",
        "既存の版または入力制約と整合しません",
        409 if conflict else 422,
    )
    return JSONResponse(error.body, error.status)
