from __future__ import annotations

from datetime import datetime

from enums import TicketStatus
from models.ticket import SealTicket
from repositories.status_history_repository import StatusHistoryRepository


class InvalidStatusTransition(ValueError):
    def __init__(self, old_status: TicketStatus, new_status: TicketStatus) -> None:
        super().__init__(f"非法状态流转：{old_status.value} -> {new_status.value}")
        self.old_status = old_status
        self.new_status = new_status


class StateMachine:
    """唯一的状态流转规则来源，UI、Tool 和 Repository 均不得复制这些判断。"""

    TRANSITIONS: dict[TicketStatus, frozenset[TicketStatus]] = {
        TicketStatus.NEW: frozenset(
            {
                TicketStatus.PENDING_REVIEW,
                TicketStatus.WAITING_FOR_INFORMATION,
                TicketStatus.CANCELLED,
                TicketStatus.OVERDUE,
            }
        ),
        TicketStatus.PENDING_REVIEW: frozenset(
            {
                TicketStatus.WAITING_FOR_INFORMATION,
                TicketStatus.READY_FOR_PROCESSING,
                TicketStatus.CANCELLED,
                TicketStatus.OVERDUE,
            }
        ),
        TicketStatus.WAITING_FOR_INFORMATION: frozenset(
            {TicketStatus.READY_FOR_PROCESSING, TicketStatus.CANCELLED, TicketStatus.OVERDUE}
        ),
        TicketStatus.READY_FOR_PROCESSING: frozenset(
            {
                TicketStatus.IN_PROGRESS,
                TicketStatus.BLOCKED,
                TicketStatus.CANCELLED,
                TicketStatus.OVERDUE,
            }
        ),
        TicketStatus.IN_PROGRESS: frozenset(
            {
                TicketStatus.COMPLETED,
                TicketStatus.BLOCKED,
                TicketStatus.CANCELLED,
                TicketStatus.OVERDUE,
            }
        ),
        TicketStatus.BLOCKED: frozenset(
            {TicketStatus.READY_FOR_PROCESSING, TicketStatus.CANCELLED, TicketStatus.OVERDUE}
        ),
        # OVERDUE 是可继续推进的业务状态，不是终态。
        TicketStatus.OVERDUE: frozenset(
            {TicketStatus.IN_PROGRESS, TicketStatus.COMPLETED, TicketStatus.CANCELLED}
        ),
        TicketStatus.COMPLETED: frozenset({TicketStatus.ARCHIVED}),
        TicketStatus.ARCHIVED: frozenset(),
        TicketStatus.CANCELLED: frozenset({TicketStatus.ARCHIVED}),
    }

    def allowed_transitions(self, current_status: TicketStatus | str) -> frozenset[TicketStatus]:
        return self.TRANSITIONS[TicketStatus(current_status)]

    def can_transition(self, old_status: TicketStatus | str, new_status: TicketStatus | str) -> bool:
        old, new = TicketStatus(old_status), TicketStatus(new_status)
        return new in self.allowed_transitions(old)

    def is_valid_transition(
        self, old_status: TicketStatus | str, new_status: TicketStatus | str
    ) -> bool:
        return self.can_transition(old_status, new_status)

    def validate_transition(
        self,
        old_status: TicketStatus | str | None = None,
        new_status: TicketStatus | str | None = None,
        *,
        current_status: TicketStatus | str | None = None,
    ) -> None:
        source = current_status if current_status is not None else old_status
        if source is None or new_status is None:
            raise TypeError("必须同时提供当前状态和目标状态")
        old, new = TicketStatus(source), TicketStatus(new_status)
        if not self.can_transition(old, new):
            raise InvalidStatusTransition(old, new)

    def transition(
        self,
        ticket: SealTicket,
        new_status: TicketStatus | str,
        history_repository: StatusHistoryRepository,
        *,
        note: str | None = None,
        changed_at: datetime | None = None,
    ) -> SealTicket:
        target = TicketStatus(new_status)
        self.validate_transition(ticket.status, target)
        old_status = ticket.status
        changed = changed_at or datetime.now().replace(microsecond=0)
        ticket.status = target
        ticket.last_updated_at = changed
        if target is TicketStatus.COMPLETED:
            ticket.completed_at = changed
        history_repository.add_transition(
            ticket_id=ticket.ticket_id,
            old_status=old_status,
            new_status=target,
            note=note,
            changed_at=changed,
        )
        return ticket


TicketStateMachine = StateMachine
