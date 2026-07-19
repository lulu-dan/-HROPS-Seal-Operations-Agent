from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Iterable

from enums import CompletenessStatus, Priority, RiskLevel, SLAStatus, TicketStatus
from enums.ticket_status import TERMINAL_TICKET_STATUSES
from models.agent_models import TicketRisk
from models.ticket import SealTicket
from services._time import comparable_now


class RiskService:
    STALE_IN_PROGRESS_HOURS = 24
    WAITING_INFORMATION_HOURS = 48

    def detect_ticket_risks(
        self, ticket: SealTicket, *, now: datetime | None = None
    ) -> list[TicketRisk]:
        if ticket.status in TERMINAL_TICKET_STATUSES:
            return []

        reference = ticket.deadline or ticket.last_updated_at
        current = comparable_now(reference, now)
        risks: list[TicketRisk] = []

        effective_sla_status = ticket.sla_status
        hours_to_sla: float | None = None
        if ticket.sla_deadline is not None:
            hours_to_sla = (ticket.sla_deadline - current).total_seconds() / 3600
            if hours_to_sla < 0:
                effective_sla_status = SLAStatus.BREACHED
            elif hours_to_sla <= 6:
                effective_sla_status = SLAStatus.WARNING
            else:
                effective_sla_status = SLAStatus.NORMAL

        if effective_sla_status is SLAStatus.BREACHED:
            detail = (
                f"，已超过 {abs(hours_to_sla):.1f} 小时"
                if hours_to_sla is not None
                else ""
            )
            risks.append(
                self._risk(
                    ticket,
                    "SLA_BREACHED",
                    RiskLevel.CRITICAL,
                    f"工单已超过项目配置的虚构 SLA{detail}。",
                )
            )
        elif effective_sla_status is SLAStatus.WARNING:
            detail = (
                f"，剩余 {max(hours_to_sla, 0):.1f} 小时"
                if hours_to_sla is not None
                else ""
            )
            risks.append(
                self._risk(
                    ticket,
                    "SLA_WARNING",
                    RiskLevel.HIGH,
                    f"工单距离项目配置的虚构 SLA 截止时间不超过 6 小时{detail}。",
                )
            )

        if (
            ticket.completeness_status is CompletenessStatus.INCOMPLETE
            or bool(ticket.missing_fields)
        ):
            fields = "、".join(ticket.missing_fields or []) or "待补充业务字段"
            risks.append(
                self._risk(
                    ticket,
                    "INFORMATION_MISSING",
                    RiskLevel.HIGH,
                    f"工单业务信息不完整，缺少：{fields}。",
                )
            )

        if not ticket.assigned_to or not ticket.assigned_to.strip():
            risks.append(
                self._risk(
                    ticket,
                    "UNASSIGNED",
                    RiskLevel.MEDIUM,
                    "工单尚未分配虚构运营负责人。",
                )
            )

        if ticket.deadline is not None:
            hours_to_deadline = (ticket.deadline - current).total_seconds() / 3600
            if hours_to_deadline < 0:
                risks.append(
                    self._risk(
                        ticket,
                        "OVERDUE",
                        RiskLevel.CRITICAL,
                        f"工单已超期 {abs(hours_to_deadline):.1f} 小时，且尚未完成。",
                    )
                )
            elif hours_to_deadline <= 24:
                risks.append(
                    self._risk(
                        ticket,
                        "DEADLINE_RISK",
                        RiskLevel.HIGH,
                        f"工单将在 {hours_to_deadline:.1f} 小时后到期。",
                    )
                )
            elif hours_to_deadline <= 48:
                risks.append(
                    self._risk(
                        ticket,
                        "DEADLINE_RISK",
                        RiskLevel.MEDIUM,
                        f"工单将在 {hours_to_deadline:.1f} 小时后到期。",
                    )
                )

        hours_since_update = max(
            0.0, (current - ticket.last_updated_at).total_seconds() / 3600
        )
        if (
            ticket.status is TicketStatus.IN_PROGRESS
            and hours_since_update > self.STALE_IN_PROGRESS_HOURS
        ):
            risks.append(
                self._risk(
                    ticket,
                    "STALE_IN_PROGRESS",
                    RiskLevel.HIGH,
                    f"处理中工单已 {hours_since_update:.1f} 小时没有更新。",
                )
            )
        if (
            ticket.status is TicketStatus.WAITING_FOR_INFORMATION
            and hours_since_update > self.WAITING_INFORMATION_HOURS
        ):
            risks.append(
                self._risk(
                    ticket,
                    "WAITING_INFORMATION_TOO_LONG",
                    RiskLevel.HIGH,
                    f"等待补充信息已持续 {hours_since_update:.1f} 小时。",
                )
            )
        if ticket.priority in {Priority.P0, Priority.P1} and ticket.status in {
            TicketStatus.NEW,
            TicketStatus.PENDING_REVIEW,
            TicketStatus.READY_FOR_PROCESSING,
        }:
            risks.append(
                self._risk(
                    ticket,
                    "HIGH_PRIORITY_NOT_STARTED",
                    RiskLevel.HIGH,
                    f"{ticket.priority.value} 高优先级工单尚未开始处理。",
                )
            )
        if ticket.status is TicketStatus.BLOCKED:
            risks.append(
                self._risk(ticket, "BLOCKED", RiskLevel.HIGH, "工单当前处于阻塞状态。")
            )
        return risks

    def detect_all(
        self, tickets: Iterable[SealTicket], *, now: datetime | None = None
    ) -> list[TicketRisk]:
        return [risk for ticket in tickets for risk in self.detect_ticket_risks(ticket, now=now)]

    def detect_risks(
        self, ticket: SealTicket, *, now: datetime | None = None
    ) -> list[TicketRisk]:
        return self.detect_ticket_risks(ticket, now=now)

    def highest_risk_level(
        self, ticket: SealTicket, *, now: datetime | None = None
    ) -> RiskLevel:
        risks = self.detect_ticket_risks(ticket, now=now)
        return max((risk.risk_level for risk in risks), key=lambda item: item.rank, default=RiskLevel.LOW)

    def summarize(
        self, tickets: Iterable[SealTicket], *, now: datetime | None = None
    ) -> dict[str, object]:
        risks = self.detect_all(tickets, now=now)
        by_type = Counter(risk.risk_type for risk in risks)
        affected = {risk.ticket_id for risk in risks}
        return {
            "risk_ticket_count": len(affected),
            "risk_event_count": len(risks),
            "by_type": dict(sorted(by_type.items())),
            "risks": [risk.model_dump(mode="json") for risk in risks],
        }

    @staticmethod
    def _risk(
        ticket: SealTicket, risk_type: str, level: RiskLevel, reason: str
    ) -> TicketRisk:
        return TicketRisk(
            ticket_id=ticket.ticket_id,
            risk_type=risk_type,
            risk_level=level,
            reason=reason,
        )
