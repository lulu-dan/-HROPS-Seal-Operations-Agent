"""OpenAI-compatible Provider；无 Key 时由工厂透明切换 Mock。"""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from dotenv import load_dotenv

from llm.schemas import ProviderResponse, ProviderToolCall, TicketParseResult, TicketPreview
from prompts.ticket_parser_prompt import TICKET_PARSER_SYSTEM_PROMPT


@dataclass(frozen=True)
class LLMConfig:
    api_key: str | None = field(repr=False)
    base_url: str
    model: str
    timeout_seconds: float = 30.0
    max_retries: int = 1

    @classmethod
    def from_env(cls) -> "LLMConfig":
        load_dotenv()
        from config.settings import get_settings

        settings = get_settings()
        api_key = os.getenv("LLM_API_KEY", "").strip() or None
        return cls(
            api_key=api_key,
            base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
            model=os.getenv("LLM_MODEL", "gpt-4.1-mini"),
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )


class LLMProvider(ABC):
    """Agent 只依赖这个小接口，不依赖某个具体 SDK。"""

    mode: str

    @property
    @abstractmethod
    def available(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> ProviderResponse:
        raise NotImplementedError

    @abstractmethod
    def parse_ticket(self, text: str) -> TicketParseResult:
        raise NotImplementedError


class OpenAICompatibleProvider(LLMProvider):
    mode = "openai-compatible"

    def __init__(self, config: LLMConfig | None = None) -> None:
        self.config = config or LLMConfig.from_env()
        if not self.config.api_key:
            raise ValueError("未配置 LLM_API_KEY；请使用 build_llm_provider() 获取 Mock Provider")
        # 延迟到实例化真实 Provider 才导入 SDK，离线核心系统不依赖网络。
        from openai import OpenAI

        self._client = OpenAI(
            api_key=self.config.api_key,
            base_url=self.config.base_url,
            timeout=self.config.timeout_seconds,
            max_retries=self.config.max_retries,
        )

    @property
    def available(self) -> bool:
        return True

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> ProviderResponse:
        kwargs: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "temperature": 0,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        response = self._client.chat.completions.create(**kwargs)
        message = response.choices[0].message
        parsed_calls: list[ProviderToolCall] = []
        for call in message.tool_calls or []:
            try:
                arguments = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                arguments = {}
            parsed_calls.append(
                ProviderToolCall(id=call.id, name=call.function.name, arguments=arguments)
            )
        assistant_message: dict[str, Any] = {
            "role": "assistant",
            "content": message.content,
        }
        if message.tool_calls:
            assistant_message["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.function.name,
                        "arguments": call.function.arguments,
                    },
                }
                for call in message.tool_calls
            ]
        return ProviderResponse(
            content=message.content,
            tool_calls=parsed_calls,
            raw_assistant_message=assistant_message,
        )

    def parse_ticket(self, text: str) -> TicketParseResult:
        if not text.strip():
            preview = TicketPreview()
            return TicketParseResult(
                preview=preview,
                missing_fields=preview.required_missing_fields(),
                parser_mode="openai-compatible",
                warning="输入为空，未提取任何字段。",
            )
        if len(text) > 5000:
            raise ValueError("自然语言工单不能超过 5000 个字符")
        response = self._client.chat.completions.create(
            model=self.config.model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        TICKET_PARSER_SYSTEM_PROMPT
                        + "\n\n必须严格返回以下 schema 对应的 JSON：\n"
                        + json.dumps(TicketPreview.model_json_schema(), ensure_ascii=False)
                    ),
                },
                {"role": "user", "content": text},
            ],
            temperature=0,
            response_format={"type": "json_object"},
        )
        raw = response.choices[0].message.content or "{}"
        try:
            preview = TicketPreview.model_validate(json.loads(raw))
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValueError(f"LLM 工单解析结果未通过 Pydantic 验证：{exc}") from exc
        return TicketParseResult(
            preview=preview,
            missing_fields=preview.required_missing_fields(),
            parser_mode="openai-compatible",
        )


def build_llm_provider(config: LLMConfig | None = None) -> LLMProvider:
    """有 Key 使用真实 Provider，无 Key 返回确定性有限模式。"""
    resolved = config or LLMConfig.from_env()
    if resolved.api_key:
        return OpenAICompatibleProvider(resolved)
    from llm.mock_provider import MockLLMProvider

    return MockLLMProvider()


__all__ = [
    "LLMConfig",
    "LLMProvider",
    "OpenAICompatibleProvider",
    "ProviderResponse",
    "TicketParseResult",
    "TicketPreview",
    "build_llm_provider",
]
