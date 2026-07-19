"""工单查询 Tools；只调用 TicketService，不直接访问数据库。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from agent.tools._shared import enum_value, parse_date, parse_datetime, to_jsonable


def get_today_tickets(ticket_service: Any, now: str | datetime | None = None) -> dict[str, Any]:
    tickets = ticket_service.list_today(now=parse_datetime(now))
    return {"count": len(tickets), "tickets": to_jsonable(tickets)}


def get_open_tickets(ticket_service: Any) -> dict[str, Any]:
    tickets = ticket_service.list_open()
    return {"count": len(tickets), "tickets": to_jsonable(tickets)}


def get_ticket_detail(ticket_service: Any, ticket_id: str) -> dict[str, Any]:
    ticket = ticket_service.get_ticket(ticket_id.strip().upper())
    if ticket is None:
        return {"found": False, "ticket_id": ticket_id.strip().upper(), "ticket": None}
    return {"found": True, "ticket": to_jsonable(ticket)}


def search_tickets(
    ticket_service: Any,
    ticket_type: str | None = None,
    status: str | None = None,
    statuses: list[str] | None = None,
    priority: str | None = None,
    applicant: str | None = None,
    assigned_to: str | None = None,
    completeness_status: str | None = None,
    sla_status: str | None = None,
    date: str | date | None = None,
    date_from: str | date | None = None,
    date_to: str | date | None = None,
    open_only: bool = False,
    include_quarantined: bool = False,
) -> dict[str, Any]:
    # 延迟导入可保持 Tool 层独立于领域模块初始化顺序。
    from enums.completeness_status import CompletenessStatus
    from enums.priority import Priority
    from enums.sla_status import SLAStatus
    from enums.ticket_status import TicketStatus
    from enums.ticket_type import TicketType

    selected_statuses = [enum_value(TicketStatus, item) for item in statuses or []]
    excluded: list[TicketStatus] | None = None
    if open_only:
        excluded = [
            TicketStatus.COMPLETED,
            TicketStatus.ARCHIVED,
            TicketStatus.CANCELLED,
        ]
    selected_date = parse_date(date)
    tickets = ticket_service.search_tickets(
        ticket_type=enum_value(TicketType, ticket_type),
        status=enum_value(TicketStatus, status),
        statuses=selected_statuses or None,
        priority=enum_value(Priority, priority),
        applicant=applicant,
        assigned_to=assigned_to,
        completeness_status=enum_value(CompletenessStatus, completeness_status),
        sla_status=enum_value(SLAStatus, sla_status),
        date_from=selected_date or parse_date(date_from),
        date_to=selected_date or parse_date(date_to),
        exclude_statuses=excluded,
        include_quarantined=include_quarantined,
    )
    return {"count": len(tickets), "tickets": to_jsonable(tickets)}


def get_stale_tickets(
    ticket_service: Any,
    hours: int = 24,
    now: str | datetime | None = None,
) -> dict[str, Any]:
    if hours <= 0:
        raise ValueError("hours 必须大于 0")
    tickets = ticket_service.get_stale_tickets(hours=hours, now=parse_datetime(now))
    return {"count": len(tickets), "hours": hours, "tickets": to_jsonable(tickets)}
