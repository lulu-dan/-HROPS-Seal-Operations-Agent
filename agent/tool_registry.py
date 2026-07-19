"""Tool 注册、参数校验、执行与 OpenAI-compatible schema 导出。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from agent.tools import SealOperationsToolkit
from services.errors import to_public_error


class EmptyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NowArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    now: str | None = Field(default=None, description="可选 ISO 8601 时间；通常省略并使用系统当前时间")


class TicketIdArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_id: str = Field(min_length=1, description="工单编号，例如 TICKET-001")


class SearchTicketsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_type: str | None = Field(
        default=None,
        description=(
            "SEAL_CONTRACT/SEAL_CERTIFICATE/SEAL_CHANGE/SEAL_AGREEMENT/SEAL_OTHER"
        ),
    )
    status: str | None = Field(default=None, description="单个工单状态")
    statuses: list[str] | None = Field(default=None, description="多个工单状态，和 status 二选一")
    priority: str | None = Field(default=None, description="P0/P1/P2/P3")
    applicant: str | None = Field(default=None, description="申请人姓名，可模糊查询")
    assigned_to: str | None = Field(default=None, description="运营负责人，可模糊查询")
    completeness_status: str | None = Field(default=None, description="COMPLETE/INCOMPLETE")
    sla_status: str | None = Field(default=None, description="NORMAL/WARNING/BREACHED")
    date: str | None = Field(default=None, description="提交日期 YYYY-MM-DD")
    date_from: str | None = Field(default=None, description="提交日期范围起点 YYYY-MM-DD")
    date_to: str | None = Field(default=None, description="提交日期范围终点 YYYY-MM-DD")
    open_only: bool = Field(default=False, description="是否排除已完成、归档和取消工单")
    include_quarantined: bool = Field(
        default=False, description="是否包含因数据一致性问题被隔离的工单"
    )


class PriorityArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_id: str | None = Field(default=None, description="指定工单编号；省略则重算全部未完成工单")


class RiskArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_id: str | None = Field(default=None, description="指定工单编号；省略则检查全部未完成工单")
    now: str | None = None


class StatusUpdateArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_id: str = Field(min_length=1)
    new_status: str = Field(
        min_length=1,
        description="目标状态；更新一定由 TicketService 和 StateMachine 校验",
    )
    note: str | None = Field(default=None, max_length=1000)
    expected_version: int | None = Field(
        default=None, ge=1, description="可选乐观锁版本；不一致时拒绝写入"
    )


class StaleArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hours: int = Field(default=24, gt=0, le=24 * 365)
    now: str | None = None


class AssigneeWorkloadArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assigned_to: str | None = Field(default=None, description="指定运营负责人，可模糊匹配")
    unassigned_only: bool = Field(default=False, description="仅返回尚未分配负责人的开放工单")


class ToolExecutionResult(BaseModel):
    name: str
    success: bool
    data: Any = None
    error: str | None = None
    error_code: str | None = None
    trace_id: str | None = None
    retryable: bool = False


class ToolDefinition(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    name: str
    description: str
    args_model: type[BaseModel]
    handler: Callable[..., Any]
    is_write: bool = False

    def openai_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.args_model.model_json_schema(),
            },
        }


TOOL_SPECS: tuple[tuple[str, str, type[BaseModel], bool], ...] = (
    ("get_today_tickets", "获取今天新提交的工单及数量。", NowArgs, False),
    ("get_open_tickets", "获取所有尚未结束的工单。", EmptyArgs, False),
    ("get_ticket_detail", "按 ticket_id 获取一张工单的真实详情。", TicketIdArgs, False),
    (
        "search_tickets",
        "按业务类型、状态、优先级、申请人、负责人、完整性、SLA 或提交日期搜索工单。",
        SearchTicketsArgs,
        False,
    ),
    ("get_ticket_statistics", "获取 Dashboard 使用的当前确定性统计数据。", NowArgs, False),
    ("calculate_ticket_priority", "按规则引擎重新计算一张或全部未完成工单的优先级。", PriorityArgs, True),
    ("detect_ticket_risks", "检测一张或全部未完成工单的风险。", RiskArgs, False),
    ("get_daily_work_plan", "按优先级、风险、截止时间与状态生成确定性今日工作顺序。", NowArgs, False),
    ("update_ticket_status", "按明确用户指令更新状态；服务层会通过状态机并记录历史。", StatusUpdateArgs, True),
    ("get_stale_tickets", "获取超过指定小时数未更新的工单。", StaleArgs, False),
    (
        "get_assignee_workload",
        "统计负责人开放工单工作量，或查询尚未分配负责人的工单。",
        AssigneeWorkloadArgs,
        False,
    ),
)


class ToolRegistry:
    """Agent 能力白名单；Agent 不持有 Repository 或 Session。"""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    @classmethod
    def from_toolkit(cls, toolkit: SealOperationsToolkit) -> "ToolRegistry":
        registry = cls()
        for name, description, args_model, is_write in TOOL_SPECS:
            registry.register(
                name=name,
                description=description,
                args_model=args_model,
                handler=getattr(toolkit, name),
                is_write=is_write,
            )
        return registry

    @classmethod
    def from_services(
        cls,
        ticket_service: Any,
        statistics_service: Any,
        risk_service: Any,
        daily_plan_service: Any,
    ) -> "ToolRegistry":
        return cls.from_toolkit(
            SealOperationsToolkit(
                ticket_service=ticket_service,
                statistics_service=statistics_service,
                risk_service=risk_service,
                daily_plan_service=daily_plan_service,
            )
        )

    @classmethod
    def for_session(cls, session: Any) -> "ToolRegistry":
        """UI/测试的便利工厂；只在组装边界构建 Service。"""
        from repositories.ticket_repository import TicketRepository
        from services.daily_plan_service import DailyPlanService
        from services.risk_service import RiskService
        from services.statistics_service import StatisticsService
        from services.ticket_service import TicketService

        repository = TicketRepository(session)
        return cls.from_services(
            ticket_service=TicketService(session),
            statistics_service=StatisticsService(repository),
            risk_service=RiskService(),
            daily_plan_service=DailyPlanService(),
        )

    def register(
        self,
        name: str,
        description: str,
        args_model: type[BaseModel],
        handler: Callable[..., Any],
        is_write: bool = False,
    ) -> None:
        if name in self._tools:
            raise ValueError(f"Tool 已注册：{name}")
        self._tools[name] = ToolDefinition(
            name=name,
            description=description,
            args_model=args_model,
            handler=handler,
            is_write=is_write,
        )

    @property
    def names(self) -> list[str]:
        return list(self._tools)

    def get(self, name: str) -> ToolDefinition:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise KeyError(f"未知 Tool：{name}") from exc

    def schemas(self) -> list[dict[str, Any]]:
        return [tool.openai_schema() for tool in self._tools.values()]

    def execute(self, name: str, arguments: dict[str, Any] | None = None) -> ToolExecutionResult:
        try:
            tool = self.get(name)
            validated = tool.args_model.model_validate(arguments or {})
            data = tool.handler(**validated.model_dump(exclude_none=True))
            return ToolExecutionResult(name=name, success=True, data=data)
        except Exception as exc:
            public = to_public_error(exc)
            return ToolExecutionResult(
                name=name,
                success=False,
                error=public.message,
                error_code=public.code.value,
                trace_id=public.trace_id,
                retryable=public.retryable,
            )
