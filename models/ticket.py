from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, Enum as SAEnum, Float, Index, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.db import Base
from enums import (
    CompletenessStatus,
    DataQualityStatus,
    Priority,
    RiskLevel,
    SLAStatus,
    TicketStatus,
    TicketType,
)

if TYPE_CHECKING:
    from models.data_quality_issue import DataQualityIssue
    from models.status_history import TicketStatusHistory


def local_now() -> datetime:
    """SQLite 中统一保存不带时区的本地业务时间。"""

    return datetime.now().replace(microsecond=0)


class SealTicket(Base):
    __tablename__ = "seal_tickets"
    __table_args__ = (
        Index("ix_seal_tickets_status_deadline", "status", "deadline"),
        Index("ix_seal_tickets_type_submit_time", "ticket_type", "submit_time"),
    )

    ticket_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    ticket_type: Mapped[TicketType | None] = mapped_column(
        SAEnum(TicketType, native_enum=False, length=32), nullable=True, index=True
    )
    applicant: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    employee_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    business_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 当前项目只保存虚构附件引用/文件名，不保存真实文件或二进制内容。
    attachment: Mapped[str | None] = mapped_column(Text, nullable=True)
    certificate_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    change_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    assigned_to: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    submit_time: Mapped[datetime] = mapped_column(DateTime, default=local_now, nullable=False, index=True)
    deadline: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    sla_hours: Mapped[float] = mapped_column(Float, default=72.0, nullable=False)
    sla_deadline: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    sla_status: Mapped[SLAStatus] = mapped_column(
        SAEnum(SLAStatus, native_enum=False, length=16),
        default=SLAStatus.NORMAL,
        nullable=False,
        index=True,
    )
    status: Mapped[TicketStatus] = mapped_column(
        SAEnum(TicketStatus, native_enum=False, length=40), default=TicketStatus.NEW, nullable=False, index=True
    )
    priority: Mapped[Priority] = mapped_column(
        SAEnum(Priority, native_enum=False, length=8), default=Priority.P3, nullable=False, index=True
    )
    priority_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    completeness_status: Mapped[CompletenessStatus] = mapped_column(
        SAEnum(CompletenessStatus, native_enum=False, length=20),
        default=CompletenessStatus.INCOMPLETE,
        nullable=False,
    )
    missing_fields: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    risk_level: Mapped[RiskLevel] = mapped_column(
        SAEnum(RiskLevel, native_enum=False, length=16), default=RiskLevel.LOW, nullable=False, index=True
    )
    last_updated_at: Mapped[datetime] = mapped_column(DateTime, default=local_now, nullable=False, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(
        String(128), nullable=True, unique=True, index=True
    )
    data_quality_status: Mapped[DataQualityStatus] = mapped_column(
        SAEnum(DataQualityStatus, native_enum=False, length=16),
        default=DataQualityStatus.VALID,
        nullable=False,
        index=True,
    )

    __mapper_args__ = {"version_id_col": version}

    status_history: Mapped[list[TicketStatusHistory]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
        order_by="(TicketStatusHistory.changed_at, TicketStatusHistory.id)",
    )
    data_quality_issues: Mapped[list[DataQualityIssue]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
        order_by="(DataQualityIssue.first_detected_at, DataQualityIssue.id)",
    )

    def as_dict(self) -> dict[str, Any]:
        """供 Tool/UI 使用的 JSON 安全视图，不暴露 ORM 内部状态。"""

        return {
            "ticket_id": self.ticket_id,
            "title": self.title,
            "description": self.description,
            "ticket_type": self.ticket_type.value if self.ticket_type else None,
            "applicant": self.applicant,
            "employee_id": self.employee_id,
            "business_reason": self.business_reason,
            "attachment": self.attachment,
            "certificate_type": self.certificate_type,
            "change_description": self.change_description,
            "assigned_to": self.assigned_to,
            "submit_time": self.submit_time.isoformat() if self.submit_time else None,
            "deadline": self.deadline.isoformat() if self.deadline else None,
            "sla_hours": self.sla_hours,
            "sla_deadline": self.sla_deadline.isoformat() if self.sla_deadline else None,
            "sla_status": self.sla_status.value,
            "status": self.status.value,
            "priority": self.priority.value,
            "priority_score": self.priority_score,
            "completeness_status": self.completeness_status.value,
            "missing_fields": list(self.missing_fields or []),
            "risk_level": self.risk_level.value,
            "last_updated_at": self.last_updated_at.isoformat() if self.last_updated_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "notes": self.notes,
            "version": self.version,
            "data_quality_status": self.data_quality_status.value,
        }

    def __repr__(self) -> str:
        return f"SealTicket(ticket_id={self.ticket_id!r}, status={self.status.value!r})"
