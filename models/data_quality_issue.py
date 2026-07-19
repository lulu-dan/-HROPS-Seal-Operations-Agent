"""异常工单的数据质量问题记录。"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.db import Base
from models.ticket import local_now

if TYPE_CHECKING:
    from models.ticket import SealTicket


class DataQualityIssue(Base):
    __tablename__ = "data_quality_issues"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("seal_tickets.ticket_id", ondelete="CASCADE"), nullable=False, index=True
    )
    issue_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="HIGH")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="OPEN", index=True)
    first_detected_at: Mapped[datetime] = mapped_column(
        DateTime, default=local_now, nullable=False
    )
    last_detected_at: Mapped[datetime] = mapped_column(
        DateTime, default=local_now, nullable=False
    )
    occurrence_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    ticket: Mapped[SealTicket] = relationship(back_populates="data_quality_issues")

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "ticket_id": self.ticket_id,
            "issue_code": self.issue_code,
            "severity": self.severity,
            "message": self.message,
            "status": self.status,
            "first_detected_at": self.first_detected_at.isoformat(),
            "last_detected_at": self.last_detected_at.isoformat(),
            "occurrence_count": self.occurrence_count,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
        }

