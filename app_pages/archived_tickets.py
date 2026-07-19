import streamlit as st

from database.db import SessionLocal
from services.ticket_service import TicketService
from ui.common import tickets_to_frame
from ui.errors import render_exception


st.title("已归档工单")
st.caption("归档记录保留在 SQLite 中，聊天会话不会取代持久化状态。")

try:
    with SessionLocal() as session:
        archived = TicketService(session).list_archived()
        frame = tickets_to_frame(archived)
except Exception as exc:
    render_exception("归档工单加载失败", exc)
    st.stop()

st.metric("已归档工单", len(frame), border=True)
if frame.empty:
    st.info("当前没有已归档工单。", icon=":material/info:")
else:
    st.dataframe(frame, hide_index=True)
