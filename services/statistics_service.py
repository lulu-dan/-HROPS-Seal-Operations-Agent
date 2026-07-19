from __future__ import annotations

from collections import Counter
from datetime import datetime, time, timedelta

from sqlalchemy.orm import Session

from enums import DataQualityStatus, Priority, RiskLevel, SLAStatus, TicketStatus, TicketType
from enums.ticket_status import OPEN_TICKET_STATUSES
from repositories.ticket_repository import TicketRepository
from services.risk_service import RiskService


class StatisticsService:
    def __init__(
        self, repository: TicketRepository, risk_service: RiskService | None = None
    ) -> None:
        self.repository = repository
        self.risk_service = risk_service or RiskService()

    @classmethod
    def for_session(cls, session: Session) -> "StatisticsService":
        """供 UI/应用装配层使用，避免页面直接依赖 Repository。"""

        return cls(TicketRepository(session))

    def get_statistics(self, *, now: datetime | None = None) -> dict[str, object]:
        current = now or datetime.now()
        tickets = self.repository.list_all()
        valid_tickets = [
            ticket
            for ticket in tickets
            if ticket.data_quality_status is DataQualityStatus.VALID
        ]
        today = self.repository.get_today_tickets(current)
        open_tickets = [
            ticket for ticket in valid_tickets if ticket.status in OPEN_TICKET_STATUSES
        ]
        risks = self.risk_service.detect_all(open_tickets, now=current)
        risk_ticket_ids = {risk.ticket_id for risk in risks}
        high_risk_ids = {
            risk.ticket_id
            for risk in risks
            if risk.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}
        }
        day_start = datetime.combine(current.date(), time.min)
        day_end = day_start + timedelta(days=1)

        by_type = Counter(
            ticket.ticket_type.value if ticket.ticket_type else "UNCLASSIFIED"
            for ticket in valid_tickets
        )
        by_status = Counter(ticket.status.value for ticket in valid_tickets)
        by_priority = Counter(ticket.priority.value for ticket in open_tickets)

        # 返回全部枚举键，Dashboard 即使计数为 0 也能稳定渲染。
        return {
            "total": len(tickets),
            "quarantined": sum(
                ticket.data_quality_status is DataQualityStatus.QUARANTINED
                for ticket in tickets
            ),
            "today_new": len(today),
            "open": len(open_tickets),
            "pending": sum(
                ticket.status
                in {TicketStatus.NEW, TicketStatus.PENDING_REVIEW, TicketStatus.READY_FOR_PROCESSING}
                for ticket in valid_tickets
            ),
            "in_progress": by_status[TicketStatus.IN_PROGRESS.value],
            "waiting_for_information": by_status[TicketStatus.WAITING_FOR_INFORMATION.value],
            "today_due": sum(
                ticket.deadline is not None
                and day_start <= ticket.deadline < day_end
                and ticket.status in OPEN_TICKET_STATUSES
                for ticket in valid_tickets
            ),
            "due_soon_48h": sum(
                ticket.deadline is not None
                and current <= ticket.deadline <= current + timedelta(hours=48)
                and ticket.status in OPEN_TICKET_STATUSES
                for ticket in valid_tickets
            ),
            "overdue": sum(
                ticket.deadline is not None
                and ticket.deadline < current
                and ticket.status in OPEN_TICKET_STATUSES
                for ticket in valid_tickets
            ),
            "sla_warning": sum(
                ticket.sla_status is SLAStatus.WARNING and ticket.status in OPEN_TICKET_STATUSES
                for ticket in valid_tickets
            ),
            "sla_breached": sum(
                ticket.sla_status is SLAStatus.BREACHED and ticket.status in OPEN_TICKET_STATUSES
                for ticket in valid_tickets
            ),
            "unassigned": sum(
                not (ticket.assigned_to or "").strip() and ticket.status in OPEN_TICKET_STATUSES
                for ticket in valid_tickets
            ),
            "risk_count": len(risk_ticket_ids),
            "high_risk": len(high_risk_ids),
            "completed": by_status[TicketStatus.COMPLETED.value],
            "completed_today": len(self.repository.get_completed_today(current)),
            "archived": by_status[TicketStatus.ARCHIVED.value],
            "by_type": {ticket_type.value: by_type[ticket_type.value] for ticket_type in TicketType},
            "by_status": {status.value: by_status[status.value] for status in TicketStatus},
            "by_priority": {priority.value: by_priority[priority.value] for priority in Priority},
        }

    def get_assignee_workload(
        self,
        *,
        assigned_to: str | None = None,
        unassigned_only: bool = False,
    ) -> dict[str, object]:
        """按负责人统计开放工单；空负责人统一归为 UNASSIGNED。"""

        normalized = assigned_to.strip() if assigned_to else None
        tickets = self.repository.get_open_by_assignee(
            assigned_to=normalized,
            unassigned_only=unassigned_only,
        )
        counts = Counter((ticket.assigned_to or "").strip() or "UNASSIGNED" for ticket in tickets)
        workloads = [
            {"assigned_to": name, "count": count}
            for name, count in sorted(
                counts.items(),
                key=lambda item: (-item[1], item[0]),
            )
        ]
        return {
            "assigned_to": normalized,
            "unassigned_only": unassigned_only,
            "count": len(tickets),
            "unassigned_count": counts.get("UNASSIGNED", 0),
            "workloads": workloads,
            "tickets": [ticket.as_dict() for ticket in tickets],
        }

    def get_daily_summary(self, *, now: datetime | None = None) -> dict[str, object]:
        statistics = self.get_statistics(now=now)
        return {
            "today_new": statistics["today_new"],
            "today_completed": statistics["completed_today"],
            "current_open": statistics["open"],
            "p0": statistics["by_priority"][Priority.P0.value],  # type: ignore[index]
            "p1": statistics["by_priority"][Priority.P1.value],  # type: ignore[index]
            "overdue": statistics["overdue"],
            "sla_warning": statistics["sla_warning"],
            "sla_breached": statistics["sla_breached"],
            "unassigned": statistics["unassigned"],
            "risk_count": statistics["risk_count"],
            "by_type": statistics["by_type"],
        }
