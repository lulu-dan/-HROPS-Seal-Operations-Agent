"""Service、Agent Tool 与 UI 之间共享的 Pydantic 数据契约。"""

from __future__ import annotations

from datetime import date, datetime, time
import re
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

from config.settings import get_settings
from enums import (
    CompletenessStatus,
    DataQualityStatus,
    Priority,
    RiskLevel,
    SLAStatus,
    TicketStatus,
    TicketType,
)


def _parse_business_datetime(value: Any, *, default_time: time) -> Any:
    if value is None or isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, default_time)
    if isinstance(value, str):
        try:
            parsed_date = date.fromisoformat(value)
        except ValueError:
            return value
        return datetime.combine(parsed_date, default_time)
    return value


class TicketCreate(BaseModel):
    """允许关键字段暂缺，以支持“AI 解析 → 人工确认”的中间态。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    ticket_id: str | None = Field(default=None, max_length=32)
    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    ticket_type: TicketType | None = None
    applicant: str | None = Field(default=None, max_length=100)
    employee_id: str | None = Field(default=None, max_length=50)
    business_reason: str | None = Field(default=None, max_length=4000)
    attachment: str | None = Field(default=None, max_length=500)
    certificate_type: str | None = Field(default=None, max_length=100)
    change_description: str | None = Field(default=None, max_length=4000)
    assigned_to: str | None = Field(default=None, max_length=100)
    submit_time: datetime = Field(default_factory=lambda: datetime.now().replace(microsecond=0))
    deadline: datetime | None = None
    sla_hours: float | None = Field(default=None, gt=0)
    sla_deadline: datetime | None = None
    sla_status: SLAStatus | None = None
    status: TicketStatus | None = None
    notes: str | None = Field(default=None, max_length=4000)
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("submit_time", mode="before")
    @classmethod
    def parse_submit_time(cls, value: Any) -> Any:
        return _parse_business_datetime(value, default_time=time(9, 0))

    @field_validator("ticket_id", mode="after")
    @classmethod
    def normalize_ticket_id(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        normalized = value.upper()
        if re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,31}", normalized) is None:
            raise ValueError("工单编号只能包含字母、数字、下划线和连字符")
        return normalized

    @field_validator("idempotency_key", mode="after")
    @classmethod
    def blank_idempotency_key_is_missing(cls, value: str | None) -> str | None:
        return value or None

    @field_validator("deadline", "sla_deadline", mode="before")
    @classmethod
    def parse_deadline(cls, value: Any) -> Any:
        return _parse_business_datetime(value, default_time=time(18, 0))

    @field_validator("submit_time", "deadline", "sla_deadline", mode="after")
    @classmethod
    def normalize_database_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return value
        if value.tzinfo is None:
            return value.replace(microsecond=0)
        local_zone = ZoneInfo(get_settings().timezone)
        return value.astimezone(local_zone).replace(tzinfo=None, microsecond=0)

    @model_validator(mode="after")
    def validate_time_relationships(self) -> "TicketCreate":
        if self.deadline is not None and self.deadline < self.submit_time:
            raise ValueError("业务截止时间不能早于提交时间")
        if self.sla_deadline is not None and self.sla_deadline < self.submit_time:
            raise ValueError("SLA 截止时间不能早于提交时间")
        return self


class TicketRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ticket_id: str
    title: str | None
    description: str | None
    ticket_type: TicketType | None
    applicant: str | None
    employee_id: str | None
    business_reason: str | None
    attachment: str | None
    certificate_type: str | None
    change_description: str | None
    assigned_to: str | None
    submit_time: datetime
    deadline: datetime | None
    sla_hours: float
    sla_deadline: datetime | None
    sla_status: SLAStatus
    status: TicketStatus
    priority: Priority
    priority_score: float
    completeness_status: CompletenessStatus
    missing_fields: list[str]
    risk_level: RiskLevel
    last_updated_at: datetime
    completed_at: datetime | None
    notes: str | None
    version: int
    data_quality_status: DataQualityStatus


class TicketSearchFilters(BaseModel):
    ticket_type: TicketType | None = None
    status: TicketStatus | None = None
    statuses: list[TicketStatus] | None = None
    priority: Priority | None = None
    applicant: str | None = None
    assigned_to: str | None = None
    completeness_status: CompletenessStatus | None = None
    sla_status: SLAStatus | None = None
    date_from: date | datetime | None = None
    date_to: date | datetime | None = None
    exclude_statuses: list[TicketStatus] | None = None
    include_quarantined: bool = False


class StatusUpdate(BaseModel):
    ticket_id: str
    new_status: TicketStatus
    note: str | None = None
    expected_version: int | None = Field(default=None, ge=1)


class CompletenessResult(BaseModel):
    status: CompletenessStatus
    missing_fields: list[str] = Field(default_factory=list)

    @computed_field
    @property
    def is_complete(self) -> bool:
        return self.status is CompletenessStatus.COMPLETE

    @computed_field
    @property
    def completeness_status(self) -> CompletenessStatus:
        """与数据库字段同名的只读别名。"""

        return self.status


class PriorityResult(BaseModel):
    score: float
    priority: Priority
    explanations: list[str] = Field(default_factory=list)

    @computed_field
    @property
    def priority_score(self) -> float:
        return self.score


class TicketRisk(BaseModel):
    ticket_id: str
    risk_type: str
    risk_level: RiskLevel
    reason: str


class DailyPlanItem(BaseModel):
    rank: int
    ticket_id: str
    title: str | None
    ticket_type: TicketType | None
    status: TicketStatus
    priority: Priority
    priority_score: float
    risk_level: RiskLevel
    deadline: datetime | None
    sla_deadline: datetime | None = None
    sla_status: SLAStatus = SLAStatus.NORMAL
    assigned_to: str | None = None
    reasons: list[str] = Field(default_factory=list)
