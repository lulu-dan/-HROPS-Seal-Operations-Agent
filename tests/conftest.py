from __future__ import annotations

from collections.abc import Callable, Generator
from datetime import datetime, timedelta

import pytest
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

import models  # noqa: F401  # 注册全部 SQLAlchemy 映射
from database.db import Base, create_engine_for_url, create_session_factory
from enums import (
    CompletenessStatus,
    Priority,
    RiskLevel,
    SLAStatus,
    TicketStatus,
    TicketType,
)
from models.ticket import SealTicket


REFERENCE_NOW = datetime(2026, 7, 13, 12, 0, 0)


@pytest.fixture
def reference_now() -> datetime:
    """固定业务时间，确保规则测试不会随运行日期漂移。"""

    return REFERENCE_NOW


@pytest.fixture
def engine() -> Generator[Engine, None, None]:
    database_engine = create_engine_for_url("sqlite:///:memory:")
    Base.metadata.create_all(database_engine)
    try:
        yield database_engine
    finally:
        Base.metadata.drop_all(database_engine)
        database_engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Generator[Session, None, None]:
    session_factory = create_session_factory(engine)
    database_session = session_factory()
    try:
        yield database_session
    finally:
        database_session.rollback()
        database_session.close()


@pytest.fixture
def ticket_factory(
    session: Session,
    reference_now: datetime,
) -> Callable[..., SealTicket]:
    counter = 0

    def create_ticket(**overrides: object) -> SealTicket:
        nonlocal counter
        counter += 1
        defaults: dict[str, object] = {
            "ticket_id": f"TEST-{counter:03d}",
            "title": f"虚构测试工单 {counter}",
            "description": "仅用于自动化测试的完全虚构数据。",
            "ticket_type": TicketType.SEAL_CONTRACT,
            "applicant": "Alex Chen",
            "employee_id": f"DEMO-{counter:04d}",
            "business_reason": "虚构合同材料用印申请",
            "attachment": f"demo-contract-{counter:04d}.pdf",
            "certificate_type": None,
            "change_description": None,
            "submit_time": reference_now - timedelta(hours=2),
            "deadline": reference_now + timedelta(days=7),
            "sla_hours": 48.0,
            "sla_deadline": reference_now + timedelta(hours=48),
            "sla_status": SLAStatus.NORMAL,
            "assigned_to": "Robin Ops",
            "status": TicketStatus.NEW,
            "priority": Priority.P3,
            "priority_score": 0.0,
            "completeness_status": CompletenessStatus.COMPLETE,
            "missing_fields": [],
            "risk_level": RiskLevel.LOW,
            "last_updated_at": reference_now - timedelta(hours=2),
            "completed_at": None,
            "notes": "pytest fixture",
        }
        defaults.update(overrides)
        ticket = SealTicket(**defaults)
        session.add(ticket)
        session.flush()
        return ticket

    return create_ticket
