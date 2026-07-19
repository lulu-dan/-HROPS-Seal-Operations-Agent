from __future__ import annotations

import pytest

from enums import TicketStatus
from services.state_machine import InvalidStatusTransition, StateMachine


@pytest.mark.parametrize(
    ("old_status", "new_status"),
    [
        (TicketStatus.NEW, TicketStatus.PENDING_REVIEW),
        (TicketStatus.PENDING_REVIEW, TicketStatus.READY_FOR_PROCESSING),
        (TicketStatus.READY_FOR_PROCESSING, TicketStatus.IN_PROGRESS),
        (TicketStatus.IN_PROGRESS, TicketStatus.COMPLETED),
        (TicketStatus.COMPLETED, TicketStatus.ARCHIVED),
        (TicketStatus.PENDING_REVIEW, TicketStatus.WAITING_FOR_INFORMATION),
        (TicketStatus.WAITING_FOR_INFORMATION, TicketStatus.READY_FOR_PROCESSING),
        (TicketStatus.READY_FOR_PROCESSING, TicketStatus.BLOCKED),
        (TicketStatus.BLOCKED, TicketStatus.READY_FOR_PROCESSING),
    ],
)
def test_required_legal_transitions_are_allowed(
    old_status: TicketStatus,
    new_status: TicketStatus,
) -> None:
    state_machine = StateMachine()

    state_machine.validate_transition(old_status, new_status)

    assert state_machine.can_transition(old_status, new_status)


def test_completed_ticket_cannot_return_to_new() -> None:
    state_machine = StateMachine()

    with pytest.raises(InvalidStatusTransition) as exc_info:
        state_machine.validate_transition(TicketStatus.COMPLETED, TicketStatus.NEW)

    assert exc_info.value.old_status is TicketStatus.COMPLETED
    assert exc_info.value.new_status is TicketStatus.NEW


@pytest.mark.parametrize(
    "terminal_status",
    [TicketStatus.ARCHIVED],
)
def test_archived_ticket_has_no_outgoing_transition(terminal_status: TicketStatus) -> None:
    assert StateMachine().allowed_transitions(terminal_status) == frozenset()
