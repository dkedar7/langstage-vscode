"""gh #193: every turn of a session runs on one event loop.

A fresh loop per turn, closed afterwards, broke every other turn for agents on
``ChatOpenAI``: the SDK's cached async client keeps its pooled connections bound to
the loop that opened them. ``_LoopBoundModel`` stands in for that client keylessly:
it remembers the loop of its first call and fails exactly as the SDK does when a
later call finds that loop closed.
"""
import asyncio
import io
import json

import pytest

pytest.importorskip("ag_ui_langgraph")

from langchain_core.language_models.chat_models import BaseChatModel  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402
from langchain_core.outputs import ChatGeneration, ChatResult  # noqa: E402
from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402
from langgraph.graph import END, START, MessagesState, StateGraph  # noqa: E402
from langgraph.types import interrupt  # noqa: E402

from langstage_vscode.sidecar import run  # noqa: E402


class _LoopBoundModel(BaseChatModel):
    """Like the OpenAI SDK's pooled async client: bound to the loop it first ran on."""

    first_loop: object = None
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "loop-bound"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # pragma: no cover
        raise NotImplementedError

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        loop = asyncio.get_running_loop()
        if self.first_loop is None:
            self.first_loop = loop
        elif self.first_loop is not loop and self.first_loop.is_closed():
            raise RuntimeError("Event loop is closed")
        self.calls += 1
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=f"reply {self.calls}"))])


def _drive(graph, commands):
    stdin = io.StringIO("".join(json.dumps(c) + "\n" for c in commands) + json.dumps({"type": "shutdown"}) + "\n")
    stdout = io.StringIO()
    run(graph, stdin, stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _chat_graph(model):
    async def chat(state):
        return {"messages": [await model.ainvoke(state["messages"])]}

    b = StateGraph(MessagesState)
    b.add_node("chat", chat)
    b.add_edge(START, "chat")
    b.add_edge("chat", END)
    return b.compile(checkpointer=InMemorySaver())


def test_three_turns_in_a_row_all_reply():
    model = _LoopBoundModel()
    frames = _drive(_chat_graph(model), [
        {"type": "message", "session_id": "s", "content": f"hi {i}"} for i in (1, 2, 3)
    ])
    assert [f for f in frames if f["type"] == "error"] == []
    text = "".join(f["content"] for f in frames if f["type"] == "content")
    assert all(f"reply {i}" in text for i in (1, 2, 3))
    assert model.calls == 3


def test_a_resume_after_a_model_call_replies():
    model = _LoopBoundModel()

    async def draft(state):
        return {"messages": [await model.ainvoke(state["messages"])]}

    def gate(state):
        interrupt([{"action_request": {"action": "send", "args": {}}, "config": {"allow_accept": True}}])
        return {}

    async def finish(state):
        return {"messages": [await model.ainvoke(state["messages"])]}

    b = StateGraph(MessagesState)
    for name, fn in (("draft", draft), ("gate", gate), ("finish", finish)):
        b.add_node(name, fn)
    b.add_edge(START, "draft")
    b.add_edge("draft", "gate")
    b.add_edge("gate", "finish")
    b.add_edge("finish", END)
    frames = _drive(b.compile(checkpointer=InMemorySaver()), [
        {"type": "message", "session_id": "s", "content": "go"},
        {"type": "decision", "session_id": "s", "decisions": [{"type": "accept"}]},
    ])
    assert [f for f in frames if f["type"] == "error"] == []
    assert [f for f in frames if f["type"] == "interrupt"]
    assert "reply 2" in "".join(f["content"] for f in frames if f["type"] == "content")
