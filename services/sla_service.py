from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from enums import SLAStatus, TicketStatus, TicketType
from enums.ticket_status import TERMINAL_TICKET_STATUSES
from services._time import comparable_now

if TYPE_CHECKING:
    from models.ticket import SealTicket


class SLAService:
    """管理本项目虚构的 SLA 配置与状态计算。

    这些时长只用于展示确定性时效管理，不来自任何真实企业制度。
    """

    DEFAULT_HOURS: dict[TicketType, float] = {
        TicketType.SEAL_CONTRACT: 48.0,
        TicketType.SEAL_CERTIFICATE: 24.0,
        TicketType.SEAL_CHANGE: 36.0,
        TicketType.SEAL_AGREEMENT: 48.0,
        TicketType.SEAL_OTHER: 72.0,
    }
    WARNING_THRESHOLD_HOURS = 6.0

    def default_hours(self, ticket_type: TicketType | str | None) -> float:
        if ticket_type is None:
            return self.DEFAULT_HOURS[TicketType.SEAL_OTHER]
        return self.DEFAULT_HOURS[TicketType(ticket_type)]

    def calculate_deadline(
        self,
        submit_time: datetime,
        *,
        ticket_type: TicketType | str | None = None,
        sla_hours: float | None = None,
    ) -> datetime:
        hours = sla_hours if sla_hours is not None else self.default_hours(ticket_type)
        if hours <= 0:
            raise ValueError("sla_hours 必须大于 0")
        return submit_time + timedelta(hours=float(hours))

    def calculate_status(
        self,
        sla_deadline: datetime | None,
        *,
        now: datetime | None = None,
        completed_at: datetime | None = None,
        terminal: bool = False,
    ) -> SLAStatus:
        if sla_deadline is None:
            return SLAStatus.NORMAL

        # 已完成/归档工单以实际完成时刻判断是否履约；在 SLA 内完成后不再显示预警。
        if terminal:
            if completed_at is None:
                return SLAStatus.NORMAL
            return (
                SLAStatus.BREACHED
                if completed_at > sla_deadline
                else SLAStatus.NORMAL
            )

        current = comparable_now(sla_deadline, now)
        hours_remaining = (sla_deadline - current).total_seconds() / 3600
        if hours_remaining < 0:
            return SLAStatus.BREACHED
        if hours_remaining <= self.WARNING_THRESHOLD_HOURS:
            return SLAStatus.WARNING
        return SLAStatus.NORMAL

    def status_for(self, ticket: "SealTicket", *, now: datetime | None = None) -> SLAStatus:
        return self.calculate_status(
            ticket.sla_deadline,
            now=now,
            completed_at=ticket.completed_at,
            terminal=ticket.status in TERMINAL_TICKET_STATUSES,
        )

    def apply(self, ticket: "SealTicket", *, now: datetime | None = None) -> SLAStatus:
        """补齐 SLA 派生字段并返回当前状态。"""

        if not ticket.sla_hours or ticket.sla_hours <= 0:
            ticket.sla_hours = self.default_hours(ticket.ticket_type)
        if ticket.sla_deadline is None:
            ticket.sla_deadline = self.calculate_deadline(
                ticket.submit_time,
                ticket_type=ticket.ticket_type,
                sla_hours=ticket.sla_hours,
            )
        ticket.sla_status = self.status_for(ticket, now=now)
        return ticket.sla_status


__all__ = ["SLAService", "SLAStatus"]
