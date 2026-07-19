"""LLM 层的 Pydantic 数据契约。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

TicketTypeValue = Literal[
    "SEAL_CONTRACT",
    "SEAL_CERTIFICATE",
    "SEAL_CHANGE",
    "SEAL_AGREEMENT",
    "SEAL_OTHER",
]


class TicketPreview(BaseModel):
    """自然语言提取的人工确认预览；本模型没有保存数据库的方法。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    ticket_type: TicketTypeValue | None = None
    applicant: str | None = Field(default=None, max_length=100)
    employee_id: str | None = Field(default=None, max_length=50)
    business_reason: str | None = Field(default=None, max_length=4000)
    attachment: str | None = Field(default=None, max_length=500)
    certificate_type: str | None = Field(default=None, max_length=100)
    change_description: str | None = Field(default=None, max_length=4000)
    assigned_to: str | None = Field(default=None, max_length=100)
    submit_time: datetime | None = None
    deadline: datetime | None = None
    notes: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def blank_strings_are_missing(self) -> "TicketPreview":
        for name in (
            "title",
            "description",
            "applicant",
            "employee_id",
            "business_reason",
            "attachment",
            "certificate_type",
            "change_description",
            "assigned_to",
            "notes",
        ):
            if getattr(self, name) == "":
                setattr(self, name, None)
        return self

    @model_validator(mode="after")
    def validate_time_relationships(self) -> "TicketPreview":
        if (
            self.submit_time is not None
            and self.deadline is not None
            and self.deadline < self.submit_time
        ):
            raise ValueError("业务截止时间不能早于提交时间")
        return self

    def required_missing_fields(self) -> list[str]:
        required = ["title", "applicant", "ticket_type", "deadline"]
        business_required: dict[str, tuple[str, ...]] = {
            "SEAL_CONTRACT": ("business_reason", "attachment"),
            "SEAL_CERTIFICATE": ("certificate_type", "attachment"),
            "SEAL_CHANGE": ("change_description",),
            "SEAL_AGREEMENT": ("business_reason", "attachment"),
            "SEAL_OTHER": ("business_reason",),
        }
        if self.ticket_type is not None:
            required.extend(business_required[self.ticket_type])
        return [name for name in required if getattr(self, name) is None]


class TicketParseResult(BaseModel):
    preview: TicketPreview
    missing_fields: list[str]
    requires_human_review: bool = True
    saved: Literal[False] = False
    parser_mode: Literal["openai-compatible", "mock"]
    warning: str | None = None


class ProviderToolCall(BaseModel):
    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ProviderResponse(BaseModel):
    content: str | None = None
    tool_calls: list[ProviderToolCall] = Field(default_factory=list)
    raw_assistant_message: dict[str, Any] | None = None
