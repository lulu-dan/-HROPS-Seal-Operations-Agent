"""单 Agent：通过 Tool Registry 读取/修改真实工单状态。"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from agent.tool_registry import ToolExecutionResult, ToolRegistry
from llm.provider import LLMProvider, build_llm_provider
from prompts.agent_system_prompt import AGENT_SYSTEM_PROMPT


class AgentResponse(BaseModel):
    answer: str
    tools_used: list[str] = Field(default_factory=list)
    tool_results: list[ToolExecutionResult] = Field(default_factory=list)
    mode: str
    success: bool = True
    process_steps: list[str] = Field(default_factory=list)


class SealOperationsAgent:
    """透明单 Agent；LLM 负责语言与选工具，Tool 负责所有业务事实。"""

    def __init__(
        self,
        tool_registry: ToolRegistry,
        llm_provider: LLMProvider | None = None,
        max_tool_rounds: int = 5,
    ) -> None:
        self.registry = tool_registry
        self.provider = llm_provider or build_llm_provider()
        self.max_tool_rounds = max_tool_rounds

    @classmethod
    def for_session(
        cls,
        session: Any,
        llm_provider: LLMProvider | None = None,
    ) -> "SealOperationsAgent":
        return cls(ToolRegistry.for_session(session), llm_provider=llm_provider)

    def chat(self, question: str) -> AgentResponse:
        prompt = question.strip()
        if not prompt:
            return AgentResponse(
                answer="请输入要查询或处理的工单问题。",
                mode=self.provider.mode,
                success=False,
            )
        if len(prompt) > 4000:
            return AgentResponse(
                answer="问题长度不能超过 4000 个字符，请缩短后重试。",
                mode=self.provider.mode,
                success=False,
            )
        if not self.provider.available:
            response = self._deterministic_chat(prompt)
        else:
            response = self._llm_chat(prompt)
        response.process_steps = self._build_process_steps(prompt, response)
        return response

    def run(self, question: str) -> AgentResponse:
        """为脚本和测试保留的直观别名。"""
        return self.chat(question)

    def _llm_chat(self, question: str) -> AgentResponse:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": AGENT_SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ]
        tools_used: list[str] = []
        results: list[ToolExecutionResult] = []
        status_update_executed = False

        try:
            for _ in range(self.max_tool_rounds):
                completion = self.provider.complete(messages, tools=self.registry.schemas())
                if not completion.tool_calls:
                    # 数据库问题必须留下至少一次 Tool 观测；否则使用安全确定性路由。
                    if self._looks_like_operations_query(question) and not results:
                        return self._deterministic_chat(question, mode=self.provider.mode)
                    return AgentResponse(
                        answer=completion.content or self._summarize_results(results),
                        tools_used=tools_used,
                        tool_results=results,
                        mode=self.provider.mode,
                        success=all(item.success for item in results),
                    )

                messages.append(
                    completion.raw_assistant_message
                    or {"role": "assistant", "content": completion.content}
                )
                for call in completion.tool_calls:
                    if call.name == "update_ticket_status":
                        if status_update_executed:
                            result = ToolExecutionResult(
                                name=call.name,
                                success=False,
                                error="一次用户请求最多执行一次状态更新，重复写操作已拒绝。",
                            )
                        else:
                            result = self._execute_guarded_status_update(
                                question,
                                call.arguments,
                            )
                            status_update_executed = result.success
                    else:
                        result = self.registry.execute(call.name, call.arguments)
                    tools_used.append(call.name)
                    results.append(result)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.id,
                            "content": json.dumps(
                                result.model_dump(mode="json"),
                                ensure_ascii=False,
                            ),
                        }
                    )
        except Exception:
            # Tool 已执行后绝不能重新路由，否则写操作可能被重放。
            if results:
                return AgentResponse(
                    answer=(
                        "LLM Provider 在生成最终总结时不可用；已保留本次 Tool 的真实执行结果。\n\n"
                        + self._summarize_results(results)
                    ),
                    tools_used=tools_used,
                    tool_results=results,
                    mode=self.provider.mode,
                    success=all(item.success for item in results),
                )
            # 尚未执行 Tool 时才允许降级到确定性路由。
            fallback = self._deterministic_chat(question, mode="mock")
            fallback.answer = f"LLM Provider 暂不可用，已切换确定性模式。\n\n{fallback.answer}"
            return fallback

        return AgentResponse(
            answer=self._summarize_results(results),
            tools_used=tools_used,
            tool_results=results,
            mode=self.provider.mode,
            success=all(item.success for item in results),
        )

    def _deterministic_chat(self, question: str, mode: str = "mock") -> AgentResponse:
        calls = self._route(question)
        if not calls:
            return AgentResponse(
                answer=(
                    "当前为无 API Key 的确定性有限模式。我可以查询今日/未完成工单、统计、风险、"
                    "SLA、负责人工作量、工作计划、久未更新工单和工单详情，也可按明确指令更新状态。"
                ),
                mode=mode,
                success=False,
            )
        results = [self.registry.execute(name, arguments) for name, arguments in calls]
        return AgentResponse(
            answer=self._answer_for_route(question, results),
            tools_used=[name for name, _ in calls],
            tool_results=results,
            mode=mode,
            success=all(result.success for result in results),
        )

    def _route(self, question: str) -> list[tuple[str, dict[str, Any]]]:
        normalized = question.lower().strip()
        ticket_id = self._extract_ticket_id(question)

        if self._is_explicit_update(question) and ticket_id:
            status = self._target_status(question)
            if status:
                return [("update_ticket_status", {"ticket_id": ticket_id, "new_status": status})]

        if ticket_id and any(
            word in normalized for word in ("查询", "查一下", "哪里", "详情", "状态", "进度", "推进")
        ):
            return [("get_ticket_detail", {"ticket_id": ticket_id})]

        if any(word in normalized for word in ("处理顺序", "工作计划", "安排今天", "今日计划")):
            return [("get_daily_work_plan", {})]

        if any(word in normalized for word in ("优先关注", "需要重点关注")):
            return [
                ("get_open_tickets", {}),
                ("detect_ticket_risks", {}),
                ("get_daily_work_plan", {}),
            ]

        if any(word in normalized for word in ("缺少信息", "信息缺失", "缺信息", "资料不完整")):
            return [
                (
                    "search_tickets",
                    {
                        "status": "WAITING_FOR_INFORMATION",
                        "completeness_status": "INCOMPLETE",
                    },
                )
            ]

        if "sla" in normalized and any(
            word in normalized for word in ("超过", "超期", "风险", "即将", "哪些", "查询")
        ):
            return [("detect_ticket_risks", {"ticket_id": ticket_id} if ticket_id else {})]

        if any(word in normalized for word in ("最优先", "优先处理", "最需要优先")):
            return [
                ("calculate_ticket_priority", {}),
                ("detect_ticket_risks", {}),
                ("get_daily_work_plan", {}),
            ]

        if any(word in normalized for word in ("最危险", "风险", "即将到期", "已超期", "超期")):
            return [("detect_ticket_risks", {"ticket_id": ticket_id} if ticket_id else {})]

        stale_match = re.search(r"(?:超过|已经超过)\s*(\d+)\s*(小时|天).*?(?:未更新|没有更新|没更新)", question)
        chinese_stale_match = re.search(
            r"(?:超过|已经超过)\s*([一二两三四五六七])\s*天.*?(?:未更新|没有更新|没更新)",
            question,
        )
        if stale_match or chinese_stale_match or any(word in normalized for word in ("长时间未更新", "久未更新")):
            hours = 24
            if stale_match:
                value = int(stale_match.group(1))
                hours = value * 24 if stale_match.group(2) == "天" else value
            elif chinese_stale_match:
                chinese_numbers = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7}
                hours = chinese_numbers[chinese_stale_match.group(1)] * 24
            return [("get_stale_tickets", {"hours": hours})]

        if any(word in normalized for word in ("没有负责人", "未分配负责人", "无人负责", "尚未分配")):
            return [("get_assignee_workload", {"unassigned_only": True})]

        if any(word in normalized for word in ("负责多少工单", "负责人工作量", "任务量", "名下工单")):
            assigned_to = self._extract_assignee(question)
            arguments = {"assigned_to": assigned_to} if assigned_to else {}
            return [("get_assignee_workload", arguments)]

        if any(word in normalized for word in ("整体工作量", "统计", "整体进度", "当前进度")):
            return [("get_ticket_statistics", {})]

        ticket_type = self._ticket_type(question)
        if ticket_type:
            args: dict[str, Any] = {"ticket_type": ticket_type}
            if "今天" in normalized:
                args["date"] = datetime.now().date().isoformat()
            if any(word in normalized for word in ("没有完成", "没完成", "未完成", "还有")):
                args["open_only"] = True
            return [("search_tickets", args)]

        if "上午" in normalized and any(word in normalized for word in ("没有开始", "没开始", "未开始")):
            return [
                (
                    "search_tickets",
                    {
                        "date": datetime.now().date().isoformat(),
                        "statuses": ["NEW", "PENDING_REVIEW", "READY_FOR_PROCESSING"],
                    },
                )
            ]

        if "今天" in normalized and any(word in normalized for word in ("多少", "一共", "哪些", "新增")):
            return [("get_today_tickets", {})]

        if any(word in normalized for word in ("未完成", "待处理", "开放工单", "还有多少")):
            return [("get_open_tickets", {})]

        return []

    def _answer_for_route(
        self,
        question: str,
        results: list[ToolExecutionResult],
    ) -> str:
        failed = [result for result in results if not result.success]
        if failed:
            return "操作未完成：" + "；".join(result.error or "未知错误" for result in failed)
        final = results[-1]
        data = final.data if isinstance(final.data, dict) else {"result": final.data}

        if final.name == "update_ticket_status":
            ticket = data.get("ticket", {})
            return f"已通过状态机更新 {ticket.get('ticket_id', '')}，当前状态：{ticket.get('status', '未知')}。"
        if final.name == "get_ticket_detail":
            if not data.get("found"):
                return f"未找到工单 {data.get('ticket_id', '')}。"
            ticket = data.get("ticket", {})
            return self._format_ticket_detail(ticket)
        if final.name == "get_ticket_statistics":
            return "当前工单统计：\n" + "\n".join(
                f"- {key}: {value}" for key, value in data.items()
            )
        if final.name == "detect_ticket_risks":
            risks = list(data.get("risks", []))
            if "sla" in question.lower():
                risks = [risk for risk in risks if str(risk.get("risk_type", "")).startswith("SLA_")]
            if not risks:
                if "sla" in question.lower():
                    return "当前未检测到 SLA 即将到期或已超期的开放工单。"
                return "当前未检测到符合规则的风险工单。"
            ranks = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
            risks.sort(
                key=lambda risk: -ranks.get(str(risk.get("risk_level", "LOW")), 0)
            )
            if any(word in question for word in ("最高", "最危险")):
                highest_rank = ranks.get(str(risks[0].get("risk_level", "LOW")), 0)
                risks = [
                    risk
                    for risk in risks
                    if ranks.get(str(risk.get("risk_level", "LOW")), 0) == highest_rank
                ]
            lines = [f"当前检测到 {len(risks)} 条风险："]
            lines.extend(
                f"- {risk.get('ticket_id', '未知')} | {risk.get('risk_level', '')} | {risk.get('reason', '')}"
                for risk in risks
            )
            return "\n".join(lines)
        if final.name == "get_daily_work_plan":
            plan = data.get("plan", [])
            if not plan:
                return "当前没有需要安排的未完成工单。"
            lines = [f"今日建议按以下顺序处理（共 {len(plan)} 项）："]
            for index, item in enumerate(plan, start=1):
                reasons = item.get("reasons") or []
                reason_text = "；".join(reasons) if isinstance(reasons, list) else str(reasons)
                lines.append(
                    f"{index}. {item.get('ticket_id', '未知')} | "
                    f"{item.get('priority', '')} | {reason_text}"
                )
            return "\n".join(lines)
        if final.name == "get_stale_tickets":
            tickets = data.get("tickets", [])
            return self._format_ticket_list(
                tickets,
                empty="没有符合该时长条件的久未更新工单。",
                heading=f"超过 {data.get('hours', 24)} 小时未更新的工单共 {len(tickets)} 张：",
            )
        if final.name == "get_assignee_workload":
            tickets = data.get("tickets", [])
            if data.get("unassigned_only"):
                return self._format_ticket_list(
                    tickets,
                    empty="当前没有未分配负责人的开放工单。",
                    heading=f"当前有 {data.get('count', len(tickets))} 张开放工单尚未分配负责人：",
                )
            assigned_to = data.get("assigned_to")
            if assigned_to:
                return self._format_ticket_list(
                    tickets,
                    empty=f"当前未查到由 {assigned_to} 负责的开放工单。",
                    heading=f"{assigned_to} 当前负责 {data.get('count', len(tickets))} 张开放工单：",
                )
            workloads = data.get("workloads", [])
            if not workloads:
                return "当前没有开放工单负责人工作量。"
            lines = ["当前负责人开放工单工作量："]
            lines.extend(
                f"- {item.get('assigned_to', 'UNASSIGNED')}: {item.get('count', 0)} 张"
                for item in workloads
            )
            return "\n".join(lines)
        if "tickets" in data:
            tickets = data.get("tickets", [])
            return self._format_ticket_list(
                tickets,
                empty="未查到符合条件的工单。",
                heading=f"查询到 {data.get('count', len(tickets))} 张工单：",
            )
        return self._summarize_results(results)

    @staticmethod
    def _format_ticket_list(tickets: list[dict[str, Any]], empty: str, heading: str) -> str:
        if not tickets:
            return empty
        lines = [heading]
        lines.extend(
            f"- {ticket.get('ticket_id', '未知')} | {ticket.get('title', '')} | "
            f"{ticket.get('status', '')} | {ticket.get('priority', '')} | "
            f"SLA {ticket.get('sla_status', '')} | 负责人 {ticket.get('assigned_to') or '未分配'}"
            for ticket in tickets
        )
        return "\n".join(lines)

    @staticmethod
    def _format_ticket_detail(ticket: dict[str, Any]) -> str:
        fields = (
            ("工单", "ticket_id"),
            ("标题", "title"),
            ("业务类型", "ticket_type"),
            ("状态", "status"),
            ("优先级", "priority"),
            ("风险等级", "risk_level"),
            ("完整性", "completeness_status"),
            ("SLA 状态", "sla_status"),
            ("SLA 截止", "sla_deadline"),
            ("负责人", "assigned_to"),
            ("截止时间", "deadline"),
            ("最后更新", "last_updated_at"),
        )
        return "\n".join(f"{label}：{ticket.get(key, '')}" for label, key in fields)

    @staticmethod
    def _summarize_results(results: list[ToolExecutionResult]) -> str:
        if not results:
            return "没有执行任何工具。"
        return "工具执行完成：" + "、".join(
            f"{item.name}({'成功' if item.success else '失败'})" for item in results
        )

    @staticmethod
    def _extract_ticket_id(text: str) -> str | None:
        match = re.search(r"\b(?:TICKET-\d+|T\d{3,})\b", text, flags=re.IGNORECASE)
        return match.group(0).upper() if match else None

    @staticmethod
    def _ticket_type(text: str) -> str | None:
        mapping = {
            "合同": "SEAL_CONTRACT",
            "证明材料": "SEAL_CERTIFICATE",
            "证明": "SEAL_CERTIFICATE",
            "信息变更": "SEAL_CHANGE",
            "变更": "SEAL_CHANGE",
            "协议": "SEAL_AGREEMENT",
            "其他": "SEAL_OTHER",
        }
        return next((value for keyword, value in mapping.items() if keyword in text), None)

    @staticmethod
    def _extract_assignee(text: str) -> str | None:
        match = re.search(
            r"([A-Za-z][A-Za-z .'-]{1,40}?)\s*(?=负责多少工单|负责的工单|名下工单)",
            text,
            flags=re.IGNORECASE,
        )
        return match.group(1).strip() if match else None

    @classmethod
    def _intent_label(cls, question: str) -> str:
        normalized = question.lower()
        if cls._is_explicit_update(question):
            return "状态更新"
        if "sla" in normalized:
            return "SLA 风险查询"
        if any(word in question for word in ("没有负责人", "未分配负责人", "无人负责")):
            return "未分配工单查询"
        if any(word in question for word in ("负责多少工单", "负责人工作量", "任务量")):
            return "负责人工作量查询"
        if any(word in question for word in ("缺少信息", "信息缺失", "资料不完整")):
            return "信息完整性查询"
        if any(word in question for word in ("优先关注", "重点关注")):
            return "今日优先关注"
        if any(word in question for word in ("风险", "危险", "超期", "即将到期")):
            return "风险查询"
        if any(word in question for word in ("工作计划", "处理顺序", "安排今天")):
            return "今日工作计划"
        if cls._extract_ticket_id(question):
            return "工单详情查询"
        if "今天" in question:
            return "今日工单查询"
        return "运营工单查询"

    @classmethod
    def _build_process_steps(cls, question: str, response: AgentResponse) -> list[str]:
        tools = " → ".join(response.tools_used) if response.tools_used else "未调用 Tool"
        succeeded = sum(result.success for result in response.tool_results)
        total = len(response.tool_results)
        observation = (
            f"{succeeded}/{total} 个 Tool 成功返回结构化结果"
            if total
            else "未产生数据库 Tool Observation"
        )
        return [
            f"识别任务：{cls._intent_label(question)}",
            f"调用 Tool：{tools}",
            f"获取数据库结果：{observation}",
            "生成总结：基于 Tool Observation 组织回答",
        ]

    @staticmethod
    def _is_explicit_update(text: str) -> bool:
        if any(word in text for word in ("怎么", "如何", "能否", "可以吗", "是否可以", "会不会")):
            return False
        has_command = any(word in text for word in ("把", "将", "请", "帮我"))
        has_action = any(word in text for word in ("标记", "更新", "改为", "设为", "归档", "取消", "开始处理", "解除阻塞"))
        return has_command and has_action

    @staticmethod
    def _target_status(text: str) -> str | None:
        # 更具体的短语必须排在“阻塞/完成”等通用词之前。
        mapping = (
            ("解除阻塞", "READY_FOR_PROCESSING"),
            ("补充信息完成", "READY_FOR_PROCESSING"),
            ("补充完成", "READY_FOR_PROCESSING"),
            ("等待补充", "WAITING_FOR_INFORMATION"),
            ("信息缺失", "WAITING_FOR_INFORMATION"),
            ("处理中", "IN_PROGRESS"),
            ("开始处理", "IN_PROGRESS"),
            ("开始审核", "PENDING_REVIEW"),
            ("待审核", "PENDING_REVIEW"),
            ("准备处理", "READY_FOR_PROCESSING"),
            ("就绪", "READY_FOR_PROCESSING"),
            ("已完成", "COMPLETED"),
            ("完成", "COMPLETED"),
            ("归档", "ARCHIVED"),
            ("阻塞", "BLOCKED"),
            ("取消", "CANCELLED"),
        )
        return next((status for phrase, status in mapping if phrase in text), None)

    def _execute_guarded_status_update(
        self,
        question: str,
        arguments: dict[str, Any],
    ) -> ToolExecutionResult:
        """把 LLM 的写参数锁定到用户原话，防止模型改错工单或目标状态。"""

        expected_ticket_id = self._extract_ticket_id(question)
        expected_status = self._target_status(question)
        if not self._is_explicit_update(question) or not expected_ticket_id or not expected_status:
            return ToolExecutionResult(
                name="update_ticket_status",
                success=False,
                error="用户未明确指定工单和目标状态，已拒绝写操作。",
            )

        actual_ticket_id = str(arguments.get("ticket_id", "")).strip().upper()
        actual_status = str(arguments.get("new_status", "")).strip().upper()
        if actual_ticket_id != expected_ticket_id or actual_status != expected_status:
            return ToolExecutionResult(
                name="update_ticket_status",
                success=False,
                error=(
                    "LLM 写参数与用户明确指令不一致，已拒绝执行："
                    f"期望 {expected_ticket_id} -> {expected_status}。"
                ),
            )

        safe_arguments = dict(arguments)
        safe_arguments["ticket_id"] = expected_ticket_id
        safe_arguments["new_status"] = expected_status
        return self.registry.execute("update_ticket_status", safe_arguments)

    @staticmethod
    def _looks_like_operations_query(text: str) -> bool:
        normalized = text.lower()
        return any(
            word in normalized
            for word in (
                "工单",
                "风险",
                "超期",
                "优先",
                "合同",
                "证明",
                "信息变更",
                "协议",
                "sla",
                "负责人",
                "统计",
                "处理顺序",
            )
        )
