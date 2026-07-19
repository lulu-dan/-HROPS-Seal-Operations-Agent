from enum import StrEnum


class SLAStatus(StrEnum):
    """虚构 SLA 时效状态；不代表任何真实企业服务标准。"""

    NORMAL = "NORMAL"
    WARNING = "WARNING"
    BREACHED = "BREACHED"

    @property
    def rank(self) -> int:
        return {
            SLAStatus.NORMAL: 0,
            SLAStatus.WARNING: 1,
            SLAStatus.BREACHED: 2,
        }[self]
