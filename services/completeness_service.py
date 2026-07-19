from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel

from enums import CompletenessStatus, TicketType
from models.agent_models import CompletenessResult


class CompletenessService:
    """确定性的业务完整性检查器。

    规则完全为当前项目虚构配置，不代表真实企业材料要求。基础字段保证工单
    可识别和可排期，业务字段则体现不同用印事项的差异。
    """

    BASE_REQUIRED_FIELDS: tuple[str, ...] = (
        "title",
        "applicant",
        "ticket_type",
        "deadline",
    )
    BUSINESS_REQUIRED_FIELDS: dict[TicketType, tuple[str, ...]] = {
        TicketType.SEAL_CONTRACT: ("applicant", "business_reason", "attachment"),
        TicketType.SEAL_CERTIFICATE: ("applicant", "certificate_type", "attachment"),
        TicketType.SEAL_CHANGE: ("applicant", "change_description"),
        TicketType.SEAL_AGREEMENT: ("applicant", "business_reason", "attachment"),
        TicketType.SEAL_OTHER: ("applicant", "business_reason"),
    }
    # 保留旧名称，避免调用方把“基础必填”误当作唯一完整性规则。
    REQUIRED_FIELDS: tuple[str, ...] = BASE_REQUIRED_FIELDS

    @staticmethod
    def _read(data: object, field: str) -> Any:
        if isinstance(data, Mapping):
            return data.get(field)
        if isinstance(data, BaseModel):
            return getattr(data, field, None)
        return getattr(data, field, None)

    def check(self, ticket: object) -> CompletenessResult:
        missing: list[str] = []
        for field in self.required_fields_for(ticket):
            value = self._read(ticket, field)
            if value is None or (isinstance(value, str) and not value.strip()):
                missing.append(field)
        status = CompletenessStatus.COMPLETE if not missing else CompletenessStatus.INCOMPLETE
        return CompletenessResult(status=status, missing_fields=missing)

    def required_fields_for(self, ticket: object) -> tuple[str, ...]:
        raw_type = self._read(ticket, "ticket_type")
        try:
            ticket_type = TicketType(raw_type) if raw_type is not None else None
        except ValueError:
            ticket_type = None

        ordered = list(self.BASE_REQUIRED_FIELDS)
        if ticket_type is not None:
            ordered.extend(self.BUSINESS_REQUIRED_FIELDS[ticket_type])
        # dict.fromkeys 保持展示顺序，并消除 applicant 等重复字段。
        return tuple(dict.fromkeys(ordered))

    def check_completeness(self, ticket: object) -> CompletenessResult:
        """更具描述性的兼容别名。"""

        return self.check(ticket)
