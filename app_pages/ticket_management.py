import streamlit as st

from database.db import SessionLocal
from enums import Priority, SLAStatus, TicketStatus, TicketType
from services.state_machine import StateMachine
from services.ticket_service import TicketService
from ui.common import sla_format, status_format, tickets_to_frame, type_format
from ui.errors import render_exception


st.title("工单管理")
st.caption("筛选、查看和推进工单；任何状态修改都通过集中状态机。")

with st.form("ticket_filters", border=False):
    filter_row = st.columns(4)
    with filter_row[0]:
        ticket_type = st.selectbox(
            "业务类型",
            [None, *list(TicketType)],
            format_func=lambda value: "全部类型" if value is None else type_format(value),
        )
    with filter_row[1]:
        status = st.selectbox(
            "状态",
            [None, *list(TicketStatus)],
            format_func=lambda value: "全部状态" if value is None else status_format(value),
        )
    with filter_row[2]:
        priority = st.selectbox("优先级", [None, *list(Priority)], format_func=lambda value: value or "全部")
    with filter_row[3]:
        applicant = st.text_input("申请人", placeholder="支持模糊查询")
    assignment_row = st.columns(2)
    with assignment_row[0]:
        assigned_to = st.text_input("运营负责人", placeholder="支持模糊查询")
    with assignment_row[1]:
        sla_status = st.selectbox(
            "SLA 状态",
            [None, *list(SLAStatus)],
            format_func=lambda value: "全部 SLA 状态" if value is None else sla_format(value),
        )
    include_quarantined = st.checkbox("包含数据隔离工单", value=False)
    searched = st.form_submit_button("查询", icon=":material/search:")

try:
    with SessionLocal() as session:
        service = TicketService(session)
        tickets = service.search_tickets(
            ticket_type=ticket_type,
            status=status,
            priority=priority,
            applicant=applicant or None,
            assigned_to=assigned_to or None,
            sla_status=sla_status,
            include_quarantined=include_quarantined,
        )
        rows = tickets_to_frame(tickets)
except Exception as exc:
    render_exception("工单查询失败", exc)
    st.stop()

st.caption(f"共找到 {len(rows)} 张工单。")
if rows.empty:
    st.info("没有符合条件的工单。", icon=":material/info:")
else:
    st.dataframe(rows, hide_index=True)

    selected_id = st.selectbox("选择要推进的工单", rows["工单编号"].tolist(), key="management_ticket_id")
    st.session_state.selected_ticket_id = selected_id
    try:
        with SessionLocal() as session:
            detail_service = TicketService(session)
            current_ticket = detail_service.get_ticket_detail(selected_id)
            quality_issues = detail_service.get_data_quality_issues(selected_id)
            allowed = sorted(
                StateMachine().allowed_transitions(current_ticket.status),
                key=lambda item: item.value,
            )
            current_status = current_ticket.status
    except Exception as exc:
        render_exception("工单详情加载失败", exc)
        st.stop()

    with st.container(border=True):
        st.subheader(f"推进 {selected_id}")
        st.write(f"当前状态：**{status_format(current_status)}**（{current_status.value}）")
        st.caption(
            f"负责人：{current_ticket.assigned_to or '未分配'} · "
            f"SLA：{sla_format(current_ticket.sla_status)} · "
            f"SLA 截止：{current_ticket.sla_deadline or '—'}"
        )
        if current_ticket.data_quality_status.value == "QUARANTINED":
            st.error(
                "该工单已被数据质量机制隔离，修复前不能参与排序或状态更新。",
                icon=":material/data_alert:",
            )
            for issue in quality_issues:
                st.caption(f"{issue.issue_code}：{issue.message}")
        elif not allowed:
            st.info("当前状态没有可用的后续流转。", icon=":material/info:")
        else:
            with st.form("status_update_form"):
                target = st.selectbox("目标状态", allowed, format_func=status_format)
                note = st.text_input("状态备注", placeholder="可选，建议说明推进原因")
                update = st.form_submit_button(
                    "执行状态流转",
                    type="primary",
                    icon=":material/sync_alt:",
                )
            if update:
                try:
                    with SessionLocal() as session:
                        updated = TicketService(session).update_ticket_status(
                            selected_id,
                            target,
                            note=note or "通过工单管理页面推进",
                            expected_version=current_ticket.version,
                        )
                    st.success(
                        f"{selected_id} 已从 {current_status.value} 更新为 {updated.status.value}，"
                        "状态历史已记录。",
                        icon=":material/check_circle:",
                    )
                    st.rerun()
                except Exception as exc:
                    render_exception("状态更新失败", exc)
