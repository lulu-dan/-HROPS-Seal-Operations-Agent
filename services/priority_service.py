from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Iterable

from pydantic import BaseModel, ConfigDict, Field, model_validator

from config.settings import PROJECT_ROOT
from enums import CompletenessStatus, Priority, RiskLevel, SLAStatus, TicketStatus, TicketType
from enums.ticket_status import OPEN_TICKET_STATUSES
from models.agent_models import PriorityResult, TicketRisk
from models.ticket import SealTicket
from services._time import comparable_now


class PriorityRules(BaseModel):
    """启动时验证规则文件，避免坏配置在运行中产生静默错误。"""

    model_config = ConfigDict(extra="forbid")

    overdue: float = Field(ge=0)
    deadline_within_1_day: float = Field(ge=0)
    deadline_within_2_days: float = Field(ge=0)
    deadline_within_7_days: float = Field(ge=0)
    sla_breached: float = Field(ge=0)
    sla_warning: float = Field(ge=0)
    waiting_at_least_3_days: float = Field(ge=0)
    waiting_at_least_1_day: float = Field(ge=0)
    risk_high: float = Field(ge=0)
    risk_critical: float = Field(ge=0)
    status_blocked: float = Field(ge=0)
    high_priority_not_started: float = Field(ge=0)
    business_type_weights: dict[TicketType, float]
    thresholds: dict[Priority, float]

    @model_validator(mode="after")
    def validate_complete_and_monotonic(self) -> "PriorityRules":
        if set(self.business_type_weights) != set(TicketType):
            raise ValueError("business_type_weights 必须覆盖全部 TicketType")
        if set(self.thresholds) != set(Priority):
            raise ValueError("thresholds 必须覆盖 P0/P1/P2/P3")
        if any(value < 0 for value in self.business_type_weights.values()):
            raise ValueError("business_type_weights 不能包含负数")
        if any(value < 0 for value in self.thresholds.values()):
            raise ValueError("优先级阈值不能包含负数")
        values = [self.thresholds[item] for item in (Priority.P0, Priority.P1, Priority.P2, Priority.P3)]
        if values != sorted(values, reverse=True):
            raise ValueError("优先级阈值必须满足 P0 >= P1 >= P2 >= P3")
        return self


class PriorityService:
    def __init__(self, rules_path: Path | None = None) -> None:
        path = rules_path or PROJECT_ROOT / "config" / "priority_rules.json"
        self.rules = PriorityRules.model_validate_json(path.read_text(encoding="utf-8"))

    def calculate(
        self,
        ticket: SealTicket,
        *,
        risks: Iterable[TicketRisk] | None = None,
        risk_level: RiskLevel | None = None,
        now: datetime | None = None,
    ) -> PriorityResult:
        score = 0.0
        explanations: list[str] = []
        current = comparable_now(
            ticket.deadline or ticket.sla_deadline or ticket.submit_time,
            now,
        )

        if ticket.deadline is not None and ticket.status in OPEN_TICKET_STATUSES:
            hours_to_deadline = (ticket.deadline - current).total_seconds() / 3600
            if hours_to_deadline < 0:
                score += self._value("overdue")
                explanations.append("已超过截止时间：+100")
            elif hours_to_deadline <= 24:
                value = self._value("deadline_within_1_day")
                score += value
                explanations.append(f"24 小时内到期：+{value:g}")
            elif hours_to_deadline <= 48:
                value = self._value("deadline_within_2_days")
                score += value
                explanations.append(f"48 小时内到期：+{value:g}")
            elif hours_to_deadline <= 24 * 7:
                value = self._value("deadline_within_7_days")
                score += value
                explanations.append(f"7 天内到期：+{value:g}")

        if ticket.status in OPEN_TICKET_STATUSES:
            sla_status = ticket.sla_status
            if ticket.sla_deadline is not None:
                hours_to_sla = (ticket.sla_deadline - current).total_seconds() / 3600
                if hours_to_sla < 0:
                    sla_status = SLAStatus.BREACHED
                elif hours_to_sla <= 6:
                    sla_status = SLAStatus.WARNING
                else:
                    sla_status = SLAStatus.NORMAL
            if sla_status is SLAStatus.BREACHED:
                value = self._value("sla_breached")
                score += value
                explanations.append(f"已超过虚构 SLA：+{value:g}")
            elif sla_status is SLAStatus.WARNING:
                value = self._value("sla_warning")
                score += value
                explanations.append(f"虚构 SLA 将在 6 小时内到期：+{value:g}")

        waiting_days = max(0.0, (current - ticket.submit_time).total_seconds() / 86400)
        if waiting_days >= 3:
            value = self._value("waiting_at_least_3_days")
            score += value
            explanations.append(f"已等待 {waiting_days:.1f} 天：+{value:g}")
        elif waiting_days >= 1:
            value = self._value("waiting_at_least_1_day")
            score += value
            explanations.append(f"已等待 {waiting_days:.1f} 天：+{value:g}")

        effective_risk = risk_level or ticket.risk_level
        if risks:
            effective_risk = max((risk.risk_level for risk in risks), key=lambda level: level.rank)
        if effective_risk is RiskLevel.CRITICAL:
            value = self._value("risk_critical")
            score += value
            explanations.append(f"存在严重风险：+{value:g}")
        elif effective_risk is RiskLevel.HIGH:
            value = self._value("risk_high")
            score += value
            explanations.append(f"存在高风险：+{value:g}")

        if ticket.status is TicketStatus.BLOCKED:
            value = self._value("status_blocked")
            score += value
            explanations.append(f"工单被阻塞：+{value:g}")

        if ticket.ticket_type is not None:
            type_weight = self.rules.business_type_weights.get(ticket.ticket_type, 0)
            if type_weight:
                score += type_weight
                explanations.append(
                    f"{ticket.ticket_type.value} 虚构业务类型权重：+{type_weight:g}"
                )

        if ticket.completeness_status is CompletenessStatus.INCOMPLETE:
            explanations.append("信息不完整：保留评分，但工作计划会置于补充信息队列")

        return PriorityResult(
            score=score,
            priority=self._priority_for_score(score),
            explanations=explanations or ["未命中加分规则"],
        )

    def calculate_priority(self, ticket: SealTicket, **kwargs: object) -> PriorityResult:
        return self.calculate(ticket, **kwargs)

    def _value(self, key: str) -> float:
        return float(getattr(self.rules, key))

    def _priority_for_score(self, score: float) -> Priority:
        for priority in (Priority.P0, Priority.P1, Priority.P2, Priority.P3):
            if score >= self.rules.thresholds[priority]:
                return priority
        return Priority.P3
