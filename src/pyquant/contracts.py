from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

Status = Literal[
    "RECEIVED",
    "VALIDATING",
    "REJECTED",
    "QUEUED",
    "RUNNING",
    "CANCEL_REQUESTED",
    "CANCELLED",
    "FAILED",
    "COMPLETED_WITH_ERRORS",
    "COMPLETED",
]


class JobReceipt(BaseModel):
    job_id: UUID
    context_id: UUID
    source_job_id: UUID | None
    status: Status


class ErrorDetail(BaseModel):
    code: str
    message: str
    issues: list[dict]
    job_id: UUID | None
    status: Literal["REJECTED"] | None
    conflict: dict | None = None


class Coverage(BaseModel):
    success: int
    failed: int
    target: int
    unit: Literal["TRADE"]


class BondPrice(BaseModel):
    settlement_date: date
    clean: float
    dirty: float
    accrued: float
    unit: Literal["PER_100"]


class Cashflow(BaseModel):
    event_key: str
    payment_no: int
    payment_date: date
    ccy: str
    amount: float
    discount_artifact_id: UUID
    discount_factor: float
    discounted_amount: float


class PvUnit(BaseModel):
    trade_id: UUID
    trade_version_id: UUID
    result_ccy: str
    collateral_ccy: str
    pv: float | None
    status: Literal["SUCCESS", "FAILED"]
    diagnostic_code: str | None
    model: str
    bond_price: BondPrice | None
    cashflows: list[Cashflow]
    clean: float | None
    dirty: float | None
    accrued: float | None
    settlement_date: date | None


class PvResults(BaseModel):
    kind: Literal["OFFICIAL", "UNIT_ERRORS", "NO_RESULT"]
    job_id: UUID
    context_id: UUID
    coverage: Coverage
    reason: str | None
    report_ccy: str | None
    totals_by_ccy: dict[str, float]
    report_total: float | None
    items: list[PvUnit]


submission_responses = {
    200: {"model": JobReceipt},
    **{code: {"model": ErrorDetail} for code in (400, 404, 409, 422)},
}
