"""gh #205: a sync-only checkpointer (``SqliteSaver``, ``PostgresSaver``) works in the
sidecar.

The sidecar drives the graph through LangGraph's async API, and those savers have no
async methods: every turn failed with ``NotImplementedError: The SqliteSaver does not
support async methods``, while ``ready`` reported ``"durable": true``. The sidecar now
answers a saver's async calls with its sync methods when the async ones aren't
implemented, so the README's durable-memory savers work as documented.
"""

import io
import json
from typing import Any

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph

from langstage_vscode.agui_stream import bridge_sync_checkpointer
from langstage_vscode.sidecar import run


class SyncOnlySaver(InMemorySaver):
    """Behaves like ``SqliteSaver``: sync methods work, async ones refuse."""

    def __init__(self) -> None:
        super().__init__()
        self.sync_calls = 0

    def _no(self, *a: Any, **k: Any):
        raise NotImplementedError("The SyncOnlySaver does not support async methods.")

    async def aget_tuple(self, *a, **k):
        self._no()

    async def aput(self, *a, **k):
        self._no()

    async def aput_writes(self, *a, **k):
        self._no()

    async def adelete_thread(self, *a, **k):
        self._no()

    async def alist(self, *a, **k):
        self._no()
        yield  # pragma: no cover - makes this an async generator, as in SqliteSaver

    def get_tuple(self, *a, **k):
        self.sync_calls += 1
        return super().get_tuple(*a, **k)


def _graph(saver):
    def reply(state):
        return {"messages": [AIMessage(f"I have seen {len(state['messages'])} message(s)")]}

    b = StateGraph(MessagesState)
    b.add_node("reply", reply)
    b.add_edge(START, "reply")
    b.add_edge("reply", END)
    return b.compile(checkpointer=saver)


def _frames(graph, lines):
    out = io.StringIO()
    run(graph, io.StringIO("".join(json.dumps(x) + "\n" for x in lines)), out)
    return [json.loads(ln) for ln in out.getvalue().splitlines() if ln.strip()]


def test_a_sync_only_saver_serves_turns_and_keeps_memory():
    saver = SyncOnlySaver()
    frames = _frames(_graph(saver), [
        {"type": "message", "session_id": "s1", "content": "hi"},
        {"type": "message", "session_id": "s1", "content": "again"},
        {"type": "shutdown"},
    ])
    assert not [f for f in frames if f["type"] == "error"], frames
    text = "".join(f.get("content", "") for f in frames if f["type"] == "content")
    assert "I have seen 1 message(s)" in text
    assert "I have seen 3 message(s)" in text  # the second turn saw the first one
    assert saver.sync_calls > 0
    assert saver.get_tuple({"configurable": {"thread_id": "s1"}}) is not None


async def _collect(it):
    return [x async for x in it]


class AsyncCapable:
    async def aget_tuple(self, config):
        return "async"

    def get_tuple(self, config):
        return "sync"

    async def aput(self, *a):
        raise ValueError("a real failure")

    def put(self, *a):
        return "sync"


def test_a_working_async_method_is_used_and_real_errors_still_raise():
    import asyncio

    import pytest

    saver = AsyncCapable()
    bridge_sync_checkpointer(saver)
    assert asyncio.run(saver.aget_tuple({})) == "async"
    with pytest.raises(ValueError):
        asyncio.run(saver.aput({}))


def test_the_bridged_alist_yields_the_sync_list():
    import asyncio

    saver = SyncOnlySaver()
    _frames(_graph(saver), [{"type": "message", "session_id": "s2", "content": "hi"},
                            {"type": "shutdown"}])
    bridge_sync_checkpointer(saver)
    cfg = {"configurable": {"thread_id": "s2"}}
    got = asyncio.run(_collect(saver.alist(cfg)))
    assert len(got) == len(list(saver.list(cfg))) > 0
