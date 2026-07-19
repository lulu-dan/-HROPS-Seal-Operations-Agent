from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, Enum as SAEnum, ForeignKey, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.db import Base
from enums import TicketStatus
from models.ticket import local_now

if TYPE_CHECKING:
    from models.ticket import SealTicket


class TicketStatusHistory(Base):
    __tablename__ = "ticket_status_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("seal_tickets.ticket_id", ondelete="CASCADE"), nullable=False, index=True
    )
    old_status: Mapped[TicketStatus | None] = mapped_column(
        SAEnum(TicketStatus, native_enum=False, length=40), nullable=True
    )
    new_status: Mapped[TicketStatus] = mapped_column(
        SAEnum(TicketStatus, native_enum=False, length=40), nullable=False
    )
    changed_at: Mapped[datetime] = mapped_column(DateTime, default=local_now, nullable=False, index=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    ticket: Mapped[SealTicket] = relationship(back_populates="status_history")

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "ticket_id": self.ticket_id,
            "old_status": self.old_status.value if self.old_status else None,
            "new_status": self.new_status.value,
            "changed_at": self.changed_at.isoformat(),
            "note": self.note,
        }
