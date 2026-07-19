"""应用层统一错误模型与安全错误展示。

业务代码抛出带错误码的异常；Tool/UI 只展示 public_message，未知异常仅记录
Trace ID，避免把数据库结构、堆栈或敏感输入直接暴露给用户和 LLM。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum
from uuid import uuid4

from pydantic import ValidationError


logger = logging.getLogger("hrops.errors")


class ErrorCode(StrEnum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    NOT_FOUND = "NOT_FOUND"
    BUSINESS_RULE_ERROR = "BUSINESS_RULE_ERROR"
    CONFLICT_ERROR = "CONFLICT_ERROR"
    DATA_INTEGRITY_ERROR = "DATA_INTEGRITY_ERROR"
    DEPENDENCY_UNAVAILABLE = "DEPENDENCY_UNAVAILABLE"
    TOOL_NOT_FOUND = "TOOL_NOT_FOUND"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class ApplicationError(Exception):
    """可安全传递到 Tool/UI 边界的应用异常。"""

    code = ErrorCode.INTERNAL_ERROR
    retryable = False

    def __init__(self, public_message: str) -> None:
        super().__init__(public_message)
        self.public_message = public_message


class InputValidationError(ApplicationError, ValueError):
    code = ErrorCode.VALIDATION_ERROR


class BusinessRuleError(ApplicationError, ValueError):
    code = ErrorCode.BUSINESS_RULE_ERROR


class ResourceNotFoundError(ApplicationError, LookupError):
    code = ErrorCode.NOT_FOUND


class ConflictError(ApplicationError):
    code = ErrorCode.CONFLICT_ERROR


class DataIntegrityError(ApplicationError):
    code = ErrorCode.DATA_INTEGRITY_ERROR


class DependencyUnavailableError(ApplicationError):
    code = ErrorCode.DEPENDENCY_UNAVAILABLE
    retryable = True


@dataclass(frozen=True)
class PublicError:
    code: ErrorCode
    message: str
    trace_id: str
    retryable: bool = False


def _pydantic_message(exc: ValidationError) -> str:
    errors = exc.errors(include_url=False, include_input=False)
    if not errors:
        return "输入参数未通过校验。"
    first = errors[0]
    location = ".".join(str(item) for item in first.get("loc", ())) or "输入"
    message = str(first.get("msg", "格式不正确"))
    suffix = f"；另有 {len(errors) - 1} 个问题" if len(errors) > 1 else ""
    return f"参数 {location} 未通过校验：{message}{suffix}。"


def to_public_error(exc: Exception, *, trace_id: str | None = None) -> PublicError:
    """把任意异常转换为稳定、安全、可追踪的外部错误。"""

    resolved_trace_id = trace_id or uuid4().hex[:12]
    if isinstance(exc, ApplicationError):
        logger.warning(
            "application_error trace_id=%s code=%s error=%s",
            resolved_trace_id,
            exc.code.value,
            exc,
        )
        return PublicError(
            code=exc.code,
            message=exc.public_message,
            trace_id=resolved_trace_id,
            retryable=exc.retryable,
        )
    if isinstance(exc, ValidationError):
        logger.warning("validation_error trace_id=%s error=%s", resolved_trace_id, exc)
        return PublicError(
            code=ErrorCode.VALIDATION_ERROR,
            message=_pydantic_message(exc),
            trace_id=resolved_trace_id,
        )
    if isinstance(exc, KeyError):
        logger.warning("key_error trace_id=%s error=%s", resolved_trace_id, exc)
        return PublicError(
            code=ErrorCode.TOOL_NOT_FOUND,
            message="请求的系统能力不存在或未开放。",
            trace_id=resolved_trace_id,
        )
    if isinstance(exc, (ValueError, TypeError)):
        # 来自枚举、日期解析和现有业务门禁的 ValueError 可以安全展示；
        # 不把它归类为内部故障，保留现有可解释体验。
        logger.warning("business_input_error trace_id=%s error=%s", resolved_trace_id, exc)
        return PublicError(
            code=ErrorCode.BUSINESS_RULE_ERROR,
            message=str(exc) or "输入不符合当前业务规则。",
            trace_id=resolved_trace_id,
        )

    logger.exception("unexpected_error trace_id=%s", resolved_trace_id, exc_info=exc)
    return PublicError(
        code=ErrorCode.INTERNAL_ERROR,
        message="系统处理失败，已记录错误编号，请稍后重试。",
        trace_id=resolved_trace_id,
        retryable=True,
    )


def format_public_error(exc: Exception) -> str:
    error = to_public_error(exc)
    return f"{error.message}（错误码：{error.code.value}，追踪号：{error.trace_id}）"

