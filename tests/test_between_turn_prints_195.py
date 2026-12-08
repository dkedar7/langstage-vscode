"""gh #195: what agent code prints BETWEEN turns goes to stderr, never onto the wire.

gh #187 sent Python-level prints to stderr only while a turn ran. Between turns,
``sys.stdout`` was the frame wire again, so a background thread a tool started, an
asyncio task that outlived the turn or an ``atexit`` hook wrote onto the NDJSON stdout,
and a partial line glued onto the next frame (the next turn's ``ack``). Driven as a
real subprocess, as the extension spawns it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

AGENT = '''
import atexit, sys, threading, time
from langgraph.graph import StateGraph, MessagesState, START, END
from langchain_core.messages import AIMessage

atexit.register(lambda: print("atexit-hook"))

def _background_job():
    time.sleep(0.5)                       # after the turn has ended
    print("background job done")          # a full line
    sys.stdout.write("progress: 100%")    # a partial line, tqdm-style
    sys.stdout.flush()

def node(state):
    threading.Thread(target=_background_job, daemon=True).start()
    return {"messages": [AIMessage(content="started")]}

b = StateGraph(MessagesState); b.add_node("n", node); b.add_edge(START, "n"); b.add_edge("n", END)
graph = b.compile()
'''


def _env(cwd: Path) -> dict[str, str]:
    env = dict(os.environ)
    for var in ("LANGSTAGE_AGENT_SPEC", "DEEPAGENT_AGENT_SPEC", "LANGSTAGE_WORKSPACE_ROOT",
                "DEEPAGENT_WORKSPACE_ROOT", "LANGSTAGE_DEBUG", "DEEPAGENT_DEBUG"):
        env.pop(var, None)
    env["LANGSTAGE_CONFIG_HOME"] = str(cwd / "_global")
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _send(proc: subprocess.Popen, obj: dict) -> None:
    assert proc.stdin is not None
    proc.stdin.write(json.dumps(obj) + "\n")
    proc.stdin.flush()


def _read_until_turn_end(proc: subprocess.Popen, lines: list[str]) -> None:
    assert proc.stdout is not None
    while True:
        line = proc.stdout.readline()
        assert line, "sidecar closed stdout before turn_end"
        lines.append(line)
        if json.loads(line).get("type") == "turn_end":
            return


def test_prints_between_turns_stay_off_the_wire(tmp_path: Path) -> None:
    (tmp_path / "bg_agent.py").write_text(AGENT, encoding="utf-8")
    (tmp_path / "_global").mkdir()
    proc = subprocess.Popen(
        [sys.executable, "-m", "langstage_vscode", "--agent", "bg_agent.py:graph"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", cwd=tmp_path, env=_env(tmp_path),
    )
    lines: list[str] = []
    try:
        _send(proc, {"type": "message", "session_id": "s1", "content": "go"})
        _read_until_turn_end(proc, lines)
        time.sleep(1.5)  # the background job prints while no turn runs
        _send(proc, {"type": "message", "session_id": "s1", "content": "again"})
        _read_until_turn_end(proc, lines)
        time.sleep(1.5)
        _send(proc, {"type": "shutdown"})
        out, err = proc.communicate(timeout=60)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == 0, err
    lines += out.splitlines(keepends=True)
    frames = [json.loads(line) for line in lines if line.strip()]  # every line is a frame
    types = [f["type"] for f in frames]
    assert types.count("ack") == 2, types
    assert types.count("turn_end") == 2, types
    wire = "".join(lines)
    for marker in ("background job done", "progress: 100%", "atexit-hook"):
        assert marker not in wire, wire
        assert marker in err, err
