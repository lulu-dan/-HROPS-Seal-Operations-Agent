from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from enums import TicketStatus
from models.status_history import TicketStatusHistory


class StatusHistoryRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add_transition(
        self,
        *,
        ticket_id: str,
        old_status: TicketStatus | None,
        new_status: TicketStatus,
        note: str | None = None,
        changed_at: datetime | None = None,
    ) -> TicketStatusHistory:
        history = TicketStatusHistory(
            ticket_id=ticket_id,
            old_status=old_status,
            new_status=new_status,
            note=note,
            changed_at=changed_at or datetime.now().replace(microsecond=0),
        )
        self.session.add(history)
        self.session.flush()
        return history

    def list_for_ticket(self, ticket_id: str) -> list[TicketStatusHistory]:
        statement = (
            select(TicketStatusHistory)
            .where(TicketStatusHistory.ticket_id == ticket_id)
            .order_by(TicketStatusHistory.changed_at.asc(), TicketStatusHistory.id.asc())
        )
        return list(self.session.scalars(statement))
