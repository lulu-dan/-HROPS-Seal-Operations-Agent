from enum import StrEnum


class TicketStatus(StrEnum):
    NEW = "NEW"
    PENDING_REVIEW = "PENDING_REVIEW"
    WAITING_FOR_INFORMATION = "WAITING_FOR_INFORMATION"
    READY_FOR_PROCESSING = "READY_FOR_PROCESSING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    ARCHIVED = "ARCHIVED"
    BLOCKED = "BLOCKED"
    OVERDUE = "OVERDUE"
    CANCELLED = "CANCELLED"


OPEN_TICKET_STATUSES: frozenset[TicketStatus] = frozenset(
    {
        TicketStatus.NEW,
        TicketStatus.PENDING_REVIEW,
        TicketStatus.WAITING_FOR_INFORMATION,
        TicketStatus.READY_FOR_PROCESSING,
        TicketStatus.IN_PROGRESS,
        TicketStatus.BLOCKED,
        TicketStatus.OVERDUE,
    }
)

TERMINAL_TICKET_STATUSES: frozenset[TicketStatus] = frozenset(
    {TicketStatus.COMPLETED, TicketStatus.ARCHIVED, TicketStatus.CANCELLED}
)
