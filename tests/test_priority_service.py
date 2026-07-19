from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from enums import CompletenessStatus, Priority, RiskLevel, SLAStatus, TicketType
from models.ticket import SealTicket
from services.priority_service import PriorityService


def test_due_today_has_higher_priority_than_due_in_seven_days(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    due_today = ticket_factory(
        ticket_id="PRIORITY-TODAY",
        submit_time=reference_now - timedelta(hours=2),
        deadline=reference_now + timedelta(hours=6),
    )
    due_in_seven_days = ticket_factory(
        ticket_id="PRIORITY-WEEK",
        submit_time=reference_now - timedelta(hours=2),
        deadline=reference_now + timedelta(days=7),
    )
    service = PriorityService()

    today_result = service.calculate(due_today, now=reference_now)
    week_result = service.calculate(due_in_seven_days, now=reference_now)

    assert today_result.score > week_result.score
    assert today_result.priority.rank < week_result.priority.rank
    assert today_result.priority is Priority.P1
    # V1.1 合同类业务权重会把远期工单提升至 P2，但仍显著低于今日到期工单。
    assert week_result.priority is Priority.P2


def test_overdue_and_critical_risk_are_explainable_and_p0(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    ticket = ticket_factory(
        deadline=reference_now - timedelta(hours=1),
        risk_level=RiskLevel.CRITICAL,
    )

    result = PriorityService().calculate(ticket, now=reference_now)

    assert result.priority is Priority.P0
    assert result.score >= 100
    assert any("截止" in explanation for explanation in result.explanations)
    assert any("严重风险" in explanation for explanation in result.explanations)


def test_incomplete_ticket_retains_score_but_has_clear_explanation(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    ticket = ticket_factory(
        completeness_status=CompletenessStatus.INCOMPLETE,
        missing_fields=["deadline"],
        deadline=None,
    )

    result = PriorityService().calculate(ticket, now=reference_now)

    assert any("信息不完整" in explanation for explanation in result.explanations)


def test_business_type_weight_affects_priority_score(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    contract = ticket_factory(
        ticket_id="PRIORITY-CONTRACT",
        ticket_type=TicketType.SEAL_CONTRACT,
        deadline=reference_now + timedelta(days=10),
        sla_status=SLAStatus.NORMAL,
    )
    other = ticket_factory(
        ticket_id="PRIORITY-OTHER",
        ticket_type=TicketType.SEAL_OTHER,
        deadline=reference_now + timedelta(days=10),
        sla_status=SLAStatus.NORMAL,
    )

    service = PriorityService()
    contract_result = service.calculate(contract, now=reference_now)
    other_result = service.calculate(other, now=reference_now)

    assert contract_result.score > other_result.score
    assert any("业务类型" in item for item in contract_result.explanations)


def test_sla_urgency_increases_priority_deterministically(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    normal = ticket_factory(
        ticket_id="PRIORITY-SLA-NORMAL",
        sla_status=SLAStatus.NORMAL,
        sla_deadline=reference_now + timedelta(hours=12),
    )
    warning = ticket_factory(
        ticket_id="PRIORITY-SLA-WARNING",
        sla_status=SLAStatus.WARNING,
        sla_deadline=reference_now + timedelta(hours=4),
    )
    breached = ticket_factory(
        ticket_id="PRIORITY-SLA-BREACHED",
        sla_status=SLAStatus.BREACHED,
        sla_deadline=reference_now - timedelta(minutes=1),
    )

    service = PriorityService()
    normal_result = service.calculate(normal, now=reference_now)
    warning_result = service.calculate(warning, now=reference_now)
    breached_result = service.calculate(breached, now=reference_now)

    assert normal_result.score < warning_result.score < breached_result.score
    assert any("SLA" in item for item in warning_result.explanations)
    assert any("SLA" in item for item in breached_result.explanations)
