from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

import pytest

from enums import SLAStatus, TicketType
from models.ticket import SealTicket
from services.sla_service import SLAService


@pytest.mark.parametrize(
    ("ticket_type", "expected_hours"),
    [
        (TicketType.SEAL_CONTRACT, 48.0),
        (TicketType.SEAL_CERTIFICATE, 24.0),
        (TicketType.SEAL_CHANGE, 36.0),
        (TicketType.SEAL_AGREEMENT, 48.0),
        (TicketType.SEAL_OTHER, 72.0),
    ],
)
def test_v11_fictional_sla_defaults_are_explicit_by_business_type(
    ticket_type: TicketType,
    expected_hours: float,
) -> None:
    assert SLAService().default_hours(ticket_type) == expected_hours


@pytest.mark.parametrize(
    ("hours_to_sla", "expected_status"),
    [
        (6.01, SLAStatus.NORMAL),
        (6.0, SLAStatus.WARNING),
        (0.0, SLAStatus.WARNING),
        (-0.01, SLAStatus.BREACHED),
    ],
)
def test_sla_status_boundaries_are_deterministic(
    reference_now: datetime,
    hours_to_sla: float,
    expected_status: SLAStatus,
) -> None:
    deadline = reference_now + timedelta(hours=hours_to_sla)

    assert (
        SLAService().calculate_status(deadline, now=reference_now)
        is expected_status
    )


def test_apply_populates_sla_fields_from_ticket_type(
    ticket_factory: Callable[..., SealTicket],
    reference_now: datetime,
) -> None:
    ticket = ticket_factory(
        ticket_type=TicketType.SEAL_CERTIFICATE,
        submit_time=reference_now,
        sla_deadline=None,
        sla_status=SLAStatus.NORMAL,
    )
    # ORM flush 会应用数据库层通用默认值；这里显式恢复缺失态以验证 SLAService
    # 自身按业务类型补齐时长的契约。
    ticket.sla_hours = None
    ticket.sla_deadline = None

    status = SLAService().apply(ticket, now=reference_now)

    assert status is SLAStatus.NORMAL
    assert ticket.sla_hours == 24.0
    assert ticket.sla_deadline == reference_now + timedelta(hours=24)
    assert ticket.sla_status is SLAStatus.NORMAL


def test_completed_after_sla_remains_breached(reference_now: datetime) -> None:
    deadline = reference_now - timedelta(hours=1)

    status = SLAService().calculate_status(
        deadline,
        now=reference_now,
        completed_at=reference_now - timedelta(minutes=30),
        terminal=True,
    )

    assert status is SLAStatus.BREACHED
