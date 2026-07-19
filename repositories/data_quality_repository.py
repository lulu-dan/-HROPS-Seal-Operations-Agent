from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models.data_quality_issue import DataQualityIssue


class DataQualityIssueRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def record(
        self,
        *,
        ticket_id: str,
        issue_code: str,
        severity: str,
        message: str,
        detected_at: datetime,
    ) -> DataQualityIssue:
        existing = self.session.scalar(
            select(DataQualityIssue).where(
                DataQualityIssue.ticket_id == ticket_id,
                DataQualityIssue.issue_code == issue_code,
                DataQualityIssue.status == "OPEN",
            )
        )
        if existing is not None:
            existing.last_detected_at = detected_at
            existing.occurrence_count += 1
            existing.message = message
            existing.severity = severity
            self.session.flush()
            return existing

        issue = DataQualityIssue(
            ticket_id=ticket_id,
            issue_code=issue_code,
            severity=severity,
            message=message,
            status="OPEN",
            first_detected_at=detected_at,
            last_detected_at=detected_at,
        )
        self.session.add(issue)
        self.session.flush()
        return issue

    def resolve_open_for_ticket(self, ticket_id: str, *, resolved_at: datetime) -> int:
        issues = list(
            self.session.scalars(
                select(DataQualityIssue).where(
                    DataQualityIssue.ticket_id == ticket_id,
                    DataQualityIssue.status == "OPEN",
                )
            )
        )
        for issue in issues:
            issue.status = "RESOLVED"
            issue.resolved_at = resolved_at
        if issues:
            self.session.flush()
        return len(issues)

    def list_open(self, ticket_id: str | None = None) -> list[DataQualityIssue]:
        statement = select(DataQualityIssue).where(DataQualityIssue.status == "OPEN")
        if ticket_id is not None:
            statement = statement.where(DataQualityIssue.ticket_id == ticket_id)
        return list(
            self.session.scalars(
                statement.order_by(
                    DataQualityIssue.last_detected_at.desc(), DataQualityIssue.id.desc()
                )
            )
        )

    def count_affected_tickets(self) -> int:
        return int(
            self.session.scalar(
                select(func.count(func.distinct(DataQualityIssue.ticket_id))).where(
                    DataQualityIssue.status == "OPEN"
                )
            )
            or 0
        )

