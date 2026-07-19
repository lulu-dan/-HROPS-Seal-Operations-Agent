import streamlit as st

from agent.seal_operations_agent import SealOperationsAgent
from database.db import SessionLocal
from ui.errors import render_exception


st.title("Seal Operations Agent")
st.caption("Agent 通过 Tool 查询真实数据库；涉及状态修改时必须明确指令并经过状态机。")


def show_process_trace(
    process_steps: list[str] | None,
    tools: list[str] | None,
    tool_results: list[dict] | None,
) -> None:
    """展示 Agent 可解释过程；兼容旧会话没有 process_steps 的情况。"""

    used_tools = tools or []
    observations = tool_results or []
    steps = list(process_steps or [])
    if not steps:
        success_count = sum(bool(item.get("success")) for item in observations)
        steps = [
            "识别任务：根据用户问题确定运营查询或流程操作意图",
            "调用 Tool：" + ("、".join(used_tools) if used_tools else "未调用"),
            f"获取数据库结果：{success_count}/{len(observations)} 个 Tool Observation 成功",
            "生成总结：基于 Tool Observation 组织最终回答",
        ]

    with st.expander("Agent Process / Tool Trace", icon=":material/account_tree:"):
        for index, step in enumerate(steps, start=1):
            st.markdown(f"**{index}.** {step}")
        if observations:
            st.caption("Tool Observation（用于核对与调试）")
            st.json(observations, expanded=False)


suggestions = {
    "今天一共有多少工单？": "今天一共有多少工单？",
    "哪些工单最危险？": "哪些工单最危险？",
    "安排今天的处理顺序": "帮我安排今天的处理顺序。",
    "超过一天没有更新": "哪些工单已经超过一天没有更新？",
    "SLA 超时工单": "有哪些工单超过 SLA？",
    "尚未分配负责人": "当前有哪些工单没有负责人？",
}

messages = st.session_state.agent_messages
for message in messages:
    with st.chat_message(message["role"]):
        st.write(message["content"])
        if message["role"] == "assistant" and (
            message.get("process_steps") or message.get("tools")
        ):
            show_process_trace(
                message.get("process_steps"),
                message.get("tools"),
                message.get("tool_results"),
            )
            st.caption(f"运行模式：{message.get('mode', 'unknown')}")

selected_prompt = None
if not messages:
    selected = st.pills(
        "可以这样问",
        list(suggestions),
        selection_mode="single",
        label_visibility="collapsed",
    )
    if selected:
        selected_prompt = suggestions[selected]

typed_prompt = st.chat_input("询问工单、风险、统计、计划，或明确要求更新状态", submit_mode="disable")
prompt = typed_prompt or selected_prompt

if prompt:
    st.session_state.agent_messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.write(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Agent 正在选择并执行 Tool…"):
            try:
                with SessionLocal() as session:
                    response = SealOperationsAgent.for_session(session).chat(prompt)
            except Exception as exc:
                render_exception("Agent 执行失败", exc)
                st.stop()
        st.write(response.answer)
        if response.tools_used or getattr(response, "process_steps", None):
            show_process_trace(
                getattr(response, "process_steps", None),
                response.tools_used,
                [result.model_dump(mode="json") for result in response.tool_results],
            )
        st.caption(f"运行模式：{response.mode}")

    st.session_state.agent_messages.append(
        {
            "role": "assistant",
            "content": response.answer,
            "tools": response.tools_used,
            "tool_results": [
                result.model_dump(mode="json") for result in response.tool_results
            ],
            "process_steps": list(getattr(response, "process_steps", []) or []),
            "mode": response.mode,
            "success": response.success,
        }
    )
    st.rerun()

with st.container(horizontal=True, horizontal_alignment="right"):
    if st.button("清空对话", icon=":material/delete_sweep:"):
        st.session_state.agent_messages = []
        st.rerun()
