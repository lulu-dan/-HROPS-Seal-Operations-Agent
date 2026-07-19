from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from agent.seal_operations_agent import SealOperationsAgent
from agent.tool_registry import ToolRegistry
from enums import TicketStatus, TicketType
from llm.mock_provider import MockLLMProvider
from models.agent_models import TicketCreate
from services.ticket_service import TicketService


def _create_contract_ticket(
    session: Session,
    *,
    ticket_id: str,
    assigned_to: str | None,
    status: TicketStatus = TicketStatus.NEW,
    attachment: str | None = "demo-contract.pdf",
    submit_time: datetime | None = None,
    deadline: datetime | None = None,
    sla_deadline: datetime | None = None,
) -> None:
    now = datetime.now().replace(microsecond=0)
    TicketService(session).create_ticket(
        TicketCreate(
            ticket_id=ticket_id,
            title=f"{ticket_id} 完全虚构合同类用印工单",
            description="仅用于 V1.1 自动化验收。",
            applicant="Alex Chen",
            employee_id=f"DEMO-{ticket_id[-3:]}",
            ticket_type=TicketType.SEAL_CONTRACT,
            business_reason="虚构合同材料运营申请",
            attachment=attachment,
            assigned_to=assigned_to,
            submit_time=submit_time or now,
            deadline=deadline or now + timedelta(days=7),
            sla_hours=48,
            sla_deadline=sla_deadline,
            status=status,
        )
    )


def test_get_assignee_workload_tool_reads_open_database_state(
    session: Session,
) -> None:
    _create_contract_ticket(session, ticket_id="TICKET-701", assigned_to="Robin Ops")
    _create_contract_ticket(
        session,
        ticket_id="TICKET-702",
        assigned_to="Robin Ops",
        status=TicketStatus.IN_PROGRESS,
    )
    _create_contract_ticket(session, ticket_id="TICKET-703", assigned_to="Avery Ops")
    _create_contract_ticket(
        session,
        ticket_id="TICKET-704",
        assigned_to="Robin Ops",
        status=TicketStatus.COMPLETED,
    )

    result = ToolRegistry.for_session(session).execute(
        "get_assignee_workload", {"assigned_to": "Robin Ops"}
    )

    assert result.success is True
    assert result.data["assigned_to"] == "Robin Ops"
    assert result.data["count"] == 2
    assert result.data["workloads"] == [
        {"assigned_to": "Robin Ops", "count": 2}
    ]
    assert {item["ticket_id"] for item in result.data["tickets"]} == {
        "TICKET-701",
        "TICKET-702",
    }


def test_get_assignee_workload_tool_can_find_unassigned_tickets(
    session: Session,
) -> None:
    _create_contract_ticket(session, ticket_id="TICKET-711", assigned_to=None)
    _create_contract_ticket(session, ticket_id="TICKET-712", assigned_to="Robin Ops")

    result = ToolRegistry.for_session(session).execute(
        "get_assignee_workload", {"unassigned_only": True}
    )

    assert result.success is True
    assert result.data["unassigned_only"] is True
    assert result.data["unassigned_count"] == 1
    assert [item["ticket_id"] for item in result.data["tickets"]] == ["TICKET-711"]


def test_priority_attention_route_uses_three_observation_tools_and_trace(
    session: Session,
) -> None:
    _create_contract_ticket(session, ticket_id="TICKET-721", assigned_to="Robin Ops")
    agent = SealOperationsAgent.for_session(session, llm_provider=MockLLMProvider())

    response = agent.chat("今天有哪些工单需要优先关注？")

    assert response.success is True
    assert response.tools_used == [
        "get_open_tickets",
        "detect_ticket_risks",
        "get_daily_work_plan",
    ]
    assert len(response.process_steps) >= 4
    assert any("识别任务" in step for step in response.process_steps)
    assert any("调用 Tool" in step for step in response.process_steps)
    assert any("数据库" in step for step in response.process_steps)
    assert any("生成总结" in step for step in response.process_steps)


def test_missing_information_route_uses_search_tool(
    session: Session,
) -> None:
    _create_contract_ticket(
        session,
        ticket_id="TICKET-731",
        assigned_to="Robin Ops",
        attachment=None,
    )
    agent = SealOperationsAgent.for_session(session, llm_provider=MockLLMProvider())

    response = agent.chat("有哪些工单缺少信息？")

    assert response.success is True
    assert response.tools_used == ["search_tickets"]
    assert response.tool_results[0].data["count"] == 1
    assert response.tool_results[0].data["tickets"][0]["ticket_id"] == "TICKET-731"


def test_sla_query_routes_to_risk_tool_and_returns_sla_breach(
    session: Session,
) -> None:
    now = datetime.now().replace(microsecond=0)
    _create_contract_ticket(
        session,
        ticket_id="TICKET-741",
        assigned_to="Robin Ops",
        submit_time=now - timedelta(days=3),
        deadline=now + timedelta(days=3),
        sla_deadline=now - timedelta(hours=1),
    )
    agent = SealOperationsAgent.for_session(session, llm_provider=MockLLMProvider())

    response = agent.chat("有哪些工单超过 SLA？")

    assert response.success is True
    assert response.tools_used == ["detect_ticket_risks"]
    assert any(
        item["risk_type"] == "SLA_BREACHED"
        for item in response.tool_results[0].data["risks"]
    )


def test_assignee_workload_question_routes_to_new_tool(session: Session) -> None:
    _create_contract_ticket(session, ticket_id="TICKET-751", assigned_to="Robin Ops")
    _create_contract_ticket(session, ticket_id="TICKET-752", assigned_to="Robin Ops")
    agent = SealOperationsAgent.for_session(session, llm_provider=MockLLMProvider())

    response = agent.chat("Robin Ops 负责多少工单？")

    assert response.success is True
    assert response.tools_used == ["get_assignee_workload"]
    assert response.tool_results[0].data["assigned_to"] == "Robin Ops"
    assert response.tool_results[0].data["count"] == 2


def test_unassigned_question_routes_to_new_tool(session: Session) -> None:
    _create_contract_ticket(session, ticket_id="TICKET-761", assigned_to=None)
    agent = SealOperationsAgent.for_session(session, llm_provider=MockLLMProvider())

    response = agent.chat("当前有哪些工单没有负责人？")

    assert response.success is True
    assert response.tools_used == ["get_assignee_workload"]
    assert response.tool_results[0].data["unassigned_only"] is True
    assert response.tool_results[0].data["unassigned_count"] == 1
