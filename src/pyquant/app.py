import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg import IntegrityError

from . import jobs, markets, quotes, reference, trades
from .worker import recover
from .db import Problem, encoded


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
    markets.router,
    jobs.router,
):
    app.include_router(router, prefix="/api/v1")


@app.exception_handler(Problem)
async def problem_handler(request: Request, exc: Problem):
    return JSONResponse(encoded(exc.body), status_code=exc.status)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    issues = [
        {"field": str(e["loc"][-1]), "message": e["msg"], "code": "INVALID_FIELD"}
        for e in exc.errors()
    ]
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
