import streamlit as st

from database.db import SessionLocal
from services.daily_plan_service import DailyPlanService
from services.ticket_service import TicketService
from ui.common import plan_to_frame
from ui.errors import render_exception


st.title("今日工作计划")
st.caption("基础顺序由确定性代码生成；LLM 只可把这份结果改写成自然语言。")

refresh = st.button("重新评估全部未完成工单", icon=":material/refresh:")

try:
    with SessionLocal() as session:
        ticket_service = TicketService(session)
        if refresh:
            ticket_service.recalculate_all_open()
            st.toast("优先级与风险评估已刷新", icon=":material/check_circle:")
        open_tickets = ticket_service.get_open_tickets()
        plan = DailyPlanService().generate_plan(open_tickets)
except Exception as exc:
    render_exception("今日工作计划加载失败", exc)
    st.stop()

with st.container(horizontal=True):
    immediate = sum(item.priority.value in {"P0", "P1"} for item in plan)
    waiting = sum(item.status.value == "WAITING_FOR_INFORMATION" for item in plan)
    high_risk = sum(item.risk_level.value in {"HIGH", "CRITICAL"} for item in plan)
    st.metric("计划内工单", len(plan), border=True)
    st.metric("P0 / P1", immediate, border=True)
    st.metric("高风险", high_risk, border=True)
    st.metric("等待补充", waiting, border=True)

with st.container(horizontal=True):
    sla_attention = sum(
        getattr(getattr(item, "sla_status", None), "value", None) in {"WARNING", "BREACHED"}
        for item in plan
    )
    unassigned = sum(not (getattr(item, "assigned_to", None) or "").strip() for item in plan)
    st.metric("SLA 需关注", sla_attention, border=True)
    st.metric("未分配负责人", unassigned, border=True)

frame = plan_to_frame(plan)
if frame.empty:
    st.success("今天没有待安排工单。", icon=":material/check_circle:")
else:
    st.dataframe(
        frame,
        hide_index=True,
        column_config={
            "顺序": st.column_config.NumberColumn("顺序", pinned=True),
            "工单编号": st.column_config.TextColumn("工单编号", pinned=True),
            "优先级分数": st.column_config.NumberColumn("优先级分数", format="%.0f"),
        },
    )
    first = plan[0]
    st.info(
        f"建议先处理 {first.ticket_id}（{first.priority.value}，{first.risk_level.value}）。"
        f"负责人：{getattr(first, 'assigned_to', None) or '未分配'}。"
        f"排序理由：{'；'.join(first.reasons)}",
        icon=":material/assistant_direction:",
    )
