"""Streamlit 页面统一、安全地展示应用异常。"""

from __future__ import annotations

import streamlit as st

from services.errors import to_public_error


def render_exception(prefix: str, exc: Exception) -> None:
    error = to_public_error(exc)
    retry_hint = "，可以稍后重试" if error.retryable else ""
    st.error(
        f"{prefix}：{error.message}{retry_hint}。"
        f"错误码 {error.code.value}，追踪号 {error.trace_id}",
        icon=":material/error:",
    )

