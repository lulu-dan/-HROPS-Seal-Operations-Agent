from datetime import date, datetime, time
from uuid import uuid4

import streamlit as st

from database.db import SessionLocal
from enums import TicketType
from llm.provider import build_llm_provider
from models.agent_models import TicketCreate
from services.ticket_service import TicketService
from ui.common import type_format
from ui.errors import render_exception


st.title("AI 自然语言创建工单")
st.caption("Natural language → Pydantic 预览 → 人工确认 → 保存。解析动作永远不会直接写数据库。")

source_text = st.text_area(
    "自然语言工单",
    height=130,
    max_chars=5000,
    placeholder=(
        "示例：员工 Alex Chen 申请一张合同类用印工单，要求 2026-07-15 前完成，"
        "业务原因是虚构的员工服务申请，附件为 demo_contract.pdf。"
    ),
)

if st.button("解析并生成预览", type="primary", icon=":material/auto_awesome:"):
    try:
        result = build_llm_provider().parse_ticket(source_text)
        st.session_state.ai_ticket_preview = result.model_dump(mode="json")
        st.session_state.ai_create_idempotency_key = uuid4().hex
    except Exception as exc:
        render_exception("解析失败", exc)

result_data = st.session_state.get("ai_ticket_preview")
if result_data:
    preview = result_data["preview"]
    mode = result_data["parser_mode"]
    st.info(
        f"解析模式：{mode}。尚未保存，必须检查并确认下方字段。",
        icon=":material/fact_check:",
    )
    if result_data.get("warning"):
        st.warning(result_data["warning"], icon=":material/warning:")
    if result_data.get("missing_fields"):
        st.error(
            "解析后仍缺少必填字段：" + ", ".join(result_data["missing_fields"]),
            icon=":material/error:",
        )

    deadline_value = preview.get("deadline")
    parsed_deadline = datetime.fromisoformat(deadline_value) if deadline_value else None
    type_options = list(TicketType)
    inferred_type = preview.get("ticket_type")
    initial_type = TicketType(inferred_type) if inferred_type else None

    with st.form("ai_review_form"):
        st.subheader("人工审核与修正")
        title = st.text_input("工单标题", value=preview.get("title") or "")
        description = st.text_area("工单描述", value=preview.get("description") or "")
        left, right = st.columns(2)
        with left:
            applicant = st.text_input("申请人", value=preview.get("applicant") or "")
            employee_id = st.text_input("员工编号", value=preview.get("employee_id") or "")
            selected_index = type_options.index(initial_type) if initial_type else None
            ticket_type = st.selectbox(
                "业务类型",
                type_options,
                index=selected_index,
                placeholder="请选择业务类型",
                format_func=type_format,
            )
            assigned_to = st.text_input("运营负责人", value=preview.get("assigned_to") or "")
        with right:
            deadline_date = st.date_input(
                "截止日期",
                value=parsed_deadline.date() if parsed_deadline else None,
                min_value=date(2020, 1, 1),
            )
            deadline_time = st.time_input(
                "截止时间",
                value=parsed_deadline.time() if parsed_deadline else time(18, 0),
            )
            sla_hours_text = st.text_input(
                "SLA 时长（小时，可选）",
                value=str(preview.get("sla_hours") or ""),
                placeholder="留空使用虚构类型配置",
            )
        business_left, business_right = st.columns(2)
        with business_left:
            business_reason = st.text_input("业务原因", value=preview.get("business_reason") or "")
            certificate_type = st.text_input(
                "证明材料类型", value=preview.get("certificate_type") or ""
            )
        with business_right:
            attachment = st.text_input("附件引用", value=preview.get("attachment") or "")
            change_description = st.text_input(
                "变更说明", value=preview.get("change_description") or ""
            )
        notes = st.text_area("备注", value=preview.get("notes") or "")
        confirmed = st.checkbox("我已人工核对上述字段，并确认写入虚构项目数据库")
        save = st.form_submit_button("确认并创建", type="primary", icon=":material/save:")

    if save:
        if not confirmed:
            st.error("请先完成并勾选人工确认。", icon=":material/error:")
        else:
            deadline = (
                datetime.combine(deadline_date, deadline_time) if deadline_date is not None else None
            )
            try:
                sla_hours = float(sla_hours_text) if sla_hours_text.strip() else None
                if sla_hours is not None and sla_hours <= 0:
                    raise ValueError("SLA 时长必须大于 0")
                payload = TicketCreate(
                    title=title or None,
                    description=description or None,
                    ticket_type=ticket_type,
                    applicant=applicant or None,
                    employee_id=employee_id or None,
                    business_reason=business_reason or None,
                    attachment=attachment or None,
                    certificate_type=certificate_type or None,
                    change_description=change_description or None,
                    assigned_to=assigned_to or None,
                    sla_hours=sla_hours,
                    deadline=deadline,
                    notes=notes or None,
                    idempotency_key=st.session_state.setdefault(
                        "ai_create_idempotency_key", uuid4().hex
                    ),
                )
                with SessionLocal() as session:
                    ticket = TicketService(session).create_ticket(
                        payload,
                        note=f"AI 解析后由人工确认创建（{mode}）",
                    )
                st.session_state.ai_ticket_preview = None
                st.session_state.ai_create_idempotency_key = uuid4().hex
                st.success(
                    f"已创建 {ticket.ticket_id}；状态 {ticket.status.value}，"
                    f"优先级 {ticket.priority.value}，SLA {ticket.sla_status.value}。",
                    icon=":material/check_circle:",
                )
            except Exception as exc:
                render_exception("创建失败", exc)
