"""Two branches that each wait for an approval can both be answered, and an agent's
progress updates reach the client."""

import io
import json

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_stream_writer
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.types import interrupt

from langstage_vscode.sidecar import _run_repl, run


def _gate(name, allowed):
    def node(state):
        get_stream_writer()(f"checking {name}")
        answer = interrupt({
            "action_requests": [{"name": name, "args": {}}],
            "review_configs": [{"action_name": name, "allowed_decisions": allowed}],
        })
        return {"messages": [AIMessage(f"{name}: {answer['decisions'][0]['type']}")]}

    return node


def _graph(saver=None):
    g = StateGraph(MessagesState)
    g.add_node("email", _gate("send_email", ["approve", "reject"]))
    g.add_node("delete", _gate("delete_file", ["approve", "reject"]))
    g.add_edge(START, "email")
    g.add_edge(START, "delete")
    return g.compile(checkpointer=saver or InMemorySaver())


def _run(graph, *commands):
    out = io.StringIO()
    run(graph, [json.dumps(c) for c in commands], out)
    return [json.loads(line) for line in out.getvalue().splitlines()]


GO = {"type": "message", "session_id": "s", "content": "go"}


def _paused():
    """A paused thread, and the interrupt id of each action."""
    saver = InMemorySaver()
    frames = _run(_graph(saver), GO)
    asked = [f for f in frames if f["type"] == "interrupt"]
    return saver, {f["action_requests"][0]["name"]: f["interrupt_id"] for f in asked}


def _decide(decisions):
    return {"type": "decision", "session_id": "s", "decisions": decisions}


def _texts(frames):
    return sorted(f["content"] for f in frames if f["type"] == "content")


def test_each_approval_gets_its_own_answer():
    saver = InMemorySaver()
    graph = _graph(saver)
    sent = []

    def commands():
        yield json.dumps(GO)
        asked = [f for f in map(json.loads, out.getvalue().splitlines()) if f["type"] == "interrupt"]
        ids = {f["action_requests"][0]["name"]: f["interrupt_id"] for f in asked}
        sent.append(ids)
        yield json.dumps(_decide({ids["send_email"]: [{"type": "approve"}],
                                  ids["delete_file"]: [{"type": "reject"}]}))

    out = io.StringIO()
    run(graph, commands(), out)
    frames = [json.loads(line) for line in out.getvalue().splitlines()]
    assert len(sent[0]) == 2
    assert not [f for f in frames if f["type"] == "error"], frames
    assert _texts(frames) == ["delete_file: reject", "send_email: approve"]


def test_after_a_restart_both_saved_approvals_are_still_answerable():
    saver, ids = _paused()
    frames = _run(_graph(saver), _decide({i: [{"type": "approve"}] for i in ids.values()}))
    assert {"type": "ack", "ref": "decision"} in frames
    assert _texts(frames) == ["delete_file: approve", "send_email: approve"]


def test_an_answer_that_leaves_one_out_is_refused_and_both_stay_pending():
    saver, ids = _paused()
    email, delete = ids["send_email"], ids["delete_file"]
    bad = [
        ([{"type": "approve"}], "2 approvals pending"),
        ({email: [{"type": "approve"}]}, "still needs an answer"),
        ({email: [{"type": "approve"}], delete: [{"type": "edit"}]}, "not allowed"),
        ({email: [{"type": "approve"}], delete: []}, "non-empty list"),
        ({email: [{"type": "approve"}], "nope": [{"type": "approve"}]}, "no approval 'nope'"),
    ]
    good = _decide({email: [{"type": "approve"}], delete: [{"type": "reject"}]})
    frames = _run(_graph(saver), *[_decide(d) for d, _ in bad], good)
    errors = [f["error"] for f in frames if f["type"] == "error"]
    assert len(errors) == len(bad)
    for error, (_, why) in zip(errors, bad):
        assert why in error
    assert [f["type"] for f in frames if f["type"] in ("error", "ack")] == ["error"] * 5 + ["ack"]
    assert _texts(frames) == ["delete_file: reject", "send_email: approve"]


def test_one_pending_approval_takes_either_form():
    g = StateGraph(MessagesState)
    g.add_node("email", _gate("send_email", ["approve"]))
    g.add_edge(START, "email")
    for keyed in (False, True):
        saver = InMemorySaver()
        graph = g.compile(checkpointer=saver)
        iid = next(f["interrupt_id"] for f in _run(graph, GO) if f["type"] == "interrupt")
        answer = [{"type": "approve"}]
        frames = _run(graph, _decide({iid: answer} if keyed else answer))
        assert _texts(frames) == ["send_email: approve"]


def _repl(*lines):
    out, err = io.StringIO(), io.StringIO()
    code = _run_repl(_graph(), spec=None, as_json=False,
                     stdin=[line + "\n" for line in lines], stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


def test_the_repl_asks_for_each_answer_in_turn():
    code, out, err = _repl("go", "approve", "bogus", "reject")
    assert code == 0, err
    assert "2 approvals are waiting" in err
    assert "approval 2 of 2" in err
    assert "not a decision: 'bogus'" in err
    first = err.index("action: ")
    order = ["send_email", "delete_file"]
    if err[first:].startswith("action: delete_file"):
        order.reverse()
    assert f"{order[0]}: approve" in out and f"{order[1]}: reject" in out


def test_leaving_the_repl_with_one_unanswered_exits_2():
    code, out, _ = _repl("go", "approve", ":quit")
    assert code == 2
    assert "send_email" not in out and "delete_file" not in out  # nothing ran


def test_progress_updates_are_forwarded():
    frames = _run(_graph(), GO)
    assert {f["text"] for f in frames if f["type"] == "progress"} == {
        "checking send_email", "checking delete_file"}
