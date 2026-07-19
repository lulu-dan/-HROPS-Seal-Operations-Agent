"""跨字段数据一致性检查。

完整性服务回答“业务必填字段是否齐全”；本服务回答“字段之间是否互相矛盾”。
发现阻断问题时，运营快照会隔离该工单，避免 Agent 基于异常数据给出建议。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from enums import TicketStatus
from services.errors import DataIntegrityError, InputValidationError


@dataclass(frozen=True)
class IntegrityIssue:
    code: str
    message: str
    severity: str = "HIGH"


@dataclass(frozen=True)
class IntegrityReport:
    issues: tuple[IntegrityIssue, ...] = ()

    @property
    def is_valid(self) -> bool:
        return not self.issues


class TicketIntegrityService:
    """无数据库依赖的确定性跨字段检查器。"""

    def inspect(self, ticket: Any) -> IntegrityReport:
        issues: list[IntegrityIssue] = []
        submit_time: datetime | None = getattr(ticket, "submit_time", None)
        deadline: datetime | None = getattr(ticket, "deadline", None)
        sla_deadline: datetime | None = getattr(ticket, "sla_deadline", None)
        last_updated_at: datetime | None = getattr(ticket, "last_updated_at", None)
        completed_at: datetime | None = getattr(ticket, "completed_at", None)
        sla_hours: float | None = getattr(ticket, "sla_hours", None)
        status_value = getattr(ticket, "status", None)
        status = TicketStatus(status_value) if status_value is not None else None

        if submit_time is None:
            issues.append(IntegrityIssue("SUBMIT_TIME_MISSING", "提交时间缺失", "CRITICAL"))
        if submit_time is not None and deadline is not None and deadline < submit_time:
            issues.append(
                IntegrityIssue(
                    "DEADLINE_BEFORE_SUBMIT",
                    "业务截止时间早于提交时间",
                    "CRITICAL",
                )
            )
        if submit_time is not None and sla_deadline is not None and sla_deadline < submit_time:
            issues.append(
                IntegrityIssue(
                    "SLA_DEADLINE_BEFORE_SUBMIT",
                    "SLA 截止时间早于提交时间",
                    "CRITICAL",
                )
            )
        if sla_hours is None or sla_hours <= 0:
            issues.append(IntegrityIssue("INVALID_SLA_HOURS", "SLA 时长必须大于 0"))
        if submit_time is not None and last_updated_at is not None and last_updated_at < submit_time:
            issues.append(
                IntegrityIssue("UPDATE_BEFORE_SUBMIT", "最后更新时间早于提交时间")
            )
        if submit_time is not None and completed_at is not None and completed_at < submit_time:
            issues.append(
                IntegrityIssue("COMPLETION_BEFORE_SUBMIT", "完成时间早于提交时间")
            )
        if status is TicketStatus.COMPLETED and completed_at is None:
            issues.append(
                IntegrityIssue("COMPLETED_AT_MISSING", "已完成工单缺少完成时间")
            )
        if status in {
            TicketStatus.NEW,
            TicketStatus.PENDING_REVIEW,
            TicketStatus.WAITING_FOR_INFORMATION,
            TicketStatus.READY_FOR_PROCESSING,
            TicketStatus.IN_PROGRESS,
            TicketStatus.BLOCKED,
            TicketStatus.OVERDUE,
        } and completed_at is not None:
            issues.append(
                IntegrityIssue("OPEN_TICKET_HAS_COMPLETED_AT", "开放工单不应存在完成时间")
            )

        return IntegrityReport(tuple(issues))

    def validate_input(self, value: Any) -> None:
        submit_time: datetime | None = getattr(value, "submit_time", None)
        deadline: datetime | None = getattr(value, "deadline", None)
        sla_deadline: datetime | None = getattr(value, "sla_deadline", None)
        sla_hours: float | None = getattr(value, "sla_hours", None)
        messages: list[str] = []
        if submit_time is None:
            messages.append("提交时间缺失")
        if submit_time is not None and deadline is not None and deadline < submit_time:
            messages.append("业务截止时间不能早于提交时间")
        if submit_time is not None and sla_deadline is not None and sla_deadline < submit_time:
            messages.append("SLA 截止时间不能早于提交时间")
        if sla_hours is not None and sla_hours <= 0:
            messages.append("SLA 时长必须大于 0")
        if messages:
            raise InputValidationError("；".join(messages))

    def validate_persisted(self, ticket: Any) -> None:
        report = self.inspect(ticket)
        if report.issues:
            ticket_id = getattr(ticket, "ticket_id", "UNKNOWN")
            raise DataIntegrityError(
                f"工单 {ticket_id} 存在数据一致性问题，已拒绝继续写入："
                + "；".join(issue.message for issue in report.issues)
            )
