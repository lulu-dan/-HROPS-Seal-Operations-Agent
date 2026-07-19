from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from data.sample_data.seed import seed_sample_data
from enums import Priority, TicketStatus, TicketType
from models.ticket import SealTicket
from repositories.ticket_repository import TicketRepository


def test_get_open_tickets_excludes_all_terminal_statuses(
    session: Session,
    ticket_factory: Callable[..., SealTicket],
) -> None:
    open_ticket = ticket_factory(ticket_id="OPEN-001", status=TicketStatus.IN_PROGRESS)
    ticket_factory(ticket_id="DONE-001", status=TicketStatus.COMPLETED)
    ticket_factory(ticket_id="ARCHIVED-001", status=TicketStatus.ARCHIVED)
    ticket_factory(ticket_id="CANCELLED-001", status=TicketStatus.CANCELLED)

    result = TicketRepository(session).get_open_tickets()

    assert [ticket.ticket_id for ticket in result] == [open_ticket.ticket_id]


def test_today_query_uses_fixed_day_boundaries(
    session: Session,
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    today = ticket_factory(ticket_id="TODAY-001", submit_time=reference_now.replace(hour=8))
    ticket_factory(
        ticket_id="YESTERDAY-001",
        submit_time=reference_now.replace(hour=23) - timedelta(days=1),
    )

    result = TicketRepository(session).get_today_tickets(reference_now)

    assert [ticket.ticket_id for ticket in result] == [today.ticket_id]


def test_search_combines_type_priority_applicant_and_open_filter(
    session: Session,
    ticket_factory: Callable[..., SealTicket],
) -> None:
    expected = ticket_factory(
        ticket_id="SEARCH-001",
        ticket_type=TicketType.SEAL_CONTRACT,
        priority=Priority.P1,
        applicant="Alex Chen",
        status=TicketStatus.NEW,
    )
    ticket_factory(
        ticket_id="SEARCH-002",
        ticket_type=TicketType.SEAL_CONTRACT,
        priority=Priority.P1,
        applicant="Alex Chen",
        status=TicketStatus.COMPLETED,
    )
    ticket_factory(
        ticket_id="SEARCH-003",
        ticket_type=TicketType.SEAL_CERTIFICATE,
        priority=Priority.P1,
        applicant="Alex Chen",
    )

    result = TicketRepository(session).search(
        ticket_type=TicketType.SEAL_CONTRACT,
        priority=Priority.P1,
        applicant="alex",
        exclude_statuses=[
            TicketStatus.COMPLETED,
            TicketStatus.ARCHIVED,
            TicketStatus.CANCELLED,
        ],
    )

    assert [ticket.ticket_id for ticket in result] == [expected.ticket_id]


def test_stale_repository_query_respects_threshold_and_open_status(
    session: Session,
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    stale = ticket_factory(
        ticket_id="STALE-001",
        last_updated_at=reference_now - timedelta(hours=25),
    )
    ticket_factory(
        ticket_id="FRESH-001",
        last_updated_at=reference_now - timedelta(hours=23),
    )
    ticket_factory(
        ticket_id="STALE-DONE",
        status=TicketStatus.COMPLETED,
        last_updated_at=reference_now - timedelta(hours=30),
    )

    result = TicketRepository(session).get_stale_tickets(hours=24, now=reference_now)

    assert [ticket.ticket_id for ticket in result] == [stale.ticket_id]


def test_thirty_sample_tickets_are_seeded_idempotently(
    session: Session,
    reference_now: datetime,
) -> None:
    first_created = seed_sample_data(session, reference_time=reference_now)
    second_created = seed_sample_data(session, reference_time=reference_now)

    assert first_created == 30
    assert second_created == 0
    assert TicketRepository(session).count() == 30
    assert {
        ticket.ticket_type for ticket in TicketRepository(session).list_all()
    } == set(TicketType)
