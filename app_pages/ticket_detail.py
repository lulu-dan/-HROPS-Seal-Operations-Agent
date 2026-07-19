import pandas as pd
import streamlit as st

from database.db import SessionLocal
from services.ticket_service import TicketService
from ui.common import RISK_LABELS, SLA_LABELS, datetime_format, status_format, type_format
from ui.errors import render_exception


st.title("工单详情")
st.caption("数据库是工单事实来源；状态轨迹来自 TicketStatusHistory。")

try:
    with SessionLocal() as session:
        all_tickets = TicketService(session).search_tickets(include_quarantined=True)
        ticket_ids = [ticket.ticket_id for ticket in all_tickets]
except Exception as exc:
    render_exception("工单列表加载失败", exc)
    st.stop()

if not ticket_ids:
    st.info("数据库中还没有工单。", icon=":material/info:")
else:
    remembered = st.session_state.get("selected_ticket_id")
    default_index = ticket_ids.index(remembered) if remembered in ticket_ids else 0
    selected_id = st.selectbox("工单编号", ticket_ids, index=default_index)
    st.session_state.selected_ticket_id = selected_id

    try:
        with SessionLocal() as session:
            ticket = TicketService(session).get_ticket_detail(selected_id)
            detail = ticket.as_dict()
            quality_issues = TicketService(session).get_data_quality_issues(selected_id)
            history_rows = [
                {
                    "变更时间": item.changed_at.strftime("%Y-%m-%d %H:%M:%S"),
                    "原状态": item.old_status.value if item.old_status else "—",
                    "新状态": item.new_status.value,
                    "备注": item.note or "—",
                }
                for item in ticket.status_history
            ]
    except Exception as exc:
        render_exception("工单详情加载失败", exc)
        st.stop()

    if detail.get("data_quality_status") == "QUARANTINED":
        st.error(
            "该工单当前处于数据隔离状态，不会参与 Agent 运营计算或状态更新。",
            icon=":material/data_alert:",
        )
        for issue in quality_issues:
            st.caption(f"{issue.issue_code}：{issue.message}")

    with st.container(horizontal=True):
        st.metric("当前状态", status_format(detail["status"]), border=True)
        st.metric("优先级", detail["priority"], border=True)
        st.metric("优先级分数", f"{detail['priority_score']:.0f}", border=True)
        st.metric("风险等级", RISK_LABELS[detail["risk_level"]], border=True)
        st.metric(
            "SLA 状态",
            SLA_LABELS.get(detail.get("sla_status"), detail.get("sla_status") or "—"),
            border=True,
        )

    left, right = st.columns(2)
    with left:
        with st.container(border=True):
            st.subheader(detail["title"] or "（标题待补充）")
            st.write(f"**业务类型：** {type_format(detail['ticket_type'])}")
            st.write(f"**申请人：** {detail['applicant'] or '待补充'}")
            st.write(f"**员工编号：** {detail['employee_id'] or '待补充'}")
            st.write(f"**运营负责人：** {detail['assigned_to'] or '未分配'}")
            st.write(f"**提交时间：** {datetime_format(detail['submit_time'])}")
            st.write(f"**业务截止：** {datetime_format(detail['deadline'])}")
            sla_hours = detail.get("sla_hours")
            st.write(f"**SLA 时长：** {f'{sla_hours:g} 小时' if sla_hours else '—'}")
            st.write(f"**SLA 截止：** {datetime_format(detail['sla_deadline'])}")
    with right:
        with st.container(border=True):
            st.subheader("完整性与说明")
            st.write(f"**完整性：** {detail['completeness_status']}")
            missing = "、".join(detail["missing_fields"]) if detail["missing_fields"] else "无"
            st.write(f"**缺失字段：** {missing}")
            st.write(f"**业务原因：** {detail['business_reason'] or '—'}")
            st.write(f"**附件引用：** {detail['attachment'] or '—'}")
            st.write(f"**证明材料类型：** {detail['certificate_type'] or '—'}")
            st.write(f"**变更说明：** {detail['change_description'] or '—'}")
            st.write(f"**描述：** {detail['description'] or '—'}")
            st.write(f"**备注：** {detail['notes'] or '—'}")

    with st.container(border=True):
        st.subheader("状态推进轨迹")
        st.dataframe(pd.DataFrame(history_rows), hide_index=True)
