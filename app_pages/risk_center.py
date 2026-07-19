from collections import Counter

import pandas as pd
import streamlit as st

from database.db import SessionLocal
from services.risk_service import RiskService
from services.ticket_service import TicketService
from ui.common import RISK_LABELS
from ui.errors import render_exception


st.title("主动风险中心")
st.caption("风险事件由代码检测，一张工单可能同时命中多个风险规则。")

try:
    with SessionLocal() as session:
        tickets = TicketService(session).get_open_tickets()
        risks = RiskService().detect_all(tickets)
except Exception as exc:
    render_exception("风险中心加载失败", exc)
    st.stop()

affected = {item.ticket_id for item in risks}
by_type = Counter(item.risk_type for item in risks)
critical = sum(item.risk_level.value == "CRITICAL" for item in risks)
high = sum(item.risk_level.value == "HIGH" for item in risks)

with st.container(horizontal=True):
    st.metric("风险工单", len(affected), border=True)
    st.metric("风险事件", len(risks), border=True)
    st.metric("严重事件", critical, border=True)
    st.metric("高风险事件", high, border=True)

with st.container(horizontal=True):
    st.metric("SLA 即将到期", by_type.get("SLA_WARNING", 0), border=True)
    st.metric("SLA 已超时", by_type.get("SLA_BREACHED", 0), border=True)
    st.metric("信息缺失", by_type.get("INFORMATION_MISSING", 0), border=True)
    st.metric("无人负责", by_type.get("UNASSIGNED", 0), border=True)

if risks:
    st.warning(
        "当前共有 "
        f"{len(affected)} 张风险工单：{by_type.get('OVERDUE', 0)} 个超期事件、"
        f"{by_type.get('DEADLINE_RISK', 0)} 个截止时间风险、"
        f"{by_type.get('SLA_WARNING', 0)} 个 SLA 预警、"
        f"{by_type.get('SLA_BREACHED', 0)} 个 SLA 超时、"
        f"{by_type.get('INFORMATION_MISSING', 0)} 个信息缺失、"
        f"{by_type.get('UNASSIGNED', 0)} 个无人负责事件、"
        f"{by_type.get('STALE_IN_PROGRESS', 0)} 个处理停滞事件、"
        f"{by_type.get('WAITING_INFORMATION_TOO_LONG', 0)} 个长时间等待补充事件。",
        icon=":material/warning:",
    )
else:
    st.success("当前没有检测到风险工单。", icon=":material/check_circle:")

rows = [
    {
        "工单编号": item.ticket_id,
        "风险类型": item.risk_type,
        "风险等级": RISK_LABELS[item.risk_level.value],
        "原因": item.reason,
    }
    for item in sorted(
        risks,
        key=lambda risk: (-risk.risk_level.rank, risk.ticket_id, risk.risk_type),
    )
]
if rows:
    st.dataframe(pd.DataFrame(rows), hide_index=True)

with st.container(border=True):
    st.subheader("规则说明")
    st.markdown(
        "- 未完成且超过截止时间：严重风险\n"
        "- 24 / 48 小时内到期：高 / 中风险\n"
        "- 处理中超过 24 小时未更新：高风险\n"
        "- 等待补充超过 48 小时：高风险\n"
        "- P0 / P1 尚未开始或工单阻塞：高风险\n"
        "- SLA 剩余不超过 6 小时 / 已超时：预警 / 严重风险\n"
        "- 业务完整性规则命中缺失字段：信息缺失风险\n"
        "- 未完成工单没有运营负责人：无人负责风险\n\n"
        "以上阈值均为当前项目的虚构配置。"
    )
