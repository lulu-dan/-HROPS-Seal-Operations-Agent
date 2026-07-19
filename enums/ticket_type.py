from enum import StrEnum


class TicketType(StrEnum):
    """面向通用 HROPS 员工服务场景的虚构用印业务分类。"""

    SEAL_CONTRACT = "SEAL_CONTRACT"
    SEAL_CERTIFICATE = "SEAL_CERTIFICATE"
    SEAL_CHANGE = "SEAL_CHANGE"
    SEAL_AGREEMENT = "SEAL_AGREEMENT"
    SEAL_OTHER = "SEAL_OTHER"
