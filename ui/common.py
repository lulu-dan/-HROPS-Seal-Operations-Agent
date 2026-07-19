from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable

import pandas as pd


TYPE_LABELS = {
    "SEAL_CONTRACT": "合同类用印",
    "SEAL_CERTIFICATE": "证明材料类用印",
    "SEAL_CHANGE": "信息变更类用印",
    "SEAL_AGREEMENT": "协议类用印",
    "SEAL_OTHER": "其他事项",
}

STATUS_LABELS = {
    "NEW": "新建",
    "PENDING_REVIEW": "待审核",
    "WAITING_FOR_INFORMATION": "等待补充",
    "READY_FOR_PROCESSING": "待处理",
    "IN_PROGRESS": "处理中",
    "COMPLETED": "已完成",
    "ARCHIVED": "已归档",
    "BLOCKED": "已阻塞",
    "OVERDUE": "已超期",
    "CANCELLED": "已取消",
}

RISK_LABELS = {
    "LOW": "低",
    "MEDIUM": "中",
    "HIGH": "高",
    "CRITICAL": "严重",
}

SLA_LABELS = {
    "NORMAL": "正常",
    "WARNING": "即将到期",
    "BREACHED": "已超时",
}


def enum_value(value: Any) -> Any:
    return getattr(value, "value", value)


def as_ticket_dict(ticket: Any) -> dict[str, Any]:
    if isinstance(ticket, dict):
        return dict(ticket)
    if hasattr(ticket, "as_dict"):
        return ticket.as_dict()
    if hasattr(ticket, "model_dump"):
        return ticket.model_dump(mode="json")
    raise TypeError(f"无法显示的工单类型：{type(ticket)!r}")


def tickets_to_frame(tickets: Iterable[Any]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for ticket in tickets:
        item = as_ticket_dict(ticket)
        rows.append(
            {
                "工单编号": item.get("ticket_id"),
                "标题": item.get("title") or "（待补充）",
                "业务类型": TYPE_LABELS.get(str(item.get("ticket_type")), item.get("ticket_type")),
                "申请人": item.get("applicant") or "（待补充）",
                "负责人": item.get("assigned_to") or "未分配",
                "状态": STATUS_LABELS.get(str(item.get("status")), item.get("status")),
                "优先级": item.get("priority"),
                "分数": item.get("priority_score"),
                "风险": RISK_LABELS.get(str(item.get("risk_level")), item.get("risk_level")),
                "截止时间": _display_datetime(item.get("deadline")),
                "SLA 状态": SLA_LABELS.get(
                    str(item.get("sla_status")), item.get("sla_status") or "—"
                ),
                "SLA 截止": _display_datetime(item.get("sla_deadline")),
                "最后更新": _display_datetime(item.get("last_updated_at")),
                "数据质量": item.get("data_quality_status") or "VALID",
                "版本": item.get("version"),
            }
        )
    return pd.DataFrame(rows)


def plan_to_frame(items: Iterable[Any]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for item in items:
        data = item if isinstance(item, dict) else item.model_dump(mode="json")
        rows.append(
            {
                "顺序": data.get("rank"),
                "工单编号": data.get("ticket_id"),
                "标题": data.get("title") or "（待补充）",
                "类型": TYPE_LABELS.get(str(data.get("ticket_type")), data.get("ticket_type")),
                "状态": STATUS_LABELS.get(str(data.get("status")), data.get("status")),
                "优先级": data.get("priority"),
                "优先级分数": data.get("priority_score"),
                "风险": RISK_LABELS.get(str(data.get("risk_level")), data.get("risk_level")),
                "截止时间": _display_datetime(data.get("deadline")),
                "负责人": data.get("assigned_to") or "未分配",
                "SLA 状态": SLA_LABELS.get(
                    str(data.get("sla_status")), data.get("sla_status") or "—"
                ),
                "SLA 截止": _display_datetime(data.get("sla_deadline")),
                "排序理由": "；".join(data.get("reasons") or []),
            }
        )
    return pd.DataFrame(rows)


def _display_datetime(value: Any) -> str:
    if not value:
        return "—"
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(str(value))
        except ValueError:
            return str(value)
    return parsed.strftime("%Y-%m-%d %H:%M")


def type_format(value: Any) -> str:
    return TYPE_LABELS.get(str(enum_value(value)), str(enum_value(value)))


def status_format(value: Any) -> str:
    return STATUS_LABELS.get(str(enum_value(value)), str(enum_value(value)))


def sla_format(value: Any) -> str:
    return SLA_LABELS.get(str(enum_value(value)), str(enum_value(value)))


def datetime_format(value: Any) -> str:
    return _display_datetime(value)
