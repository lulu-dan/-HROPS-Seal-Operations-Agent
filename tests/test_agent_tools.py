from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from agent.seal_operations_agent import SealOperationsAgent
from agent.tool_registry import ToolRegistry
from enums import TicketStatus, TicketType
from llm.mock_provider import MockLLMProvider
from models.agent_models import TicketCreate
from repositories.ticket_repository import TicketRepository
from services.ticket_service import TicketService


def _create_service_ticket(
    session: Session,
    reference_now: datetime,
    *,
    ticket_id: str,
    status: TicketStatus,
) -> None:
    TicketService(session).create_ticket(
        TicketCreate(
            ticket_id=ticket_id,
            title=f"{ticket_id} 虚构合同类用印工单",
            description="仅供 pytest 验证 Agent Tool。",
            applicant="Taylor Wang",
            employee_id="DEMO-9000",
            ticket_type=TicketType.SEAL_CONTRACT,
            business_reason="虚构合同材料测试",
            attachment=f"{ticket_id.lower()}-demo.pdf",
            submit_time=reference_now,
            deadline=reference_now + timedelta(days=30),
            status=status,
        )
    )


def test_registry_exposes_exactly_the_eleven_required_tools(session: Session) -> None:
    assert set(ToolRegistry.for_session(session).names) == {
        "get_today_tickets",
        "get_open_tickets",
        "get_ticket_detail",
        "search_tickets",
        "get_ticket_statistics",
        "calculate_ticket_priority",
        "detect_ticket_risks",
        "get_daily_work_plan",
        "update_ticket_status",
        "get_stale_tickets",
        "get_assignee_workload",
    }


def test_get_open_tickets_tool_reads_current_database_state(
    session: Session,
    reference_now: datetime,
) -> None:
    _create_service_ticket(
        session,
        reference_now,
        ticket_id="TICKET-901",
        status=TicketStatus.NEW,
    )
    _create_service_ticket(
        session,
        reference_now,
        ticket_id="TICKET-902",
        status=TicketStatus.COMPLETED,
    )

    result = ToolRegistry.for_session(session).execute("get_open_tickets", {})

    assert result.success is True
    assert result.data["count"] == 1
    assert [ticket["ticket_id"] for ticket in result.data["tickets"]] == ["TICKET-901"]


def test_update_status_tool_persists_change_and_history(
    session: Session,
    reference_now: datetime,
) -> None:
    _create_service_ticket(
        session,
        reference_now,
        ticket_id="TICKET-903",
        status=TicketStatus.NEW,
    )
    registry = ToolRegistry.for_session(session)

    result = registry.execute(
        "update_ticket_status",
        {
            "ticket_id": "ticket-903",
            "new_status": "PENDING_REVIEW",
            "note": "pytest 明确指令",
        },
    )

    assert result.success is True
    assert result.data["updated"] is True
    assert result.data["ticket"]["status"] == "PENDING_REVIEW"
    persisted = TicketService(session).get_ticket("TICKET-903", include_history=True)
    assert persisted is not None
    assert persisted.status is TicketStatus.PENDING_REVIEW
    transitions = {
        (item.old_status, item.new_status): item for item in persisted.status_history
    }
    # 更新时间由产品代码产生，固定业务时间可能位于系统时钟之后，因此按语义而非时间顺序断言。
    assert set(transitions) == {
        (None, TicketStatus.NEW),
        (TicketStatus.NEW, TicketStatus.PENDING_REVIEW),
    }
    assert transitions[(TicketStatus.NEW, TicketStatus.PENDING_REVIEW)].note == "pytest 明确指令"


def test_agent_explicit_update_uses_tool_and_changes_database(
    session: Session,
    reference_now: datetime,
) -> None:
    _create_service_ticket(
        session,
        reference_now,
        ticket_id="TICKET-904",
        status=TicketStatus.NEW,
    )
    agent = SealOperationsAgent.for_session(session, llm_provider=MockLLMProvider())

    response = agent.chat("把 TICKET-904 标记为待审核。")

    assert response.success is True
    assert response.tools_used == ["update_ticket_status"]
    assert TicketRepository(session).get("TICKET-904").status is TicketStatus.PENDING_REVIEW  # type: ignore[union-attr]
    history = TicketService(session).get_status_history("TICKET-904")
    assert any(
        item.old_status is TicketStatus.NEW
        and item.new_status is TicketStatus.PENDING_REVIEW
        for item in history
    )


def test_illegal_update_tool_does_not_mutate_database(
    session: Session,
    reference_now: datetime,
) -> None:
    _create_service_ticket(
        session,
        reference_now,
        ticket_id="TICKET-905",
        status=TicketStatus.COMPLETED,
    )

    result = ToolRegistry.for_session(session).execute(
        "update_ticket_status",
        {"ticket_id": "TICKET-905", "new_status": "NEW"},
    )

    assert result.success is False
    persisted = TicketService(session).get_ticket("TICKET-905", include_history=True)
    assert persisted is not None
    assert persisted.status is TicketStatus.COMPLETED
    assert len(persisted.status_history) == 1


def test_ai_parse_requires_review_and_does_not_auto_save(
    session: Session,
) -> None:
    repository = TicketRepository(session)
    before = repository.count()

    result = MockLLMProvider().parse_ticket(
        "员工 Alex Chen 申请合同类材料用印，要求 2026-07-15 前完成，附件已经提交。"
    )

    assert result.preview.ticket_type == "SEAL_CONTRACT"
    assert result.preview.applicant == "Alex Chen"
    assert result.preview.deadline == datetime(2026, 7, 15, 23, 59, 59)
    assert result.requires_human_review is True
    assert result.saved is False
    assert repository.count() == before
