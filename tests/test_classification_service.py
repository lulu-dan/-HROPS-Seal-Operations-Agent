from __future__ import annotations

import pytest

from enums import TicketType
from services.classification_service import ClassificationService


@pytest.mark.parametrize(
    ("title", "description", "expected"),
    [
        ("合同材料用印", None, TicketType.SEAL_CONTRACT),
        ("证明材料申请", None, TicketType.SEAL_CERTIFICATE),
        ("信息变更材料", None, TicketType.SEAL_CHANGE),
        ("合作协议用印", None, TicketType.SEAL_AGREEMENT),
        ("其他员工服务事项", "未命中专用关键词", TicketType.SEAL_OTHER),
    ],
)
def test_generic_business_classification_covers_all_v11_types(
    title: str,
    description: str | None,
    expected: TicketType,
) -> None:
    assert ClassificationService().classify(title, description) is expected
