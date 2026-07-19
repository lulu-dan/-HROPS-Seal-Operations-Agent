"""无 API Key 时的透明、确定性有限模式。"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from llm.provider import LLMProvider
from llm.schemas import ProviderResponse, TicketParseResult, TicketPreview


TYPE_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("SEAL_AGREEMENT", "协议"),
    ("SEAL_CERTIFICATE", "证明"),
    ("SEAL_CHANGE", "信息变更"),
    ("SEAL_CHANGE", "变更"),
    ("SEAL_CONTRACT", "合同"),
)


class MockLLMProvider(LLMProvider):
    """不伪装成 LLM；Agent 查询仍由确定性 router 调真实 Tools。"""

    mode = "mock"

    @property
    def available(self) -> bool:
        return False

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> ProviderResponse:
        return ProviderResponse(content="当前未配置 LLM API，已进入确定性有限模式。")

    def parse_ticket(self, text: str) -> TicketParseResult:
        if len(text) > 5000:
            raise ValueError("自然语言工单不能超过 5000 个字符")
        value = text.strip()
        ticket_type = next((code for code, keyword in TYPE_KEYWORDS if keyword in value), None)
        if ticket_type is None and any(keyword in value for keyword in ("公章", "盖章", "用印")):
            ticket_type = "SEAL_OTHER"

        applicant = self._extract_applicant(value)
        employee_id = self._match_group(
            r"(?:员工编号|员工ID|employee\s*id)\s*[:：#]?\s*([A-Za-z0-9_-]+)",
            value,
        )
        deadline = self._extract_explicit_deadline(value)

        preview = TicketPreview(
            # 标题是创建必需字段；原文未明确给出时保持缺失，交由人工填写。
            title=None,
            description=value or None,
            ticket_type=ticket_type,  # type: ignore[arg-type]
            applicant=applicant,
            employee_id=employee_id,
            deadline=deadline,
        )
        warning = "未配置 LLM_API_KEY，当前使用保守规则提取；请逐项人工确认。"
        return TicketParseResult(
            preview=preview,
            missing_fields=preview.required_missing_fields(),
            parser_mode="mock",
            warning=warning,
        )

    @staticmethod
    def _match_group(pattern: str, text: str) -> str | None:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        return match.group(1).strip() if match else None

    @classmethod
    def _extract_applicant(cls, text: str) -> str | None:
        # 只抽取“员工/申请人”后明确出现的姓名，不从任意文本猜人名。
        return cls._match_group(
            r"(?:员工|申请人)\s*[:：]?\s*([A-Za-z][A-Za-z .'-]{1,40}?)(?=\s*(?:即将|需要|办理|申请|，|,|。|$))",
            text,
        )

    @staticmethod
    def _extract_explicit_deadline(text: str) -> datetime | None:
        iso = re.search(r"\b(20\d{2})[-/](\d{1,2})[-/](\d{1,2})\b", text)
        chinese = re.search(r"\b(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", text)
        match = iso or chinese
        if not match:
            # 年份是关键字段；仅出现“7 月 15 日”时保持 None，不猜当前年份。
            return None
        try:
            return datetime(int(match.group(1)), int(match.group(2)), int(match.group(3)), 23, 59, 59)
        except ValueError:
            return None
