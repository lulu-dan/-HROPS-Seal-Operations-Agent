"""工单数据库访问层，SQLAlchemy 查询只在 Repository 中出现。"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Iterable

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, selectinload

from enums import (
    CompletenessStatus,
    DataQualityStatus,
    Priority,
    SLAStatus,
    TicketStatus,
    TicketType,
)
from enums.ticket_status import OPEN_TICKET_STATUSES
from models.ticket import SealTicket


def _day_bounds(value: date | datetime) -> tuple[datetime, datetime]:
    target = value.date() if isinstance(value, datetime) else value
    return datetime.combine(target, time.min), datetime.combine(target + timedelta(days=1), time.min)


class TicketRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, ticket: SealTicket) -> SealTicket:
        self.session.add(ticket)
        self.session.flush()
        return ticket

    def save(self, ticket: SealTicket) -> SealTicket:
        self.session.add(ticket)
        self.session.flush()
        return ticket

    def get_by_ticket_id(self, ticket_id: str, *, include_history: bool = False) -> SealTicket | None:
        statement = select(SealTicket).where(SealTicket.ticket_id == ticket_id)
        if include_history:
            statement = statement.options(selectinload(SealTicket.status_history))
        return self.session.scalar(statement)

    def list_all(self) -> list[SealTicket]:
        return list(self.session.scalars(select(SealTicket).order_by(SealTicket.submit_time.desc())))

    def get_all(self) -> list[SealTicket]:
        return self.list_all()

    def get(self, ticket_id: str) -> SealTicket | None:
        return self.get_by_ticket_id(ticket_id)

    def get_today_tickets(self, now: datetime | None = None) -> list[SealTicket]:
        start, end = _day_bounds(now or datetime.now())
        statement = (
            select(SealTicket)
            .where(
                SealTicket.submit_time >= start,
                SealTicket.submit_time < end,
                SealTicket.data_quality_status == DataQualityStatus.VALID,
            )
            .order_by(SealTicket.submit_time.desc())
        )
        return list(self.session.scalars(statement))

    def get_open_tickets(self, *, include_quarantined: bool = False) -> list[SealTicket]:
        statement = (
            select(SealTicket)
            .where(SealTicket.status.in_(list(OPEN_TICKET_STATUSES)))
            .order_by(SealTicket.priority_score.desc(), SealTicket.deadline.asc().nullslast())
        )
        if not include_quarantined:
            statement = statement.where(
                SealTicket.data_quality_status == DataQualityStatus.VALID
            )
        return list(self.session.scalars(statement))

    def get_open_ticket_ids(self, *, include_quarantined: bool = False) -> list[str]:
        statement = select(SealTicket.ticket_id).where(
            SealTicket.status.in_(list(OPEN_TICKET_STATUSES))
        )
        if not include_quarantined:
            statement = statement.where(
                SealTicket.data_quality_status == DataQualityStatus.VALID
            )
        return list(self.session.scalars(statement.order_by(SealTicket.ticket_id.asc())))

    def list_archived(self) -> list[SealTicket]:
        statement = (
            select(SealTicket)
            .where(SealTicket.status == TicketStatus.ARCHIVED)
            .order_by(SealTicket.last_updated_at.desc())
        )
        return list(self.session.scalars(statement))

    def get_completed_today(self, now: datetime | None = None) -> list[SealTicket]:
        start, end = _day_bounds(now or datetime.now())
        statement = select(SealTicket).where(
            SealTicket.completed_at >= start,
            SealTicket.completed_at < end,
            SealTicket.data_quality_status == DataQualityStatus.VALID,
        )
        return list(self.session.scalars(statement))

    def search(
        self,
        *,
        ticket_type: TicketType | str | None = None,
        status: TicketStatus | str | None = None,
        statuses: Iterable[TicketStatus | str] | None = None,
        priority: Priority | str | None = None,
        applicant: str | None = None,
        assigned_to: str | None = None,
        completeness_status: CompletenessStatus | str | None = None,
        sla_status: SLAStatus | str | None = None,
        date_from: date | datetime | None = None,
        date_to: date | datetime | None = None,
        exclude_statuses: Iterable[TicketStatus | str] | None = None,
        include_quarantined: bool = False,
    ) -> list[SealTicket]:
        statement: Select[tuple[SealTicket]] = select(SealTicket)
        if not include_quarantined:
            statement = statement.where(
                SealTicket.data_quality_status == DataQualityStatus.VALID
            )
        if ticket_type is not None:
            statement = statement.where(SealTicket.ticket_type == TicketType(ticket_type))
        if status is not None:
            statement = statement.where(SealTicket.status == TicketStatus(status))
        if statuses is not None:
            status_values = [TicketStatus(item) for item in statuses]
            if status_values:
                statement = statement.where(SealTicket.status.in_(status_values))
        if priority is not None:
            statement = statement.where(SealTicket.priority == Priority(priority))
        if applicant:
            escaped = applicant.replace("%", r"\%").replace("_", r"\_")
            statement = statement.where(SealTicket.applicant.ilike(f"%{escaped}%", escape="\\"))
        if assigned_to:
            escaped = assigned_to.replace("%", r"\%").replace("_", r"\_")
            statement = statement.where(SealTicket.assigned_to.ilike(f"%{escaped}%", escape="\\"))
        if completeness_status is not None:
            statement = statement.where(
                SealTicket.completeness_status == CompletenessStatus(completeness_status)
            )
        if sla_status is not None:
            statement = statement.where(SealTicket.sla_status == SLAStatus(sla_status))
        if date_from is not None:
            start, _ = _day_bounds(date_from)
            statement = statement.where(SealTicket.submit_time >= start)
        if date_to is not None:
            _, end = _day_bounds(date_to)
            statement = statement.where(SealTicket.submit_time < end)
        if exclude_statuses is not None:
            excluded = [TicketStatus(item) for item in exclude_statuses]
            if excluded:
                statement = statement.where(SealTicket.status.not_in(excluded))
        statement = statement.order_by(
            SealTicket.priority_score.desc(),
            SealTicket.deadline.asc().nullslast(),
            SealTicket.submit_time.asc(),
        )
        return list(self.session.scalars(statement))

    def get_open_by_assignee(
        self,
        *,
        assigned_to: str | None = None,
        unassigned_only: bool = False,
    ) -> list[SealTicket]:
        """返回负责人工作量所需的开放工单，查询条件集中在 Repository。"""

        statement: Select[tuple[SealTicket]] = select(SealTicket).where(
            SealTicket.status.in_(list(OPEN_TICKET_STATUSES)),
            SealTicket.data_quality_status == DataQualityStatus.VALID,
        )
        if unassigned_only:
            statement = statement.where(
                or_(SealTicket.assigned_to.is_(None), func.trim(SealTicket.assigned_to) == "")
            )
        elif assigned_to:
            escaped = assigned_to.replace("%", r"\%").replace("_", r"\_")
            statement = statement.where(
                SealTicket.assigned_to.ilike(f"%{escaped}%", escape="\\")
            )
        statement = statement.order_by(
            SealTicket.priority_score.desc(),
            SealTicket.sla_deadline.asc().nullslast(),
            SealTicket.deadline.asc().nullslast(),
        )
        return list(self.session.scalars(statement))

    def get_stale_tickets(self, *, hours: int = 24, now: datetime | None = None) -> list[SealTicket]:
        cutoff = (now or datetime.now()) - timedelta(hours=hours)
        statement = (
            select(SealTicket)
            .where(
                SealTicket.status.in_(list(OPEN_TICKET_STATUSES)),
                SealTicket.data_quality_status == DataQualityStatus.VALID,
                SealTicket.last_updated_at < cutoff,
            )
            .order_by(SealTicket.last_updated_at.asc())
        )
        return list(self.session.scalars(statement))

    def get_due_before(self, deadline: datetime) -> list[SealTicket]:
        statement = (
            select(SealTicket)
            .where(
                SealTicket.status.in_(list(OPEN_TICKET_STATUSES)),
                SealTicket.data_quality_status == DataQualityStatus.VALID,
                SealTicket.deadline.is_not(None),
                SealTicket.deadline <= deadline,
            )
            .order_by(SealTicket.deadline.asc())
        )
        return list(self.session.scalars(statement))

    def count(self) -> int:
        return int(self.session.scalar(select(func.count()).select_from(SealTicket)) or 0)

    def next_ticket_id(self, prefix: str = "TICKET") -> str:
        ids = self.session.scalars(
            select(SealTicket.ticket_id).where(SealTicket.ticket_id.like(f"{prefix}-%"))
        )
        numbers: list[int] = []
        for ticket_id in ids:
            suffix = ticket_id.rsplit("-", maxsplit=1)[-1]
            if suffix.isdigit():
                numbers.append(int(suffix))
        return f"{prefix}-{(max(numbers, default=0) + 1):03d}"

    def exists(self, ticket_id: str) -> bool:
        return bool(
            self.session.scalar(
                select(func.count()).select_from(SealTicket).where(SealTicket.ticket_id == ticket_id)
            )
        )

    def get_by_idempotency_key(self, idempotency_key: str) -> SealTicket | None:
        return self.session.scalar(
            select(SealTicket).where(SealTicket.idempotency_key == idempotency_key)
        )

    def list_quarantined(self) -> list[SealTicket]:
        return list(
            self.session.scalars(
                select(SealTicket)
                .where(SealTicket.data_quality_status == DataQualityStatus.QUARANTINED)
                .order_by(SealTicket.last_updated_at.desc())
            )
        )

    def count_quarantined(self) -> int:
        return int(
            self.session.scalar(
                select(func.count()).select_from(SealTicket).where(
                    SealTicket.data_quality_status == DataQualityStatus.QUARANTINED
                )
            )
            or 0
        )

    def find_text(self, keyword: str) -> list[SealTicket]:
        escaped = keyword.replace("%", r"\%").replace("_", r"\_")
        pattern = f"%{escaped}%"
        statement = select(SealTicket).where(
            SealTicket.data_quality_status == DataQualityStatus.VALID,
            or_(
                SealTicket.title.ilike(pattern, escape="\\"),
                SealTicket.description.ilike(pattern, escape="\\"),
                SealTicket.notes.ilike(pattern, escape="\\"),
            )
        )
        return list(self.session.scalars(statement.order_by(SealTicket.submit_time.desc())))
