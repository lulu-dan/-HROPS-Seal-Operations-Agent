"""风险检测 Tool；确定性判断由 RiskService 完成。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from agent.tools._shared import parse_datetime, to_jsonable


def detect_ticket_risks(
    ticket_service: Any,
    risk_service: Any,
    ticket_id: str | None = None,
    now: str | datetime | None = None,
) -> dict[str, Any]:
    at = parse_datetime(now)
    if ticket_id:
        ticket = ticket_service.get_ticket(ticket_id.strip().upper())
        if ticket is None:
            return {"found": False, "ticket_id": ticket_id.strip().upper(), "count": 0, "risks": []}
        risks = risk_service.detect_ticket_risks(ticket, now=at)
    else:
        tickets = ticket_service.list_open(now=at)
        risks = risk_service.detect_all(tickets, now=at)
    return {"found": True, "count": len(risks), "risks": to_jsonable(risks)}
