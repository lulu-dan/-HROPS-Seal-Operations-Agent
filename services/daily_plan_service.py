from __future__ import annotations

from datetime import datetime
from typing import Iterable

from enums import CompletenessStatus, RiskLevel, TicketStatus
from enums.ticket_status import OPEN_TICKET_STATUSES
from models.agent_models import DailyPlanItem
from models.ticket import SealTicket
from services.risk_service import RiskService


class DailyPlanService:
    def __init__(self, risk_service: RiskService | None = None) -> None:
        self.risk_service = risk_service or RiskService()

    def generate_plan(
        self, tickets: Iterable[SealTicket], *, now: datetime | None = None
    ) -> list[DailyPlanItem]:
        candidates = [ticket for ticket in tickets if ticket.status in OPEN_TICKET_STATUSES]

        def sort_key(ticket: SealTicket) -> tuple[object, ...]:
            # 信息不完整的工单需要跟进，但不会挤占“立即处理”队列。
            information_queue = (
                1 if ticket.completeness_status is CompletenessStatus.INCOMPLETE else 0
            )
            risks = self.risk_service.detect_ticket_risks(ticket, now=now)
            risk_rank = max((risk.risk_level.rank for risk in risks), default=ticket.risk_level.rank)
            sla_rank = ticket.sla_status.rank
            sla_deadline_key = ticket.sla_deadline or datetime.max
            deadline_key = ticket.deadline or datetime.max
            return (
                information_queue,
                ticket.priority.rank,
                -sla_rank,
                -risk_rank,
                -ticket.priority_score,
                sla_deadline_key,
                deadline_key,
                ticket.submit_time,
                ticket.ticket_id,
            )

        ordered = sorted(candidates, key=sort_key)
        plan: list[DailyPlanItem] = []
        for index, ticket in enumerate(ordered, start=1):
            risks = self.risk_service.detect_ticket_risks(ticket, now=now)
            reasons = [risk.reason for risk in risks]
            if ticket.status is TicketStatus.WAITING_FOR_INFORMATION:
                reasons.append("需要跟进缺失信息，暂不进入立即处理队列。")
            if not reasons:
                reasons.append(f"按 {ticket.priority.value} 优先级和截止时间排序。")
            plan.append(
                DailyPlanItem(
                    rank=index,
                    ticket_id=ticket.ticket_id,
                    title=ticket.title,
                    ticket_type=ticket.ticket_type,
                    status=ticket.status,
                    priority=ticket.priority,
                    priority_score=ticket.priority_score,
                    risk_level=max(
                        (risk.risk_level for risk in risks),
                        key=lambda level: level.rank,
                        default=ticket.risk_level,
                    ),
                    deadline=ticket.deadline,
                    sla_deadline=ticket.sla_deadline,
                    sla_status=ticket.sla_status,
                    assigned_to=ticket.assigned_to,
                    reasons=reasons,
                )
            )
        return plan

    def get_daily_work_plan(
        self, tickets: Iterable[SealTicket], *, now: datetime | None = None
    ) -> list[DailyPlanItem]:
        return self.generate_plan(tickets, now=now)
