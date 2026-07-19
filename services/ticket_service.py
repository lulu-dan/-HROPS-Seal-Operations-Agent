from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any, Iterable, Mapping

from sqlalchemy.exc import IntegrityError as SQLAlchemyIntegrityError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from enums import (
    CompletenessStatus,
    DataQualityStatus,
    RiskLevel,
    SLAStatus,
    TicketStatus,
    TicketType,
)
from enums.ticket_status import OPEN_TICKET_STATUSES, TERMINAL_TICKET_STATUSES
from models.agent_models import TicketCreate
from models.status_history import TicketStatusHistory
from models.ticket import SealTicket
from repositories.status_history_repository import StatusHistoryRepository
from repositories.data_quality_repository import DataQualityIssueRepository
from repositories.ticket_repository import TicketRepository
from services.classification_service import ClassificationService
from services.completeness_service import CompletenessService
from services.errors import ConflictError, DataIntegrityError, ResourceNotFoundError
from services.integrity_service import IntegrityIssue, TicketIntegrityService
from services.priority_service import PriorityService
from services.risk_service import RiskService
from services.sla_service import SLAService
from services.state_machine import StateMachine


logger = logging.getLogger("hrops.ticket_service")


class TicketNotFoundError(ResourceNotFoundError):
    pass


class TicketService:
    """工单用例层。

    Tool/UI 只调用此层；事务、规则执行顺序与状态历史均由这里统筹。
    """

    def __init__(
        self,
        session: Session,
        *,
        ticket_repository: TicketRepository | None = None,
        history_repository: StatusHistoryRepository | None = None,
        classification_service: ClassificationService | None = None,
        completeness_service: CompletenessService | None = None,
        priority_service: PriorityService | None = None,
        risk_service: RiskService | None = None,
        sla_service: SLAService | None = None,
        state_machine: StateMachine | None = None,
        integrity_service: TicketIntegrityService | None = None,
        data_quality_repository: DataQualityIssueRepository | None = None,
    ) -> None:
        self.session = session
        self.repository = ticket_repository or TicketRepository(session)
        self.history_repository = history_repository or StatusHistoryRepository(session)
        self.data_quality_repository = data_quality_repository or DataQualityIssueRepository(session)
        self.classification_service = classification_service or ClassificationService()
        self.completeness_service = completeness_service or CompletenessService()
        self.priority_service = priority_service or PriorityService()
        self.risk_service = risk_service or RiskService()
        self.sla_service = sla_service or SLAService()
        self.state_machine = state_machine or StateMachine()
        self.integrity_service = integrity_service or TicketIntegrityService()

    def create_ticket(
        self, data: TicketCreate | Mapping[str, Any], *, note: str = "工单创建"
    ) -> SealTicket:
        payload = data if isinstance(data, TicketCreate) else TicketCreate.model_validate(data)
        ticket_type = payload.ticket_type or self.classification_service.classify(
            payload.title, payload.description
        )
        idempotency_key = (payload.idempotency_key or "").strip() or None
        prepared = payload.model_copy(
            update={"ticket_type": ticket_type, "idempotency_key": idempotency_key}
        )
        self.integrity_service.validate_input(prepared)
        if idempotency_key is not None:
            existing = self.repository.get_by_idempotency_key(idempotency_key)
            if existing is not None:
                if self._matches_idempotent_request(existing, prepared):
                    return existing
                raise ConflictError("幂等键已被另一份不同的创建请求使用")
        completeness = self.completeness_service.check(prepared)
        ticket_id = prepared.ticket_id or self.repository.next_ticket_id()
        if self.repository.exists(ticket_id):
            raise ConflictError(f"工单编号已存在：{ticket_id}")

        current = datetime.now().replace(microsecond=0)
        sla_hours = prepared.sla_hours or self.sla_service.default_hours(ticket_type)
        sla_deadline = prepared.sla_deadline or self.sla_service.calculate_deadline(
            prepared.submit_time,
            ticket_type=ticket_type,
            sla_hours=sla_hours,
        )
        initial_status = prepared.status or TicketStatus.NEW
        if completeness.status is CompletenessStatus.INCOMPLETE:
            initial_status = TicketStatus.WAITING_FOR_INFORMATION
        elif prepared.status is None and prepared.deadline is not None and prepared.deadline < current:
            initial_status = TicketStatus.OVERDUE

        ticket = SealTicket(
            ticket_id=ticket_id,
            title=prepared.title,
            description=prepared.description,
            ticket_type=ticket_type,
            applicant=prepared.applicant,
            employee_id=prepared.employee_id,
            business_reason=prepared.business_reason,
            attachment=prepared.attachment,
            certificate_type=prepared.certificate_type,
            change_description=prepared.change_description,
            assigned_to=prepared.assigned_to,
            submit_time=prepared.submit_time,
            deadline=prepared.deadline,
            sla_hours=sla_hours,
            sla_deadline=sla_deadline,
            sla_status=prepared.sla_status or SLAStatus.NORMAL,
            status=initial_status,
            completeness_status=completeness.status,
            missing_fields=completeness.missing_fields,
            last_updated_at=prepared.submit_time,
            completed_at=(
                prepared.submit_time
                if initial_status in {TicketStatus.COMPLETED, TicketStatus.ARCHIVED}
                else None
            ),
            notes=prepared.notes,
            idempotency_key=idempotency_key,
            data_quality_status=DataQualityStatus.VALID,
        )
        # SLA、完整性、风险和优先级均由确定性服务统一计算，LLM 不参与数值判断。
        self._apply_assessment(ticket, now=current)

        try:
            self.repository.add(ticket)
            self.history_repository.add_transition(
                ticket_id=ticket.ticket_id,
                old_status=None,
                new_status=ticket.status,
                note=note,
                changed_at=ticket.submit_time,
            )
            self.session.commit()
            self.session.refresh(ticket)
        except SQLAlchemyIntegrityError as exc:
            self.session.rollback()
            raise ConflictError("工单编号或幂等键发生冲突，请刷新后重试") from exc
        except SQLAlchemyError:
            self.session.rollback()
            raise
        return ticket

    def get_ticket(self, ticket_id: str, *, include_history: bool = False) -> SealTicket | None:
        return self.repository.get_by_ticket_id(ticket_id, include_history=include_history)

    def get_ticket_detail(self, ticket_id: str) -> SealTicket:
        self.refresh_open_snapshot()
        ticket = self.get_ticket(ticket_id, include_history=True)
        if ticket is None:
            raise TicketNotFoundError(f"未找到工单：{ticket_id}")
        return ticket

    def list_today(self, *, now: datetime | None = None) -> list[SealTicket]:
        self.refresh_open_snapshot(now=now)
        return self.repository.get_today_tickets(now)

    def get_today_tickets(self, *, now: datetime | None = None) -> list[SealTicket]:
        return self.list_today(now=now)

    def list_open(self, *, now: datetime | None = None) -> list[SealTicket]:
        return self.refresh_open_snapshot(now=now)

    def get_open_tickets(self, *, now: datetime | None = None) -> list[SealTicket]:
        return self.list_open(now=now)

    def list_archived(self) -> list[SealTicket]:
        return self.repository.list_archived()

    def search_tickets(
        self,
        *,
        ticket_type: TicketType | str | None = None,
        status: TicketStatus | str | None = None,
        statuses: Iterable[TicketStatus | str] | None = None,
        priority: str | None = None,
        applicant: str | None = None,
        assigned_to: str | None = None,
        completeness_status: CompletenessStatus | str | None = None,
        sla_status: SLAStatus | str | None = None,
        date_from: date | datetime | None = None,
        date_to: date | datetime | None = None,
        exclude_statuses: Iterable[TicketStatus | str] | None = None,
        include_quarantined: bool = False,
    ) -> list[SealTicket]:
        self.refresh_open_snapshot()
        return self.repository.search(
            ticket_type=ticket_type,
            status=status,
            statuses=statuses,
            priority=priority,
            applicant=applicant,
            assigned_to=assigned_to,
            completeness_status=completeness_status,
            sla_status=sla_status,
            date_from=date_from,
            date_to=date_to,
            exclude_statuses=exclude_statuses,
            include_quarantined=include_quarantined,
        )

    def update_ticket_status(
        self,
        ticket_id: str,
        new_status: TicketStatus | str,
        *,
        note: str | None = None,
        expected_version: int | None = None,
    ) -> SealTicket:
        if note is not None and len(note) > 1000:
            raise ValueError("状态备注不能超过 1000 个字符")
        self.refresh_open_snapshot()
        ticket = self.repository.get_by_ticket_id(ticket_id)
        if ticket is None:
            raise TicketNotFoundError(f"未找到工单：{ticket_id}")
        if ticket.data_quality_status is DataQualityStatus.QUARANTINED:
            raise DataIntegrityError(
                f"工单 {ticket_id} 已因数据一致性问题被隔离，修复前不能更新状态"
            )
        if expected_version is not None and ticket.version != expected_version:
            raise ConflictError(
                f"工单 {ticket_id} 已被其他操作更新，请刷新后重试"
            )
        try:
            self.integrity_service.validate_persisted(ticket)
            target = TicketStatus(new_status)
            if target in {TicketStatus.READY_FOR_PROCESSING, TicketStatus.IN_PROGRESS}:
                completeness = self.completeness_service.check(ticket)
                ticket.completeness_status = completeness.status
                ticket.missing_fields = completeness.missing_fields
                if completeness.status is CompletenessStatus.INCOMPLETE:
                    raise ValueError(
                        "工单信息不完整，不能进入待处理或处理中状态："
                        + ", ".join(completeness.missing_fields)
                    )
            self.state_machine.transition(
                ticket,
                target,
                self.history_repository,
                note=note,
            )
            self._apply_assessment(ticket)
            self.repository.save(ticket)
            self.session.commit()
            self.session.refresh(ticket)
        except StaleDataError as exc:
            self.session.rollback()
            raise ConflictError(
                f"工单 {ticket_id} 已被其他操作更新，请刷新后重试"
            ) from exc
        except Exception:
            self.session.rollback()
            raise
        return ticket

    def recalculate_priority(self, ticket_id: str, *, now: datetime | None = None) -> SealTicket:
        ticket = self._require_ticket(ticket_id)
        self._ensure_operational(ticket)
        try:
            self.integrity_service.validate_persisted(ticket)
            self._apply_assessment(ticket, now=now)
            self.repository.save(ticket)
            self.session.commit()
            self.session.refresh(ticket)
        except Exception:
            self.session.rollback()
            raise
        return ticket

    def refresh_ticket_assessment(
        self, ticket_id: str, *, now: datetime | None = None
    ) -> SealTicket:
        ticket = self._require_ticket(ticket_id)
        self._ensure_operational(ticket)
        try:
            self.integrity_service.validate_persisted(ticket)
            completeness = self.completeness_service.check(ticket)
            ticket.completeness_status = completeness.status
            ticket.missing_fields = completeness.missing_fields
            self._apply_assessment(ticket, now=now)
            self.repository.save(ticket)
            self.session.commit()
            self.session.refresh(ticket)
        except Exception:
            self.session.rollback()
            raise
        return ticket

    def get_stale_tickets(
        self, *, hours: int = 24, now: datetime | None = None
    ) -> list[SealTicket]:
        if hours <= 0:
            raise ValueError("hours 必须大于 0")
        self.refresh_open_snapshot(now=now)
        return self.repository.get_stale_tickets(hours=hours, now=now)

    def mark_overdue_tickets(self, *, now: datetime | None = None) -> list[SealTicket]:
        current = now or datetime.now()
        candidates = [
            ticket
            for ticket in self.repository.get_due_before(current)
            if ticket.status in OPEN_TICKET_STATUSES
            and ticket.status is not TicketStatus.OVERDUE
            and ticket.deadline is not None
            and ticket.deadline < current
        ]
        changed: list[SealTicket] = []
        try:
            for ticket in candidates:
                self.state_machine.transition(
                    ticket,
                    TicketStatus.OVERDUE,
                    self.history_repository,
                    note="系统检测到截止时间已过",
                    changed_at=current,
                )
                self._apply_assessment(ticket, now=current)
                self.repository.save(ticket)
                changed.append(ticket)
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        return changed

    def refresh_open_snapshot(self, *, now: datetime | None = None) -> list[SealTicket]:
        """逐张刷新运营快照；异常工单隔离后不阻断其他工单。

        这里有意使用独立的小事务。单张异常会写入 DataQualityIssue 并标记为
        QUARANTINED；正常工单继续刷新，避免一条脏数据拖垮整个 Dashboard。
        """

        current = (now or datetime.now()).replace(microsecond=0)
        ticket_ids = self.repository.get_open_ticket_ids(include_quarantined=True)
        for ticket_id in ticket_ids:
            ticket = self.repository.get_by_ticket_id(ticket_id)
            if ticket is None:
                continue
            try:
                report = self.integrity_service.inspect(ticket)
                if not report.is_valid:
                    self._quarantine_ticket(ticket, report.issues, detected_at=current)
                    self.session.commit()
                    continue

                if (
                    ticket.deadline is not None
                    and ticket.deadline < current
                    and ticket.status is not TicketStatus.OVERDUE
                ):
                    self.state_machine.transition(
                        ticket,
                        TicketStatus.OVERDUE,
                        self.history_repository,
                        note="系统刷新运营快照时检测到截止时间已过",
                        changed_at=current,
                    )
                self._apply_assessment(ticket, now=current)
                ticket.data_quality_status = DataQualityStatus.VALID
                self.data_quality_repository.resolve_open_for_ticket(
                    ticket.ticket_id, resolved_at=current
                )
                self.repository.save(ticket)
                self.session.commit()
            except StaleDataError:
                self.session.rollback()
                logger.warning("snapshot_conflict ticket_id=%s", ticket_id)
            except Exception:
                self.session.rollback()
                logger.exception("snapshot_refresh_failed ticket_id=%s", ticket_id)
                self._quarantine_after_refresh_failure(ticket_id, detected_at=current)

        # 重新查询时默认排除已隔离工单，防止 Agent 基于异常数据排序或写入。
        return self.repository.get_open_tickets()

    def recalculate_all_open(self, *, now: datetime | None = None) -> list[SealTicket]:
        tickets = self.repository.get_open_tickets()
        try:
            for ticket in tickets:
                self._apply_assessment(ticket, now=now)
                self.repository.save(ticket)
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        return tickets

    def get_status_history(self, ticket_id: str) -> list[TicketStatusHistory]:
        self._require_ticket(ticket_id)
        return self.history_repository.list_for_ticket(ticket_id)

    def get_quarantined_tickets(self) -> list[SealTicket]:
        return self.repository.list_quarantined()

    def get_data_quality_issues(self, ticket_id: str | None = None) -> list[Any]:
        return self.data_quality_repository.list_open(ticket_id)

    def _require_ticket(self, ticket_id: str) -> SealTicket:
        ticket = self.repository.get_by_ticket_id(ticket_id)
        if ticket is None:
            raise TicketNotFoundError(f"未找到工单：{ticket_id}")
        return ticket

    @staticmethod
    def _matches_idempotent_request(ticket: SealTicket, payload: TicketCreate) -> bool:
        comparable_fields = (
            "title",
            "description",
            "ticket_type",
            "applicant",
            "employee_id",
            "business_reason",
            "attachment",
            "certificate_type",
            "change_description",
            "assigned_to",
            "deadline",
            "notes",
        )
        if payload.ticket_id is not None and payload.ticket_id != ticket.ticket_id:
            return False
        return all(getattr(ticket, field) == getattr(payload, field) for field in comparable_fields)

    @staticmethod
    def _ensure_operational(ticket: SealTicket) -> None:
        if ticket.data_quality_status is DataQualityStatus.QUARANTINED:
            raise DataIntegrityError(
                f"工单 {ticket.ticket_id} 已因数据一致性问题被隔离，修复前不能参与运营计算"
            )

    def _quarantine_ticket(
        self,
        ticket: SealTicket,
        issues: Iterable[IntegrityIssue],
        *,
        detected_at: datetime,
    ) -> None:
        ticket.data_quality_status = DataQualityStatus.QUARANTINED
        self.repository.save(ticket)
        for issue in issues:
            self.data_quality_repository.record(
                ticket_id=ticket.ticket_id,
                issue_code=issue.code,
                severity=issue.severity,
                message=issue.message,
                detected_at=detected_at,
            )

    def _quarantine_after_refresh_failure(
        self, ticket_id: str, *, detected_at: datetime
    ) -> None:
        try:
            ticket = self.repository.get_by_ticket_id(ticket_id)
            if ticket is None:
                return
            issue = IntegrityIssue(
                "SNAPSHOT_REFRESH_FAILED",
                "运营快照刷新失败，已隔离并等待人工检查",
                "CRITICAL",
            )
            self._quarantine_ticket(ticket, (issue,), detected_at=detected_at)
            self.session.commit()
        except Exception:
            self.session.rollback()
            logger.exception("snapshot_quarantine_failed ticket_id=%s", ticket_id)

    def _apply_assessment(self, ticket: SealTicket, *, now: datetime | None = None) -> None:
        completeness = self.completeness_service.check(ticket)
        ticket.completeness_status = completeness.status
        ticket.missing_fields = completeness.missing_fields
        self.sla_service.apply(ticket, now=now)
        if ticket.status in TERMINAL_TICKET_STATUSES:
            ticket.risk_level = RiskLevel.LOW
        else:
            ticket.risk_level = self.risk_service.highest_risk_level(ticket, now=now)
        result = self.priority_service.calculate(ticket, now=now)
        ticket.priority_score = result.score
        ticket.priority = result.priority
        if ticket.status not in TERMINAL_TICKET_STATUSES:
            # 优先级回写后再次检查“高优先级未开始”风险。
            ticket.risk_level = self.risk_service.highest_risk_level(ticket, now=now)
