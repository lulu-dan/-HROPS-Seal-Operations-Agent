"""把领域 Service 绑定成 Agent 可调用的十一个明确命名工具。"""

from __future__ import annotations

from typing import Any

from agent.tools._shared import parse_datetime
from agent.tools.risk_tools import detect_ticket_risks
from agent.tools.statistics_tools import get_assignee_workload, get_ticket_statistics
from agent.tools.ticket_tools import (
    get_open_tickets,
    get_stale_tickets,
    get_ticket_detail,
    get_today_tickets,
    search_tickets,
)
from agent.tools.workflow_tools import (
    calculate_ticket_priority,
    get_daily_work_plan,
    update_ticket_status,
)


class SealOperationsToolkit:
    """无数据库访问能力的轻量 Service 门面。"""

    def __init__(
        self,
        ticket_service: Any,
        statistics_service: Any,
        risk_service: Any,
        daily_plan_service: Any,
    ) -> None:
        self.ticket_service = ticket_service
        self.statistics_service = statistics_service
        self.risk_service = risk_service
        self.daily_plan_service = daily_plan_service

    def get_today_tickets(self, **kwargs: Any) -> dict[str, Any]:
        return get_today_tickets(self.ticket_service, **kwargs)

    def get_open_tickets(self, **_: Any) -> dict[str, Any]:
        return get_open_tickets(self.ticket_service)

    def get_ticket_detail(self, **kwargs: Any) -> dict[str, Any]:
        return get_ticket_detail(self.ticket_service, **kwargs)

    def search_tickets(self, **kwargs: Any) -> dict[str, Any]:
        return search_tickets(self.ticket_service, **kwargs)

    def get_ticket_statistics(self, **kwargs: Any) -> dict[str, Any]:
        self.ticket_service.refresh_open_snapshot(now=parse_datetime(kwargs.get("now")))
        return get_ticket_statistics(self.statistics_service, **kwargs)

    def calculate_ticket_priority(self, **kwargs: Any) -> dict[str, Any]:
        return calculate_ticket_priority(self.ticket_service, **kwargs)

    def detect_ticket_risks(self, **kwargs: Any) -> dict[str, Any]:
        return detect_ticket_risks(self.ticket_service, self.risk_service, **kwargs)

    def get_daily_work_plan(self, **kwargs: Any) -> dict[str, Any]:
        return get_daily_work_plan(self.ticket_service, self.daily_plan_service, **kwargs)

    def update_ticket_status(self, **kwargs: Any) -> dict[str, Any]:
        return update_ticket_status(self.ticket_service, **kwargs)

    def get_stale_tickets(self, **kwargs: Any) -> dict[str, Any]:
        return get_stale_tickets(self.ticket_service, **kwargs)

    def get_assignee_workload(self, **kwargs: Any) -> dict[str, Any]:
        self.ticket_service.refresh_open_snapshot()
        return get_assignee_workload(self.statistics_service, **kwargs)
