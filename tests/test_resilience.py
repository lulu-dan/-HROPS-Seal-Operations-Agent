from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from agent.tool_registry import EmptyArgs, ToolRegistry
from database.db import create_session_factory
from enums import DataQualityStatus, TicketStatus, TicketType
from models.agent_models import TicketCreate
from repositories.ticket_repository import TicketRepository
from services.errors import ConflictError, DataIntegrityError
from services.priority_service import PriorityService
from services.ticket_service import TicketService


def _valid_payload(
    reference_now: datetime,
    *,
    ticket_id: str | None = None,
    idempotency_key: str | None = None,
    title: str = "虚构韧性测试工单",
) -> TicketCreate:
    return TicketCreate(
        ticket_id=ticket_id,
        title=title,
        description="仅用于异常兜底自动化测试。",
        ticket_type=TicketType.SEAL_CONTRACT,
        applicant="Alex Chen",
        employee_id="RES-001",
        business_reason="虚构数据质量验收",
        attachment="resilience-demo.pdf",
        submit_time=reference_now,
        deadline=reference_now + timedelta(days=30),
        idempotency_key=idempotency_key,
    )


def test_cross_field_time_and_length_boundaries_are_rejected(
    reference_now: datetime,
) -> None:
    with pytest.raises(ValidationError, match="业务截止时间不能早于提交时间"):
        TicketCreate(
            title="时间异常",
            submit_time=reference_now,
            deadline=reference_now - timedelta(seconds=1),
        )

    with pytest.raises(ValidationError, match="at most 200 characters"):
        TicketCreate(title="x" * 201, submit_time=reference_now)


def test_create_is_idempotent_and_conflicting_reuse_is_rejected(
    session: Session,
    reference_now: datetime,
) -> None:
    service = TicketService(session)
    payload = _valid_payload(reference_now, idempotency_key="request-001")

    first = service.create_ticket(payload)
    replay = service.create_ticket(payload)

    assert replay.ticket_id == first.ticket_id
    assert TicketRepository(session).count() == 1
    assert len(service.get_status_history(first.ticket_id)) == 1

    conflicting = _valid_payload(
        reference_now,
        idempotency_key="request-001",
        title="另一份不同请求",
    )
    with pytest.raises(ConflictError, match="幂等键"):
        service.create_ticket(conflicting)


def test_expected_version_rejects_stale_status_update(
    session: Session,
    reference_now: datetime,
) -> None:
    service = TicketService(session)
    ticket = service.create_ticket(
        _valid_payload(reference_now, ticket_id="TICKET-LOCK-001")
    )
    original_version = ticket.version

    updated = service.update_ticket_status(
        ticket.ticket_id,
        TicketStatus.PENDING_REVIEW,
        expected_version=original_version,
    )
    assert updated.version > original_version

    with pytest.raises(ConflictError, match="刷新后重试"):
        service.update_ticket_status(
            ticket.ticket_id,
            TicketStatus.READY_FOR_PROCESSING,
            expected_version=original_version,
        )


def test_sqlalchemy_version_column_detects_concurrent_writes(
    session: Session,
    reference_now: datetime,
) -> None:
    ticket = TicketService(session).create_ticket(
        _valid_payload(reference_now, ticket_id="TICKET-LOCK-002")
    )
    session_factory = create_session_factory(session.get_bind())
    first_session = session_factory()
    second_session = session_factory()
    try:
        first = TicketRepository(first_session).get(ticket.ticket_id)
        second = TicketRepository(second_session).get(ticket.ticket_id)
        assert first is not None and second is not None

        first.notes = "first writer"
        first_session.commit()
        second.notes = "stale second writer"
        with pytest.raises(StaleDataError):
            second_session.commit()
        second_session.rollback()
    finally:
        first_session.close()
        second_session.close()


def test_snapshot_quarantines_bad_ticket_but_continues_healthy_ticket(
    session: Session,
    ticket_factory,
    reference_now: datetime,
) -> None:
    bad = ticket_factory(
        ticket_id="BAD-001",
        submit_time=reference_now,
        deadline=reference_now - timedelta(seconds=1),
        last_updated_at=reference_now,
    )
    healthy = ticket_factory(
        ticket_id="GOOD-001",
        submit_time=reference_now - timedelta(hours=1),
        deadline=reference_now + timedelta(days=2),
        last_updated_at=reference_now,
    )

    service = TicketService(session)
    refreshed = service.refresh_open_snapshot(now=reference_now)

    assert [ticket.ticket_id for ticket in refreshed] == [healthy.ticket_id]
    assert service.get_ticket(bad.ticket_id).data_quality_status is DataQualityStatus.QUARANTINED  # type: ignore[union-attr]
    issues = service.get_data_quality_issues(bad.ticket_id)
    assert [issue.issue_code for issue in issues] == ["DEADLINE_BEFORE_SUBMIT"]

    with pytest.raises(DataIntegrityError, match="被隔离"):
        service.update_ticket_status(bad.ticket_id, TicketStatus.PENDING_REVIEW)


def test_fixed_quarantined_ticket_returns_to_operational_queue(
    session: Session,
    ticket_factory,
    reference_now: datetime,
) -> None:
    ticket = ticket_factory(
        ticket_id="REPAIR-001",
        submit_time=reference_now,
        deadline=reference_now - timedelta(seconds=1),
        last_updated_at=reference_now,
    )
    service = TicketService(session)
    service.refresh_open_snapshot(now=reference_now)
    assert ticket.data_quality_status is DataQualityStatus.QUARANTINED

    ticket.deadline = reference_now + timedelta(days=1)
    session.commit()
    refreshed = service.refresh_open_snapshot(now=reference_now)

    assert ticket.data_quality_status is DataQualityStatus.VALID
    assert ticket.ticket_id in {item.ticket_id for item in refreshed}
    assert service.get_data_quality_issues(ticket.ticket_id) == []


def test_tool_hides_unexpected_internal_error() -> None:
    registry = ToolRegistry()

    def explode() -> None:
        raise RuntimeError("secret database path and credential")

    registry.register(
        name="explode",
        description="test",
        args_model=EmptyArgs,
        handler=explode,
    )
    result = registry.execute("explode", {})

    assert result.success is False
    assert result.error_code == "INTERNAL_ERROR"
    assert result.trace_id
    assert "secret" not in (result.error or "")


def test_priority_rule_file_is_validated_at_startup(tmp_path) -> None:
    invalid = {
        "overdue": 100,
        "deadline_within_1_day": 50,
        "deadline_within_2_days": 30,
        "deadline_within_7_days": 10,
        "sla_breached": 60,
        "sla_warning": 25,
        "waiting_at_least_3_days": 20,
        "waiting_at_least_1_day": 5,
        "risk_high": 20,
        "risk_critical": 35,
        "status_blocked": 20,
        "high_priority_not_started": 10,
        "business_type_weights": {"SEAL_CONTRACT": 15},
        "thresholds": {"P0": 80, "P1": 50, "P2": 20, "P3": 0},
    }
    path = tmp_path / "invalid_priority_rules.json"
    path.write_text(json.dumps(invalid), encoding="utf-8")

    with pytest.raises(ValidationError, match="全部 TicketType"):
        PriorityService(path)
