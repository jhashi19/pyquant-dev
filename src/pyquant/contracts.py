from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

# For new operations require_reason enforces this pattern after receipt lookup.
# Older versions could accept whitespace; their receipts must still replay.
RequiredReason = Annotated[
    str, Field(min_length=1, json_schema_extra={"pattern": r"\S"})
]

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


class Issue(BaseModel):
    code: str
    message: str
    field: str | None = None
    raw_value: str | None = None
    severity: Literal["WARNING", "ERROR"] | None = None
    index_id: str | None = None
    tenor: str | None = None


class Conflict(BaseModel):
    current_state: str
    current_version_id: UUID | None = None
    conflicting_version_id: UUID | None = None
    current_revision: int | None = None
    current_draft_token: UUID | None = None


class ErrorDetail(BaseModel):
    code: str
    message: str
    issues: list[Issue]
    job_id: UUID | None
    status: Literal["REJECTED"] | None
    conflict: Conflict | None = None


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


class StoredDetail(BaseModel):
    # Also retain database lineage columns in the public representation.
    model_config = ConfigDict(extra="allow")


class Action(BaseModel):
    name: str
    enabled: bool
    reason_code: str | None
    message: str


class Event(BaseModel):
    event: str
    reason: str
    recorded_at: datetime


class LogicVersion(BaseModel):
    logic_id: UUID
    version: str
    git_sha: str
    dirty: bool
    artifact_sha256: str
    lock_sha256: str


class ReferenceScope(BaseModel):
    scope: str


class ReferenceVersion(StoredDetail):
    ref_id: UUID
    set_key: str
    version_no: int
    state: str
    rules: dict


class ReferenceDetail(ReferenceVersion):
    scopes: list[ReferenceScope]


class ReferencePage(BaseModel):
    items: list[ReferenceVersion]
    page: int
    page_size: int
    total: int


class TradeVersion(StoredDetail):
    trade_id: UUID
    trade_version_id: UUID
    version_state: Literal["DRAFT", "COMMITTED", "SUPERSEDED", "DISCARDED"]
    contract_state: Literal["ACTIVE", "CANCELLED"] | None
    ref_id: UUID | None
    committed_at: datetime | None
    draft_token: UUID
    payments: list[dict]
    history: list[Event]
    job_ids: list[UUID]


class ContextMember(BaseModel):
    trade_id: UUID
    trade_version_id: UUID
    collateral_ccy: str


class ContextDetail(StoredDetail):
    context_id: UUID
    trade_set_id: UUID
    members: list[ContextMember]
    valuation_date: date
    ref_id: UUID
    market_id: UUID
    market_cutoff: datetime
    pricing_setting_id: UUID
    execution_setting_id: UUID
    build_setting_id: UUID
    fixing_set_id: UUID
    fixing_count: int
    eval_logic_id: UUID
    report_ccy: str | None
    requested: dict
    submitted_job_id: UUID | None


class Progress(BaseModel):
    completed: int
    target: int


class Attempt(StoredDetail):
    attempt_id: UUID
    attempt_no: int
    reason: str | None


class JobDetail(JobReceipt, StoredDetail):
    market_id: UUID
    stop_reason: str | None
    logic_id: UUID
    reason: str | None
    requested_at: datetime
    progress: Progress
    coverage: Coverage
    attempts: list[Attempt]
    actions: list[Action]
    history: list[Event]


class MissingComponent(BaseModel):
    component_key: str
    state: Literal["MISSING"]
    artifact_id: None


class DiscountNode(BaseModel):
    node_date: date
    df: float


class CreditNode(BaseModel):
    node_date: date
    adjusted_df: float


class QuoteInput(StoredDetail):
    quote_key: str
    quote_version_id: UUID
    import_id: UUID
    row_no: int
    raw_value: str
    raw_unit: str
    raw_line: str
    normalized_value: str


class BuiltComponent(StoredDetail):
    component_key: str
    state: Literal["BUILT"]
    artifact_id: UUID
    build_attempt_id: UUID
    build_logic_id: UUID
    fixing_set_id: UUID
    fixing_count: int
    parent_artifact_id: UUID | None
    annual_spread: str | None
    nodes: list[DiscountNode | CreditNode]
    inputs: list[QuoteInput]


class MarketDetail(StoredDetail):
    market_id: UUID
    state: Literal[
        "DRAFT",
        "BUILDING",
        "BUILD_FAILED",
        "QA_PENDING",
        "QA_FAILED",
        "LOCKED",
        "DISCARDED",
    ]
    market_date: date
    scope: str
    revision: int
    observation_cutoff: datetime
    ref_id: UUID
    build_setting_id: UUID
    qa_id: UUID | None
    locked_at: datetime | None
    stopped_at: datetime | None
    stop_reason: str | None
    successor_market_id: UUID | None
    components: list[MissingComponent | BuiltComponent]
    quotes: list[QuoteInput]
    build_attempts: list[dict]
    qa_runs: list[dict]
    actions: list[Action]
    history: list[Event]
    job_ids: list[UUID]
