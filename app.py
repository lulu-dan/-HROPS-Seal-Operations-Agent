import streamlit as st

from database.db import init_database
from ui.errors import render_exception


st.set_page_config(
    page_title="HROPS Seal Operations Agent",
    page_icon=":material/approval_delegation:",
    layout="wide",
)

try:
    init_database()
except Exception as exc:
    render_exception("数据库初始化失败", exc)
    st.stop()
st.session_state.setdefault("agent_messages", [])
st.session_state.setdefault("ai_ticket_preview", None)

with st.sidebar:
    st.markdown("### :material/approval_delegation: HROPS Seal Ops")
    st.caption("虚构数据 · 单 Agent · 确定性运营规则")

navigation = st.navigation(
    {
        "运营总览": [
            st.Page("app_pages/dashboard.py", title="Dashboard", icon=":material/dashboard:"),
            st.Page(
                "app_pages/daily_work_plan.py",
                title="今日工作计划",
                icon=":material/format_list_numbered:",
            ),
            st.Page("app_pages/risk_center.py", title="风险中心", icon=":material/warning:"),
        ],
        "工单工作台": [
            st.Page("app_pages/create_ticket.py", title="创建工单", icon=":material/add_task:"),
            st.Page(
                "app_pages/ai_create_ticket.py",
                title="AI 创建工单",
                icon=":material/auto_awesome:",
            ),
            st.Page(
                "app_pages/ticket_management.py",
                title="工单管理",
                icon=":material/edit_note:",
            ),
            st.Page("app_pages/ticket_detail.py", title="工单详情", icon=":material/receipt_long:"),
            st.Page(
                "app_pages/archived_tickets.py",
                title="已归档工单",
                icon=":material/archive:",
            ),
        ],
        "智能协作": [
            st.Page("app_pages/agent_chat.py", title="Agent 对话", icon=":material/chat:"),
            st.Page(
                "app_pages/system_explanation.py",
                title="系统说明",
                icon=":material/account_tree:",
            ),
        ],
    },
    position="sidebar",
)

navigation.run()
