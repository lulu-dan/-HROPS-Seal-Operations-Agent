from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from agent.seal_operations_agent import SealOperationsAgent
from agent.tool_registry import ToolRegistry
from enums import CompletenessStatus, TicketStatus, TicketType
from llm.mock_provider import MockLLMProvider
from llm.provider import LLMProvider
from llm.schemas import ProviderResponse, ProviderToolCall, TicketParseResult
from models.agent_models import TicketCreate
from services.ticket_service import TicketService


def _create_ticket(
    session: Session,
    *,
    ticket_id: str = "TICKET-001",
    status: TicketStatus = TicketStatus.READY_FOR_PROCESSING,
    submit_time: datetime | None = None,
    deadline: datetime | None = None,
    ticket_type: TicketType = TicketType.SEAL_CONTRACT,
) -> None:
    now = datetime.now().replace(microsecond=0)
    TicketService(session).create_ticket(
        TicketCreate(
            ticket_id=ticket_id,
            title=f"{ticket_id} 虚构验收工单",
            description="仅用于工程验收的完全虚构数据。",
            applicant="Alex Chen",
            employee_id=f"QA-{ticket_id[-3:]}",
            ticket_type=ticket_type,
            business_reason="虚构合同材料运营验收",
            attachment=f"{ticket_id.lower()}-demo.pdf",
            submit_time=submit_time or now,
            deadline=deadline or now + timedelta(days=5),
            status=status,
        ),
        note="QA 创建",
    )


@pytest.mark.parametrize(
    ("question", "expected_tool"),
    [
        ("今天有哪些工单？", "get_today_tickets"),
        ("哪些工单风险最高？", "detect_ticket_risks"),
        ("帮我安排今天工作顺序。", "get_daily_work_plan"),
        ("查询 TICKET-001。", "get_ticket_detail"),
    ],
)
def test_exact_review_read_questions_route_to_tools(
    session: Session,
    question: str,
    expected_tool: str,
) -> None:
    _create_ticket(session)
    response = SealOperationsAgent.for_session(
        session, llm_provider=MockLLMProvider()
    ).chat(question)

    assert response.success is True
    assert response.tools_used == [expected_tool]


def test_exact_review_update_question_changes_database_and_history(
    session: Session,
) -> None:
    _create_ticket(session)
    response = SealOperationsAgent.for_session(
        session, llm_provider=MockLLMProvider()
    ).chat("把 TICKET-001 修改为处理中。")

    persisted = TicketService(session).get_ticket("TICKET-001", include_history=True)
    assert response.success is True
    assert response.tools_used == ["update_ticket_status"]
    assert persisted is not None
    assert persisted.status is TicketStatus.IN_PROGRESS
    assert any(
        event.old_status is TicketStatus.READY_FOR_PROCESSING
        and event.new_status is TicketStatus.IN_PROGRESS
        for event in persisted.status_history
    )


def test_today_type_and_open_filters_are_combined(session: Session) -> None:
    now = datetime.now().replace(microsecond=0)
    _create_ticket(session, ticket_id="TICKET-001", submit_time=now)
    _create_ticket(
        session,
        ticket_id="TICKET-002",
        submit_time=now - timedelta(days=1),
    )

    response = SealOperationsAgent.for_session(
        session, llm_provider=MockLLMProvider()
    ).chat("今天有哪些合同类用印工单还没有完成？")

    tickets = response.tool_results[0].data["tickets"]
    assert response.tools_used == ["search_tickets"]
    assert [ticket["ticket_id"] for ticket in tickets] == ["TICKET-001"]


class ScriptedProvider(LLMProvider):
    mode = "scripted-test"

    def __init__(self, steps: list[ProviderResponse | Exception]) -> None:
        self.steps = list(steps)

    @property
    def available(self) -> bool:
        return True

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> ProviderResponse:
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step

    def parse_ticket(self, text: str) -> TicketParseResult:
        return MockLLMProvider().parse_ticket(text)


def _tool_call_response(ticket_id: str, new_status: str) -> ProviderResponse:
    return ProviderResponse(
        tool_calls=[
            ProviderToolCall(
                id="call-1",
                name="update_ticket_status",
                arguments={"ticket_id": ticket_id, "new_status": new_status},
            )
        ],
        raw_assistant_message={"role": "assistant", "content": None, "tool_calls": []},
    )


def test_provider_failure_after_write_does_not_replay_write(session: Session) -> None:
    _create_ticket(session)
    provider = ScriptedProvider(
        [
            _tool_call_response("TICKET-001", "IN_PROGRESS"),
            RuntimeError("simulated provider outage"),
        ]
    )

    response = SealOperationsAgent.for_session(session, llm_provider=provider).chat(
        "把 TICKET-001 修改为处理中。"
    )
    history = TicketService(session).get_status_history("TICKET-001")

    assert response.success is True
    assert response.tools_used == ["update_ticket_status"]
    assert TicketService(session).get_ticket("TICKET-001").status is TicketStatus.IN_PROGRESS  # type: ignore[union-attr]
    assert sum(event.new_status is TicketStatus.IN_PROGRESS for event in history) == 1
    assert "已保留本次 Tool 的真实执行结果" in response.answer


