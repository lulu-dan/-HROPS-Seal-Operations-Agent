from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest

from enums import CompletenessStatus, TicketType
from models.agent_models import TicketCreate
from services.completeness_service import CompletenessService


def _base(ticket_type: TicketType) -> dict[str, Any]:
    return {
        "title": "完全虚构的公章类工单",
        "applicant": "Alex Chen",
        "ticket_type": ticket_type,
        "deadline": datetime(2026, 7, 20, 18, 0),
    }


def test_missing_deadline_is_incomplete() -> None:
    ticket = _base(TicketType.SEAL_CONTRACT)
    ticket.update(
        deadline=None,
        business_reason="虚构合同材料申请",
        attachment="demo-contract.pdf",
    )

    result = CompletenessService().check(ticket)

    assert result.status is CompletenessStatus.INCOMPLETE
    assert result.is_complete is False
    assert result.missing_fields == ["deadline"]


def test_blank_required_strings_are_missing() -> None:
    ticket = _base(TicketType.SEAL_OTHER)
    ticket.update(title="   ", applicant="", business_reason="虚构其他事项说明")

    result = CompletenessService().check(ticket)

    assert result.missing_fields == ["title", "applicant"]


@pytest.mark.parametrize(
    ("ticket_type", "business_fields", "expected_missing"),
    [
        (
            TicketType.SEAL_CONTRACT,
            {"business_reason": "虚构合同用印理由", "attachment": None},
            "attachment",
        ),
        (
            TicketType.SEAL_CERTIFICATE,
            {"certificate_type": None, "attachment": "demo-certificate.pdf"},
            "certificate_type",
        ),
        (
            TicketType.SEAL_CHANGE,
            {"change_description": "   "},
            "change_description",
        ),
        (
            TicketType.SEAL_AGREEMENT,
            {"business_reason": None, "attachment": "demo-agreement.pdf"},
            "business_reason",
        ),
        (
            TicketType.SEAL_OTHER,
            {"business_reason": None},
            "business_reason",
        ),
    ],
)
def test_each_business_type_has_differentiated_required_fields(
    ticket_type: TicketType,
    business_fields: dict[str, Any],
    expected_missing: str,
) -> None:
    ticket = _base(ticket_type)
    ticket.update(business_fields)

    result = CompletenessService().check(ticket)

    assert result.status is CompletenessStatus.INCOMPLETE
    assert result.missing_fields == [expected_missing]


@pytest.mark.parametrize(
    ("ticket_type", "business_fields"),
    [
        (
            TicketType.SEAL_CONTRACT,
            {
                "business_reason": "虚构合同用印理由",
                "attachment": "demo-contract.pdf",
            },
        ),
        (
            TicketType.SEAL_CERTIFICATE,
            {
                "certificate_type": "虚构在职证明",
                "attachment": "demo-certificate.pdf",
            },
        ),
        (
            TicketType.SEAL_CHANGE,
            {"change_description": "虚构联系信息变更说明"},
        ),
        (
            TicketType.SEAL_AGREEMENT,
            {
                "business_reason": "虚构协议材料申请",
                "attachment": "demo-agreement.pdf",
            },
        ),
        (
            TicketType.SEAL_OTHER,
            {"business_reason": "虚构其他事项说明"},
        ),
    ],
)
def test_complete_business_fields_pass_for_all_five_types(
    ticket_type: TicketType,
    business_fields: dict[str, Any],
) -> None:
    ticket = TicketCreate(**_base(ticket_type), **business_fields)

    result = CompletenessService().check_completeness(ticket)

    assert result.status is CompletenessStatus.COMPLETE
    assert result.missing_fields == []
