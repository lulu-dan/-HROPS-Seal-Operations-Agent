from datetime import date, datetime, time, timedelta
from uuid import uuid4

import streamlit as st

from database.db import SessionLocal
from enums import TicketType
from models.agent_models import TicketCreate
from services.ticket_service import TicketService
from ui.common import type_format
from ui.errors import render_exception


st.title("创建工单")
st.caption("结构化表单会进入 Pydantic → Ticket Service → 完整性/优先级规则 → SQLite。")
st.session_state.setdefault("structured_create_idempotency_key", uuid4().hex)

with st.form("structured_ticket_form"):
    title = st.text_input("工单标题", placeholder="例如：Jamie Lee 合同材料用印工单")
    description = st.text_area("工单描述", placeholder="只填写虚构业务信息")
    left, right = st.columns(2)
    with left:
        applicant = st.text_input("申请人", placeholder="例如：Jamie Lee")
        employee_id = st.text_input("员工编号", placeholder="例如：EMP-1001")
        ticket_type = st.selectbox("业务类型", list(TicketType), format_func=type_format)
        assigned_to = st.text_input("运营负责人", placeholder="例如：Olivia Gu；留空表示未分配")
    with right:
        submit_date = st.date_input("提交日期", value=date.today())
        submit_time = st.time_input("提交时间", value=datetime.now().replace(second=0).time())
        deadline_date = st.date_input("截止日期", value=date.today() + timedelta(days=2))
        deadline_time = st.time_input("截止时间", value=time(18, 0))
        sla_hours_text = st.text_input(
            "SLA 时长（小时，可选）",
            placeholder="留空则使用项目的虚构类型配置",
        )

    st.markdown("**业务完整性字段**")
    st.caption("下列字段仅为当前项目的虚构规则；附件字段只保存虚构文件引用，不上传真实文件。")
    business_left, business_right = st.columns(2)
    with business_left:
        business_reason = st.text_input("业务原因", placeholder="合同、协议和其他事项的虚构必填项")
        certificate_type = st.text_input("证明材料类型", placeholder="证明材料类用印的虚构必填项")
    with business_right:
        attachment = st.text_input("附件引用", placeholder="例如：demo_contract_v1.pdf")
        change_description = st.text_input("变更说明", placeholder="信息变更类用印的虚构必填项")
    notes = st.text_area("备注", placeholder="可选")
    submitted = st.form_submit_button("创建工单", type="primary", icon=":material/save:")

if submitted:
    try:
        sla_hours = float(sla_hours_text) if sla_hours_text.strip() else None
        if sla_hours is not None and sla_hours <= 0:
            raise ValueError("SLA 时长必须大于 0")
        payload = TicketCreate(
            title=title or None,
            description=description or None,
            applicant=applicant or None,
            employee_id=employee_id or None,
            ticket_type=ticket_type,
            business_reason=business_reason or None,
            attachment=attachment or None,
            certificate_type=certificate_type or None,
            change_description=change_description or None,
            assigned_to=assigned_to or None,
            sla_hours=sla_hours,
            submit_time=datetime.combine(submit_date, submit_time),
            deadline=datetime.combine(deadline_date, deadline_time),
            notes=notes or None,
            idempotency_key=st.session_state.structured_create_idempotency_key,
        )
        with SessionLocal() as session:
            ticket = TicketService(session).create_ticket(payload, note="通过结构化表单创建")
        if ticket.missing_fields:
            st.warning(
                f"工单 {ticket.ticket_id} 已创建，但缺少：{', '.join(ticket.missing_fields)}；"
                "已进入等待补充状态。",
                icon=":material/warning:",
            )
        else:
            st.success(
                f"工单 {ticket.ticket_id} 已创建，优先级为 {ticket.priority.value} "
                f"（{ticket.priority_score:.0f} 分），SLA 状态为 {ticket.sla_status.value}。",
                icon=":material/check_circle:",
            )
        st.session_state.structured_create_idempotency_key = uuid4().hex
    except Exception as exc:
        render_exception("创建失败", exc)