@pytest.mark.parametrize(
    ("llm_ticket_id", "llm_status"),
    [("TICKET-999", "IN_PROGRESS"), ("TICKET-001", "CANCELLED")],
)
def test_llm_write_arguments_must_match_explicit_user_instruction(
    session: Session,
    llm_ticket_id: str,
    llm_status: str,
) -> None:
    _create_ticket(session)
    provider = ScriptedProvider(
        [
            _tool_call_response(llm_ticket_id, llm_status),
            ProviderResponse(content="done"),
        ]
    )

    response = SealOperationsAgent.for_session(session, llm_provider=provider).chat(
        "把 TICKET-001 修改为处理中。"
    )

    assert response.success is False
    assert TicketService(session).get_ticket("TICKET-001").status is TicketStatus.READY_FOR_PROCESSING  # type: ignore[union-attr]
    assert "与用户明确指令不一致" in (response.tool_results[0].error or "")


def test_how_to_question_does_not_authorize_status_write(session: Session) -> None:
    _create_ticket(session)
    provider = ScriptedProvider(
        [
            _tool_call_response("TICKET-001", "IN_PROGRESS"),
            ProviderResponse(content="说明完成"),
        ]
    )

    response = SealOperationsAgent.for_session(session, llm_provider=provider).chat(
        "请问怎么把 TICKET-001 修改为处理中？"
    )

    assert response.success is False
    assert TicketService(session).get_ticket("TICKET-001").status is TicketStatus.READY_FOR_PROCESSING  # type: ignore[union-attr]


def test_incomplete_ticket_cannot_enter_processing_queue(session: Session) -> None:
    now = datetime.now().replace(microsecond=0)
    TicketService(session).create_ticket(
        TicketCreate(
            ticket_id="TICKET-003",
            title="缺截止时间的虚构工单",
            description="QA",
            applicant="Jamie Lee",
            employee_id="QA-003",
            ticket_type=TicketType.SEAL_CONTRACT,
            business_reason="虚构合同材料验收",
            attachment="ticket-003-demo.pdf",
            submit_time=now,
            deadline=None,
        )
    )

    with pytest.raises(ValueError, match="信息不完整"):
        TicketService(session).update_ticket_status(
            "TICKET-003", TicketStatus.READY_FOR_PROCESSING
        )

    ticket = TicketService(session).get_ticket("TICKET-003")
    assert ticket is not None
    assert ticket.status is TicketStatus.WAITING_FOR_INFORMATION
    assert ticket.completeness_status is CompletenessStatus.INCOMPLETE


def test_daily_plan_tool_refreshes_time_sensitive_priority(
    session: Session,
    reference_now: datetime,
) -> None:
    _create_ticket(
        session,
        ticket_id="TICKET-010",
        status=TicketStatus.READY_FOR_PROCESSING,
        submit_time=reference_now,
        deadline=reference_now + timedelta(days=10),
    )
    _create_ticket(
        session,
        ticket_id="TICKET-011",
        status=TicketStatus.BLOCKED,
        submit_time=reference_now,
        deadline=reference_now + timedelta(days=30),
    )

    future = reference_now + timedelta(days=9, hours=12)
    result = ToolRegistry.for_session(session).execute(
        "get_daily_work_plan", {"now": future.isoformat()}
    )

    assert result.success is True
    assert result.data["plan"][0]["ticket_id"] == "TICKET-010"
    assert result.data["plan"][0]["priority"] in {"P0", "P1"}


def test_operational_snapshot_marks_only_strictly_overdue_tickets(
    session: Session,
    reference_now: datetime,
) -> None:
    _create_ticket(
        session,
        ticket_id="TICKET-020",
        status=TicketStatus.NEW,
        submit_time=reference_now - timedelta(days=1),
        deadline=reference_now - timedelta(seconds=1),
    )
    _create_ticket(
        session,
        ticket_id="TICKET-021",
        status=TicketStatus.NEW,
        submit_time=reference_now - timedelta(days=1),
        deadline=reference_now,
    )

    TicketService(session).refresh_open_snapshot(now=reference_now)

    assert TicketService(session).get_ticket("TICKET-020").status is TicketStatus.OVERDUE  # type: ignore[union-attr]
    assert TicketService(session).get_ticket("TICKET-021").status is TicketStatus.NEW  # type: ignore[union-attr]


def test_sqlite_foreign_keys_are_enabled(session: Session) -> None:
    assert session.execute(text("PRAGMA foreign_keys")).scalar_one() == 1


def test_service_full_lifecycle_persists_ordered_history(session: Session) -> None:
    _create_ticket(session, status=TicketStatus.NEW)
    service = TicketService(session)
    for target in (
        TicketStatus.PENDING_REVIEW,
        TicketStatus.READY_FOR_PROCESSING,
        TicketStatus.IN_PROGRESS,
        TicketStatus.COMPLETED,
        TicketStatus.ARCHIVED,
    ):
        service.update_ticket_status("TICKET-001", target, note="QA lifecycle")

    history = service.get_status_history("TICKET-001")
    assert [event.new_status for event in history] == [
        TicketStatus.NEW,
        TicketStatus.PENDING_REVIEW,
        TicketStatus.READY_FOR_PROCESSING,
        TicketStatus.IN_PROGRESS,
        TicketStatus.COMPLETED,
        TicketStatus.ARCHIVED,
    ]
