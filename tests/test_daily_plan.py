from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from enums import CompletenessStatus, Priority, RiskLevel, TicketStatus
from models.ticket import SealTicket
from services.daily_plan_service import DailyPlanService


def test_high_priority_high_risk_ticket_is_first(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    urgent = ticket_factory(
        ticket_id="PLAN-URGENT",
        status=TicketStatus.READY_FOR_PROCESSING,
        priority=Priority.P0,
        priority_score=120,
        risk_level=RiskLevel.CRITICAL,
        deadline=reference_now + timedelta(hours=2),
    )
    normal = ticket_factory(
        ticket_id="PLAN-NORMAL",
        status=TicketStatus.READY_FOR_PROCESSING,
        priority=Priority.P2,
        priority_score=25,
        risk_level=RiskLevel.LOW,
        deadline=reference_now + timedelta(days=4),
    )
    plan = DailyPlanService().generate_plan([normal, urgent], now=reference_now)

    assert [item.ticket_id for item in plan] == [urgent.ticket_id, normal.ticket_id]
    assert [item.rank for item in plan] == [1, 2]


def test_incomplete_information_queue_is_after_processable_ticket(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    incomplete_p0 = ticket_factory(
        ticket_id="PLAN-INCOMPLETE",
        status=TicketStatus.WAITING_FOR_INFORMATION,
        priority=Priority.P0,
        priority_score=150,
        completeness_status=CompletenessStatus.INCOMPLETE,
        missing_fields=["deadline"],
        deadline=None,
    )
    processable_p2 = ticket_factory(
        ticket_id="PLAN-PROCESSABLE",
        status=TicketStatus.READY_FOR_PROCESSING,
        priority=Priority.P2,
        priority_score=25,
        deadline=reference_now + timedelta(days=2),
    )

    plan = DailyPlanService().generate_plan(
        [incomplete_p0, processable_p2],
        now=reference_now,
    )

    assert [item.ticket_id for item in plan] == [
        processable_p2.ticket_id,
        incomplete_p0.ticket_id,
    ]
    assert any("缺失信息" in reason for reason in plan[1].reasons)


def test_terminal_tickets_are_not_in_daily_plan(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    completed = ticket_factory(status=TicketStatus.COMPLETED)

    assert DailyPlanService().generate_plan([completed], now=reference_now) == []
