from __future__ import annotations

from datetime import datetime


def comparable_now(reference: datetime | None, now: datetime | None = None) -> datetime:
    """让测试传入的时区时间与 SQLite 取出的朴素时间可安全比较。"""

    current = now or datetime.now()
    if reference is None:
        return current.replace(tzinfo=None) if current.tzinfo else current
    if reference.tzinfo is None and current.tzinfo is not None:
        return current.replace(tzinfo=None)
    if reference.tzinfo is not None and current.tzinfo is None:
        return current.replace(tzinfo=reference.tzinfo)
    return current
