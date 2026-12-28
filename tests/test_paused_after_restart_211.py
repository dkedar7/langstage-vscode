"""gh #211: with a durable checkpointer, a thread paused on an approval is still paused
after the sidecar restarts (a window reload).

The sidecar only knew about interrupts it had emitted itself, so after a restart a
``decision`` was refused as "no interrupt pending" and a ``message`` was acked and
then not delivered. It now reads the saved thread the first time it sees a session.
Each ``run`` below is a new sidecar process sharing one saver, as a durable one is.
"""

import io
import json

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.types import interrupt

from langstage_vscode.sidecar import run

APPROVE = {"type": "decision", "session_id": "s", "decisions": [{"type": "approve"}]}


def _graph(saver):
    def ask(state):
        d = interrupt({"action": "write_report"})
        humans = [m.content for m in state["messages"] if m.type == "human"]
        return {"messages": [AIMessage(f"answered {d}; the agent saw {humans}")]}

    g = StateGraph(MessagesState)
    g.add_node("ask", ask)
    g.add_edge(START, "ask")
    return g.compile(checkpointer=saver)


def _run(saver, *cmds):
    out = io.StringIO()
    lines = [*cmds, {"type": "shutdown"}]
    run(_graph(saver), io.StringIO("".join(json.dumps(x) + "\n" for x in lines)), out)
    frames = [json.loads(ln) for ln in out.getvalue().splitlines() if ln.strip()]
    return [f for f in frames if f["type"] != "ready"]


def _msg(text):
    return {"type": "message", "session_id": "s", "content": text}


def _paused():
    saver = InMemorySaver()
    first = _run(saver, _msg("audit my pins"))
    assert any(f["type"] == "interrupt" for f in first)
    return saver


def test_a_decision_after_a_restart_answers_the_saved_interrupt():
    frames = _run(_paused(), APPROVE)
    assert not [f for f in frames if f["type"] == "error"], frames
    assert {"type": "ack", "ref": "decision"} in frames
    text = "".join(f.get("content", "") for f in frames if f["type"] == "content")
    assert "the agent saw ['audit my pins']" in text


def test_a_message_after_a_restart_is_refused_not_dropped():
    frames = _run(_paused(), _msg("do NOT write a report"), APPROVE)
    kinds = [f["type"] for f in frames]
    # The message is refused out loud (error -> turn_end, no ack) ...
    assert kinds[:2] == ["error", "turn_end"], frames
    assert "paused on a pending interrupt" in frames[0]["error"]
    # ... and the approval is still answerable afterwards.
    assert {"type": "ack", "ref": "decision"} in frames
    assert not any(f.get("message_dropped") for f in frames)


def test_a_thread_that_is_not_paused_has_no_saved_interrupts():
    from langstage_vscode.sidecar import _saved_interrupts

    saver = InMemorySaver()
    assert _saved_interrupts(type("A", (), {"graph": _graph(saver)})(), "nobody") == []
    assert _saved_interrupts(object(), "s") == []
