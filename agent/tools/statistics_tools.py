"""统计 Tools；所有数字来自 StatisticsService。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from agent.tools._shared import parse_datetime, to_jsonable


def get_ticket_statistics(
    statistics_service: Any,
    now: str | datetime | None = None,
) -> dict[str, Any]:
    return to_jsonable(statistics_service.get_statistics(now=parse_datetime(now)))


def get_assignee_workload(
    statistics_service: Any,
    assigned_to: str | None = None,
    unassigned_only: bool = False,
) -> dict[str, Any]:
    """查询运营负责人工作量；数据来自 StatisticsService / Repository。"""

    return to_jsonable(
        statistics_service.get_assignee_workload(
            assigned_to=assigned_to,
            unassigned_only=unassigned_only,
        )
    )
