from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .contracts import Action, Event, RequiredReason

FixingFilterText = Annotated[str, Field(pattern=r"^[^\x00]*$")]
FixingState = Literal["DRAFT", "CONFIRMED", "SUPERSEDED", "DISCARDED"]


class FixingCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*")
    @classmethod
    def storable_text(cls, value):
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("NUL文字を含む入力は保存できません")
        return value


class DraftInput(FixingCommand):
    previous_version_id: UUID | None
    reason: str = ""


class CsvDraft(DraftInput):
    import_id: UUID
    row_no: int = Field(ge=2)


class ManualDraft(DraftInput):
    ref_id: UUID
    index_id: str
    tenor: str
    observation_date: str = Field(json_schema_extra={"format": "date"})
    value: str
    unit: str
    published_at: str = Field(json_schema_extra={"format": "date-time"})
    source: str


class Confirmation(FixingCommand):
    draft_token: UUID
    expected_current_version_id: UUID | None
    reason: str = ""


class Discard(FixingCommand):
    draft_token: UUID
    reason: RequiredReason


class ImportReceipt(BaseModel):
    import_id: UUID
    status: Literal["QUEUED"]


class RowDiagnostic(BaseModel):
    severity: Literal["WARNING", "ERROR"]
    code: str
    field: str
    message: str
    raw_value: str | None


class CandidateId(BaseModel):
    import_id: UUID
    row_no: int


class Candidate(CandidateId):
    ref_id: UUID
    raw_line: str
    index_id: str | None
    tenor: str | None
    observation_date: date | None
    raw_value: str | None
    raw_unit: str | None
    normalized_value: str | None
    published_at: datetime | None
    source: str | None
    issues: list[RowDiagnostic]
    current_version_id: UUID | None
    occupying_version_id: UUID | None
    selectable: bool


class CandidatePage(BaseModel):
    items: list[Candidate]
    page: int
    page_size: int
    total: int


class RelatedCandidates(BaseModel):
    index_id: str
    tenor: str
    observation_date: date
    candidates: list[CandidateId]


class FixingImport(BaseModel):
    import_id: UUID
    filename: str
    ref_id: UUID
    status: Literal["QUEUED", "RUNNING", "SUCCEEDED", "PARTIAL", "FAILED"]
    attempt_no: int
    reason: str | None
    target_count: int
    success_count: int
    failed_count: int
    confirmed_count: int
    rows: list[Candidate]
    related_candidates: list[RelatedCandidates]


class DraftReceipt(BaseModel):
    fixing_version_id: UUID
    version_no: int
    state: Literal["DRAFT"]
    draft_token: UUID


class TransitionReceipt(BaseModel):
    fixing_version_id: UUID
    state: Literal["CONFIRMED", "DISCARDED"]
    server_time: datetime


class VersionEntry(BaseModel):
    fixing_version_id: UUID
    version_no: int
    previous_version_id: UUID | None
    state: FixingState
    source_kind: Literal["CSV", "MANUAL"]
    import_id: UUID | None
    row_no: int | None
    recorded_at: datetime
    confirmed_at: datetime | None


class FixingVersion(VersionEntry):
    index_id: str
    tenor: str
    observation_date: date
    ref_id: UUID
    source: str
    raw_value: str
    raw_unit: str
    normalized_value: str
    published_at: datetime
    reason: str
    discard_reason: str | None
    draft_token: UUID | None


class FixingPage(BaseModel):
    items: list[FixingVersion]
    page: int
    page_size: int
    total: int


class FixingDetail(FixingVersion):
    current_version_id: UUID | None
    raw_line: str | None
    version_history: list[VersionEntry]
    history: list[Event]
    fixing_set_ids: list[UUID]
    actions: list[Action]
