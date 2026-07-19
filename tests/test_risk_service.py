from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from enums import CompletenessStatus, RiskLevel, SLAStatus, TicketStatus
from models.ticket import SealTicket
from services.risk_service import RiskService
from services.ticket_service import TicketService


def test_overdue_unfinished_ticket_is_critical_risk(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    ticket = ticket_factory(
        status=TicketStatus.IN_PROGRESS,
        deadline=reference_now - timedelta(hours=3),
        last_updated_at=reference_now - timedelta(hours=1),
    )

    risks = RiskService().detect_ticket_risks(ticket, now=reference_now)
    overdue = next(risk for risk in risks if risk.risk_type == "OVERDUE")

    assert overdue.risk_level is RiskLevel.CRITICAL
    assert "3.0" in overdue.reason


def test_mark_overdue_changes_status_and_records_history(
    session: Session,
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    ticket = ticket_factory(
        ticket_id="OVERDUE-001",
        status=TicketStatus.NEW,
        deadline=reference_now - timedelta(minutes=1),
    )
    session.commit()
    service = TicketService(session)

    changed = service.mark_overdue_tickets(now=reference_now)

    assert [item.ticket_id for item in changed] == [ticket.ticket_id]
    assert service.get_ticket(ticket.ticket_id).status is TicketStatus.OVERDUE  # type: ignore[union-attr]
    history = service.get_status_history(ticket.ticket_id)
    assert [(item.old_status, item.new_status) for item in history] == [
        (TicketStatus.NEW, TicketStatus.OVERDUE)
    ]


def test_in_progress_ticket_older_than_24_hours_is_stale_risk(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    ticket = ticket_factory(
        status=TicketStatus.IN_PROGRESS,
        deadline=reference_now + timedelta(days=5),
        last_updated_at=reference_now - timedelta(hours=25),
    )

    risk_types = {
        risk.risk_type
        for risk in RiskService().detect_ticket_risks(ticket, now=reference_now)
    }

    assert "STALE_IN_PROGRESS" in risk_types


def test_waiting_information_older_than_48_hours_is_risk(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    ticket = ticket_factory(
        status=TicketStatus.WAITING_FOR_INFORMATION,
        deadline=reference_now + timedelta(days=5),
        last_updated_at=reference_now - timedelta(hours=49),
    )

    risk_types = {
        risk.risk_type
        for risk in RiskService().detect_ticket_risks(ticket, now=reference_now)
    }

    assert "WAITING_INFORMATION_TOO_LONG" in risk_types


def test_terminal_ticket_has_no_active_risks(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    ticket = ticket_factory(
        status=TicketStatus.COMPLETED,
        deadline=reference_now - timedelta(days=1),
        last_updated_at=reference_now - timedelta(days=2),
        completed_at=reference_now - timedelta(days=1),
    )

    assert RiskService().detect_ticket_risks(ticket, now=reference_now) == []


def test_normal_sla_does_not_create_sla_risk(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    ticket = ticket_factory(
        sla_status=SLAStatus.NORMAL,
        sla_deadline=reference_now + timedelta(hours=12),
    )

    risk_types = {
        risk.risk_type
        for risk in RiskService().detect_ticket_risks(ticket, now=reference_now)
    }

    assert not {"SLA_WARNING", "SLA_BREACHED"} & risk_types


def test_sla_warning_creates_explainable_risk(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    ticket = ticket_factory(
        sla_status=SLAStatus.WARNING,
        sla_deadline=reference_now + timedelta(hours=5),
    )

    risks = RiskService().detect_ticket_risks(ticket, now=reference_now)
    warning = next(item for item in risks if item.risk_type == "SLA_WARNING")

    assert warning.risk_level is not RiskLevel.LOW
    assert "SLA" in warning.reason


def test_sla_breach_is_critical_risk(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    ticket = ticket_factory(
        sla_status=SLAStatus.BREACHED,
        sla_deadline=reference_now - timedelta(minutes=1),
    )

    risks = RiskService().detect_ticket_risks(ticket, now=reference_now)
    breached = next(item for item in risks if item.risk_type == "SLA_BREACHED")

    assert breached.risk_level is RiskLevel.CRITICAL
    assert "SLA" in breached.reason


def test_incomplete_ticket_has_information_missing_risk(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    ticket = ticket_factory(
        completeness_status=CompletenessStatus.INCOMPLETE,
        missing_fields=["attachment"],
        status=TicketStatus.WAITING_FOR_INFORMATION,
    )

    risks = RiskService().detect_ticket_risks(ticket, now=reference_now)
    missing = next(item for item in risks if item.risk_type == "INFORMATION_MISSING")

    assert "attachment" in missing.reason


def test_unassigned_open_ticket_has_unassigned_risk(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    ticket = ticket_factory(assigned_to=None)

    risks = RiskService().detect_ticket_risks(ticket, now=reference_now)

    assert any(item.risk_type == "UNASSIGNED" for item in risks)
