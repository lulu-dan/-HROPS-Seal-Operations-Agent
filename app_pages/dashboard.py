import pandas as pd
import streamlit as st

from database.db import SessionLocal
from services.daily_plan_service import DailyPlanService
from services.statistics_service import StatisticsService
from services.ticket_service import TicketService
from ui.common import TYPE_LABELS, plan_to_frame
from ui.errors import render_exception


st.title("运营 Dashboard")
st.caption("数字全部来自 SQLite 查询；页面不会让 LLM 计算工单指标。")

try:
    with SessionLocal() as session:
        ticket_service = TicketService(session)
        open_tickets = ticket_service.get_open_tickets()
        statistics_service = StatisticsService.for_session(session)
        statistics = statistics_service.get_statistics()
        daily_summary = statistics_service.get_daily_summary()
        plan = DailyPlanService().generate_plan(open_tickets)
except Exception as exc:
    render_exception("Dashboard 加载失败", exc)
    st.stop()

with st.container(horizontal=True):
    st.metric("今日新增", statistics["today_new"], border=True)
    st.metric("当前未完成", statistics["open"], border=True)
    st.metric("待处理", statistics["pending"], border=True)
    st.metric("处理中", statistics["in_progress"], border=True)
    st.metric("等待补充", statistics["waiting_for_information"], border=True)

with st.container(horizontal=True):
    st.metric("今日必须完成", statistics["today_due"], border=True)
    st.metric("48 小时内到期", statistics["due_soon_48h"], border=True)
    st.metric("已超期", statistics["overdue"], border=True)
    st.metric("高风险工单", statistics["high_risk"], border=True)
    st.metric("已完成", statistics["completed"], border=True)

with st.container(horizontal=True):
    st.metric("SLA 即将到期", statistics["sla_warning"], border=True)
    st.metric("SLA 已超时", statistics["sla_breached"], border=True)
    st.metric("未分配负责人", statistics["unassigned"], border=True)
    st.metric("数据隔离", statistics["quarantined"], border=True)

if statistics["quarantined"]:
    st.error(
        f"当前有 {statistics['quarantined']} 张工单因跨字段数据异常被隔离，"
        "它们不会进入 Agent 排序、风险计算或状态更新；请在工单管理中勾选隔离数据查看。",
        icon=":material/data_alert:",
    )

open_count = int(statistics["open"])
critical_load = (
    int(statistics["overdue"])
    + int(statistics["high_risk"])
    + int(statistics["sla_breached"])
)
if critical_load:
    st.warning(
        f"当前有 {open_count} 张未完成工单，其中 {statistics['overdue']} 张已超期、"
        f"{statistics['high_risk']} 张存在高风险、{statistics['sla_breached']} 张 SLA 超时；"
        f"另有 {statistics['unassigned']} 张未分配负责人。",
        icon=":material/priority_high:",
    )
elif open_count:
    st.info(
        f"当前有 {open_count} 张未完成工单，暂未发现超期或高风险项。",
        icon=":material/info:",
    )
else:
    st.success("当前没有未完成工单。", icon=":material/check_circle:")

type_rows = [
    {"业务类型": TYPE_LABELS[code], "工单数": count}
    for code, count in statistics["by_type"].items()
]
priority_rows = [
    {"优先级": code, "未完成工单数": count}
    for code, count in statistics["by_priority"].items()
]

left, right = st.columns(2)
with left:
    with st.container(border=True):
        st.subheader("按业务类型")
        st.bar_chart(pd.DataFrame(type_rows), x="业务类型", y="工单数")
with right:
    with st.container(border=True):
        st.subheader("按优先级")
        st.bar_chart(pd.DataFrame(priority_rows), x="优先级", y="未完成工单数")

with st.container(border=True):
    st.subheader("当前建议优先队列")
    st.caption("排序依据：信息完整性、优先级、风险、分数、截止时间与等待时间。")
    top_plan = plan_to_frame(plan[:10])
    if top_plan.empty:
        st.write("暂无待安排工单。")
    else:
        st.dataframe(top_plan, hide_index=True)

with st.container(border=True):
    st.subheader("每日总结")
    st.write(
        f"今日新增 {daily_summary['today_new']} 张工单，今日完成 {daily_summary['today_completed']} 张；"
        f"当前仍有 {daily_summary['current_open']} 张未完成，其中 P0 为 {daily_summary['p0']} 张、"
        f"P1 为 {daily_summary['p1']} 张。当前超期 {daily_summary['overdue']} 张，"
        f"SLA 预警 {daily_summary['sla_warning']} 张、SLA 超时 "
        f"{daily_summary['sla_breached']} 张，未分配 {daily_summary['unassigned']} 张，"
        f"风险工单 {daily_summary['risk_count']} 张。"
    )
    st.caption("本段所有数字由 StatisticsService 查询生成，未交给 LLM 推算。")
