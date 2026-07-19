"""优先级、计划与状态变更 Tools。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from agent.tools._shared import enum_value, parse_datetime, to_jsonable


def calculate_ticket_priority(
    ticket_service: Any,
    ticket_id: str | None = None,
) -> dict[str, Any]:
    if ticket_id:
        ticket_service.refresh_open_snapshot()
        ticket = ticket_service.recalculate_priority(ticket_id.strip().upper())
        return {"count": 1, "tickets": [to_jsonable(ticket)]}
    # 由 Service 同时推进超期状态并刷新时间敏感评分，Tool 不操纵 Repository/Session。
    refreshed = ticket_service.refresh_open_snapshot()
    return {"count": len(refreshed), "tickets": to_jsonable(refreshed)}


def get_daily_work_plan(
    ticket_service: Any,
    daily_plan_service: Any,
    now: str | datetime | None = None,
) -> dict[str, Any]:
    at = parse_datetime(now)
    plan = daily_plan_service.generate_plan(ticket_service.list_open(now=at), now=at)
    return {"count": len(plan), "plan": to_jsonable(plan)}


def update_ticket_status(
    ticket_service: Any,
    ticket_id: str,
    new_status: str,
    note: str | None = None,
    expected_version: int | None = None,
) -> dict[str, Any]:
    from enums.ticket_status import TicketStatus

    # TicketService 内部强制调用集中状态机，并写入 TicketStatusHistory。
    ticket = ticket_service.update_ticket_status(
        ticket_id=ticket_id.strip().upper(),
        new_status=enum_value(TicketStatus, new_status),
        note=note,
        expected_version=expected_version,
    )
    return {"updated": True, "ticket": to_jsonable(ticket)}
