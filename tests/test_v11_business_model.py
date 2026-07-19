from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from enums import CompletenessStatus, SLAStatus, TicketStatus, TicketType
from models.agent_models import TicketCreate
from services.ticket_service import TicketService


def test_ticket_service_persists_v11_business_sla_and_assignee_fields(
    session: Session,
) -> None:
    submit_time = datetime.now().replace(microsecond=0)
    created = TicketService(session).create_ticket(
        TicketCreate(
            ticket_id="TICKET-801",
            title="完全虚构的证明材料类用印工单",
            description="仅用于 V1.1 数据契约验收。",
            ticket_type=TicketType.SEAL_CERTIFICATE,
            applicant="Jamie Lee",
            employee_id="DEMO-0801",
            certificate_type="虚构在职证明",
            attachment="demo-certificate.pdf",
            assigned_to="Avery Ops",
            submit_time=submit_time,
            deadline=submit_time + timedelta(days=3),
        )
    )

    persisted = TicketService(session).get_ticket("TICKET-801")
    assert persisted is not None
    assert created.ticket_type is TicketType.SEAL_CERTIFICATE
    assert persisted.certificate_type == "虚构在职证明"
    assert persisted.attachment == "demo-certificate.pdf"
    assert persisted.assigned_to == "Avery Ops"
    assert persisted.sla_hours == 24.0
    assert persisted.sla_deadline == submit_time + timedelta(hours=24)
    assert persisted.sla_status is SLAStatus.NORMAL
    assert persisted.completeness_status is CompletenessStatus.COMPLETE
    assert persisted.status is TicketStatus.NEW

    serialized = persisted.as_dict()
    assert serialized["sla_status"] == "NORMAL"
    assert serialized["assigned_to"] == "Avery Ops"
    assert serialized["certificate_type"] == "虚构在职证明"
