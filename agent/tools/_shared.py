"""Tool 层共享的序列化与输入转换函数。"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any, TypeVar

from pydantic import BaseModel

EnumT = TypeVar("EnumT", bound=Enum)


def to_jsonable(value: Any) -> Any:
    """把领域对象转换成适合 Tool/LLM 使用的 JSON-safe 数据。"""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if hasattr(value, "as_dict"):
        return to_jsonable(value.as_dict())
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(item) for item in value]
    # 仅作为兼容自定义领域 DTO 的最后降级，不访问 ORM Session。
    if hasattr(value, "__dict__"):
        return {
            key: to_jsonable(item)
            for key, item in vars(value).items()
            if not key.startswith("_")
        }
    return str(value)


def parse_date(value: str | date | None) -> date | None:
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(value)


def parse_datetime(value: str | datetime | None) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)


def enum_value(enum_cls: type[EnumT], value: str | EnumT | None) -> EnumT | None:
    if value is None or isinstance(value, enum_cls):
        return value
    try:
        return enum_cls(value.upper())
    except ValueError:
        try:
            return enum_cls[value.upper()]
        except KeyError as exc:
            allowed = ", ".join(member.value for member in enum_cls)
            raise ValueError(f"无效值 {value!r}；可选值：{allowed}") from exc

