from __future__ import annotations

from enums import TicketType


class ClassificationService:
    """无 API Key 时可用的透明关键词分类器。

    LLM 分类结果在 UI 中仍需人工确认；这里是可预测、可测试的 fallback。
    """

    # 顺序用于处理关键词重叠。例如“合作协议”应优先归为协议类，而不是兜底类型。
    KEYWORDS: tuple[tuple[TicketType, tuple[str, ...]], ...] = (
        (
            TicketType.SEAL_AGREEMENT,
            ("agreement", "mou", "memorandum", "协议", "备忘录", "合作约定"),
        ),
        (
            TicketType.SEAL_CERTIFICATE,
            ("certificate", "certification", "proof", "证明", "证明材料", "确认函"),
        ),
        (
            TicketType.SEAL_CHANGE,
            ("change", "update information", "amendment", "变更", "信息修改", "资料修改"),
        ),
        (
            TicketType.SEAL_CONTRACT,
            ("contract", "renewal", "renew", "合同", "续签", "续约"),
        ),
    )

    def classify(self, title: str | None, description: str | None = None) -> TicketType:
        text = " ".join(part for part in (title, description) if part).casefold()
        for ticket_type, keywords in self.KEYWORDS:
            if any(keyword.casefold() in text for keyword in keywords):
                return ticket_type
        return TicketType.SEAL_OTHER

    def classify_with_reason(
        self, title: str | None, description: str | None = None
    ) -> tuple[TicketType, str]:
        result = self.classify(title, description)
        if result is TicketType.SEAL_OTHER:
            return result, "未命中已配置关键词，归入 SEAL_OTHER，允许人工修改。"
        return result, f"文本命中 {result.value} 的确定性关键词规则，允许人工修改。"
