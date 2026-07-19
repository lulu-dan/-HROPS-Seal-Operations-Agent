import pandas as pd
import streamlit as st

from agent.tool_registry import TOOL_SPECS
from config.settings import get_settings
from enums import TicketStatus
from services.state_machine import StateMachine


st.title("系统说明")
st.caption("这个项目的重点是可验证的单 Agent 运营调用链，而不是把规则交给聊天模型。")

with st.container(border=True):
    st.subheader("六个职责边界")
    st.markdown(
        "1. **Agent**：理解问题、选择 Tool、组织多个观察结果。\n"
        "2. **Tools**：向 Agent 暴露命名、可验证的系统能力。\n"
        "3. **Rule Engine**：计算完整性、优先级和风险。\n"
        "4. **State Machine**：集中允许或拒绝状态流转。\n"
        "5. **Database**：保存工单与状态历史，是事实来源。\n"
        "6. **LLM**：理解语言、解析文本、Tool Calling 和生成摘要。"
    )

st.subheader("请求数据流")
st.code(
    "User → SealOperationsAgent → ToolRegistry → Tool → Service → Repository → SQLite\n"
    "                                      ← Observation ←",
    language=None,
)

left, right = st.columns(2)
with left:
    with st.container(border=True):
        st.subheader("确定性代码负责")
        st.markdown(
            "- 状态合法性\n- 分类业务完整性\n- SLA 时效状态\n"
            "- 优先级分数\n- 风险检测\n- 负责人工作量\n- 统计与计划排序"
        )
with right:
    with st.container(border=True):
        st.subheader("LLM 负责")
        st.markdown("- 自然语言理解\n- 工单文本解析\n- Tool 选择\n- 多结果总结\n- 提醒文案")

st.subheader("Agent Tools")
tool_rows = [
    {
        "Tool": name,
        "说明": description,
        "写操作": "是" if is_write else "否",
    }
    for name, description, _args_model, is_write in TOOL_SPECS
]
st.dataframe(pd.DataFrame(tool_rows), hide_index=True)

st.subheader("集中状态机")
machine = StateMachine()
transition_rows = [
    {
        "当前状态": status.value,
        "允许的下一状态": "、".join(
            item.value for item in sorted(machine.allowed_transitions(status), key=lambda value: value.value)
        )
        or "无",
    }
    for status in TicketStatus
]
st.dataframe(pd.DataFrame(transition_rows), hide_index=True)

settings = get_settings()
with st.container(border=True):
    st.subheader("当前运行边界")
    st.write(f"数据库：`{settings.database_url}`")
    if settings.llm_api_key:
        st.success("已检测到 LLM_API_KEY，可使用 OpenAI-compatible Tool Calling。")
    else:
        st.info(
            "未检测到 LLM_API_KEY：Dashboard、规则、状态机、数据库、Tools 与确定性 Agent 查询均可运行；"
            "自然语言工单解析和 Agent 对话使用 Mock/有限模式。",
            icon=":material/offline_bolt:",
        )
