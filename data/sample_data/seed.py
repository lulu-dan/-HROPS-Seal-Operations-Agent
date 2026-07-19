"""完全虚构、可重复执行的 V1.1 样例数据。"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from enums import TicketStatus, TicketType
from models.agent_models import TicketCreate
from services.ticket_service import TicketService


SAMPLE_TICKET_IDS: tuple[str, ...] = tuple(f"TICKET-{number:03d}" for number in range(1, 31))


def _sample_specs(reference: datetime) -> list[dict[str, object]]:
    """构造 30 张虚构工单，覆盖分类、流程状态、SLA 和运营风险。"""

    assignees = ("Olivia Gu", "Noah Han", "Mia Qiao", "Ethan Bai")
    return [
        _spec(1, "合同材料今日临期用印", TicketType.SEAL_CONTRACT, "Alex Chen", TicketStatus.NEW, reference, 2, 6, assignees[0]),
        _spec(2, "任职证明材料待审核", TicketType.SEAL_CERTIFICATE, "Jamie Lee", TicketStatus.PENDING_REVIEW, reference, 5, 30, assignees[1]),
        _spec(3, "合同材料待处理", TicketType.SEAL_CONTRACT, "Taylor Wang", TicketStatus.READY_FOR_PROCESSING, reference, 8, 18, assignees[0]),
        _spec(4, "联系信息变更处理停滞", TicketType.SEAL_CHANGE, "Morgan Liu", TicketStatus.IN_PROGRESS, reference, 54, 20, assignees[2], stale_hours=30),
        _spec(5, "证明材料等待附件", TicketType.SEAL_CERTIFICATE, "Jordan Zhang", TicketStatus.WAITING_FOR_INFORMATION, reference, 78, 72, assignees[1], stale_hours=60, omit=("attachment",)),
        _spec(6, "协议材料已超截止时间", TicketType.SEAL_AGREEMENT, "Casey Xu", TicketStatus.OVERDUE, reference, 120, -12, None, stale_hours=36),
        _spec(7, "其他材料用印已完成", TicketType.SEAL_OTHER, "Robin Zhao", TicketStatus.COMPLETED, reference, 36, 12, assignees[3]),
        _spec(8, "证明材料 SLA 即将到期", TicketType.SEAL_CERTIFICATE, "Drew Lin", TicketStatus.NEW, reference, 20, 28, None),
        _spec(9, "协议类材料处理中", TicketType.SEAL_AGREEMENT, "Avery Sun", TicketStatus.IN_PROGRESS, reference, 50, 30, assignees[3], stale_hours=27),
        _spec(10, "其他事项待处理", TicketType.SEAL_OTHER, "Riley Wu", TicketStatus.READY_FOR_PROCESSING, reference, 12, 24, assignees[2]),
        _spec(11, "合同用印申请待审核", TicketType.SEAL_CONTRACT, "Quinn He", TicketStatus.PENDING_REVIEW, reference, 10, 80, assignees[0]),
        _spec(12, "合同材料等待补充原因", TicketType.SEAL_CONTRACT, "Skyler Gu", TicketStatus.WAITING_FOR_INFORMATION, reference, 96, 60, None, stale_hours=72, omit=("business_reason",)),
        _spec(13, "个人信息变更新建申请", TicketType.SEAL_CHANGE, "Emerson Lu", TicketStatus.NEW, reference, 1, 96, assignees[2]),
        _spec(14, "证明材料用印已完成", TicketType.SEAL_CERTIFICATE, "Hayden Cao", TicketStatus.COMPLETED, reference, 30, 18, assignees[1]),
        _spec(15, "合同材料超期未处理", TicketType.SEAL_CONTRACT, "Parker Ma", TicketStatus.OVERDUE, reference, 84, -8, assignees[0], stale_hours=28),
        _spec(16, "协议材料已就绪", TicketType.SEAL_AGREEMENT, "Reese Tang", TicketStatus.READY_FOR_PROCESSING, reference, 14, 40, assignees[3]),
        _spec(17, "其他事项正常处理", TicketType.SEAL_OTHER, "Finley Shen", TicketStatus.IN_PROGRESS, reference, 6, 100, assignees[2], stale_hours=4),
        _spec(18, "证明材料 SLA 预警待审", TicketType.SEAL_CERTIFICATE, "Rowan Jiang", TicketStatus.PENDING_REVIEW, reference, 19, 16, assignees[1]),
        _spec(19, "变更申请缺少说明", TicketType.SEAL_CHANGE, "Sage Zhou", TicketStatus.WAITING_FOR_INFORMATION, reference, 70, 48, None, stale_hours=54, omit=("change_description",)),
        _spec(20, "其他材料新建未分配", TicketType.SEAL_OTHER, "Kendall Fang", TicketStatus.NEW, reference, 3, 120, None),
        _spec(21, "紧急合同材料待处理", TicketType.SEAL_CONTRACT, "Cameron Yu", TicketStatus.READY_FOR_PROCESSING, reference, 18, 5, assignees[0]),
        _spec(22, "证明材料处理中 SLA 超时", TicketType.SEAL_CERTIFICATE, "Dakota Ren", TicketStatus.IN_PROGRESS, reference, 40, 36, assignees[1], stale_hours=10),
        _spec(23, "协议材料完成记录", TicketType.SEAL_AGREEMENT, "Harper Zhou", TicketStatus.COMPLETED, reference, 52, 20, assignees[3]),
        _spec(24, "变更材料已超期", TicketType.SEAL_CHANGE, "Logan Qiu", TicketStatus.OVERDUE, reference, 76, -4, None, stale_hours=32),
        _spec(25, "其他说明材料待审", TicketType.SEAL_OTHER, "Blake Luo", TicketStatus.PENDING_REVIEW, reference, 7, 150, assignees[2]),
        _spec(26, "协议类新建未分配", TicketType.SEAL_AGREEMENT, "Sydney Feng", TicketStatus.NEW, reference, 4, 55, None),
        _spec(27, "证明材料待执行", TicketType.SEAL_CERTIFICATE, "Reagan Du", TicketStatus.READY_FOR_PROCESSING, reference, 9, 44, assignees[1]),
        _spec(28, "合同材料长时间未更新", TicketType.SEAL_CONTRACT, "Marley Song", TicketStatus.IN_PROGRESS, reference, 62, 60, assignees[0], stale_hours=40),
        _spec(29, "协议材料等待附件", TicketType.SEAL_AGREEMENT, "Terry Peng", TicketStatus.WAITING_FOR_INFORMATION, reference, 82, 52, assignees[3], stale_hours=58, omit=("attachment",)),
        _spec(30, "变更材料处理完成", TicketType.SEAL_CHANGE, "Shawn Dai", TicketStatus.COMPLETED, reference, 28, 20, assignees[2]),
    ]


def _spec(
    number: int,
    title: str,
    ticket_type: TicketType,
    applicant: str,
    status: TicketStatus,
    reference: datetime,
    submitted_hours_ago: int,
    deadline_hours: int | None,
    assigned_to: str | None,
    *,
    stale_hours: int = 0,
    omit: tuple[str, ...] = (),
) -> dict[str, object]:
    """按通用业务类型填入虚构必填字段，omit 用于构造信息缺失场景。"""

    business_fields: dict[str, object | None] = {
        "business_reason": None,
        "attachment": None,
        "certificate_type": None,
        "change_description": None,
    }
    if ticket_type is TicketType.SEAL_CONTRACT:
        business_fields.update(
            business_reason="虚构合同材料需完成内部流程验证",
            attachment=f"demo_contract_{number:03d}.pdf",
        )
    elif ticket_type is TicketType.SEAL_CERTIFICATE:
        business_fields.update(
            certificate_type="虚构员工服务证明",
            attachment=f"demo_certificate_{number:03d}.pdf",
        )
    elif ticket_type is TicketType.SEAL_CHANGE:
        business_fields["change_description"] = "虚构员工服务信息变更说明"
    elif ticket_type is TicketType.SEAL_AGREEMENT:
        business_fields.update(
            business_reason="虚构协议材料需完成流程验证",
            attachment=f"demo_agreement_{number:03d}.pdf",
        )
    else:
        business_fields["business_reason"] = "虚构的其他员工服务事项"

    for field in omit:
        business_fields[field] = None

    return {
        "ticket_id": f"TICKET-{number:03d}",
        "title": title,
        "description": f"虚构样例数据：{title}，用于验证 Agent 与运营规则。",
        "ticket_type": ticket_type,
        "applicant": applicant,
        "employee_id": f"DEMO-{number:04d}",
        **business_fields,
        "assigned_to": assigned_to,
        "submit_time": reference - timedelta(hours=submitted_hours_ago),
        "deadline_hours": deadline_hours,
        "status": status,
        "stale_hours": stale_hours,
        "notes": "完全虚构的项目样例，不代表任何企业真实规则。",
    }


def seed_sample_data(
    session: Session,
    *,
    reset: bool = False,
    reference_time: datetime | None = None,
) -> int:
    """导入缺失的样例工单；重复执行不会产生重复数据。"""

    service = TicketService(session)
    if reset:
        for ticket_id in SAMPLE_TICKET_IDS:
            existing = service.get_ticket(ticket_id, include_history=True)
            if existing is not None:
                session.delete(existing)
        session.commit()

    reference = (reference_time or datetime.now()).replace(microsecond=0)
    created = 0
    for spec in _sample_specs(reference):
        ticket_id = str(spec["ticket_id"])
        if service.get_ticket(ticket_id) is not None:
            continue
        deadline_hours = spec.pop("deadline_hours")
        stale_hours = int(spec.pop("stale_hours"))
        deadline = (
            None
            if deadline_hours is None
            else reference + timedelta(hours=int(deadline_hours))
        )
        ticket = service.create_ticket(
            TicketCreate(**spec, deadline=deadline),
            note="导入 V1.1 虚构样例",
        )
        if stale_hours:
            ticket.last_updated_at = reference - timedelta(hours=stale_hours)
        if ticket.status in {TicketStatus.COMPLETED, TicketStatus.ARCHIVED}:
            ticket.completed_at = reference - timedelta(hours=min(stale_hours, 12))
        session.commit()
        service.recalculate_priority(ticket.ticket_id, now=reference)
        created += 1

    service.refresh_open_snapshot(now=reference)
    return created
