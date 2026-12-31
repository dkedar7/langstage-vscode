"""stdio sidecar bridging a LangGraph agent to the langstage-vscode extension.

Reads newline-delimited JSON commands on stdin, runs the agent through
``langstage-core``'s in-process AG-UI adapter, and writes newline-delimited JSON
events on stdout. The events are exactly ``event_to_dict()`` shapes — the same
wire vocabulary every other LangStage surface (web, Jupyter, CLI) emits — so the
TS extension's dispatcher renders them the same way.

Commands (client -> sidecar), one JSON object per line:
    {"type": "message",  "session_id": "s1", "content": "..."}
    {"type": "decision", "session_id": "s1", "decisions": [{"type": "approve"}]}
    # several approvals pending (parallel branches): answer each by its interrupt_id
    {"type": "decision", "session_id": "s1",
     "decisions": {"<interrupt_id>": [{"type": "approve"}], "<interrupt_id>": [...]}}
    {"type": "cancel",   "session_id": "s1"}   # abort the in-flight turn, keep the session
    {"type": "shutdown"}

Events (sidecar -> client), one JSON object per line:
    {"type": "ready",                          # once, at startup (gh #89 handshake):
     "version": "0.5.35",                      # this sidecar's __version__,
     "protocol": 1,                            # PROTOCOL_VERSION (breaking changes),
     "capabilities": ["message", ...],         # CAPABILITIES (additive features),
     "checkpointer": {"kind": "InMemorySaver", # the served agent's saver and whether
                      "durable": false}}       # it survives a restart (gh #152); absent
                                               # when the agent could not be built
    {"type": "ack", "ref": "message|decision"} # command accepted
    <event_to_dict(...)>                       # content/tool_start/tool_end/
                                               # reasoning/extraction/interrupt/progress
    {"type": "complete"} | {"type": "error", "error": "..."}
    {"type": "turn_end", "session_id": "s1"}   # one turn finished
"""

from __future__ import annotations

import argparse
import json
import os
import re
import unicodedata
import uuid
from collections import deque
from typing import Any, Callable, Iterable, Iterator, TextIO

from langstage_core import apply_workspace, load_agent_spec, workspace_root
# Console-safe writes (gh #42/#51): the extension spawns the sidecar over a cp1252 pipe
# (and a Western-Windows console is cp1252 too), both `strict`, so a raw write of a
# non-Latin-1 character (an emoji/CJK char in a reply, a CJK spec or path) would raise
# UnicodeEncodeError. Every human-readable text path goes through core's shared helper,
# which backslash-escapes what the stream can't encode (core 1.0.36, replacing the
# sidecar's own `_write_safe` copy). The JSON protocol path is ASCII via ensure_ascii.
from langstage_core.console import agent_stdout_to_stderr, safe_write
# Decision-verb matching (core >= 1.0.37, gh #117/#114): canonical verbs plus the legacy
# aliases (accept/ignore/response), which both drivers validate a decision against.
from langstage_core.resume import decision_problems, decisions_resume, normalize_decision

DEFAULT_MAX_RESULT_LEN = 50_000

# gh #89: the handshake every `ready` frame carries (with `version`, this package's
# __version__), so the extension can tell which sidecar it spawned before it sends a
# command. The two release independently, and `langstage.pythonPath` can point at any
# installed langstage-vscode, however old or new.
#
# PROTOCOL_VERSION is the BREAKING-change channel. Bump it only for a change that would
# break an extension written against the previous value: a command or frame removed or
# redefined. Additive changes (a new command, frame or key) do not bump it; they are
# announced in CAPABILITIES. The extension refuses a sidecar whose protocol is newer than
# the one it supports.
PROTOCOL_VERSION = 1

# CAPABILITIES is the ADDITIVE channel: what this sidecar serves, by name, so a client can
# feature-detect instead of inferring it from the version. Names are never reused for
# something else; a feature that goes away is removed from the list.
#   "message"      - the `message` command: run one turn of the agent.
#   "decision"     - the `decision` command: answer a pending interrupt with one of the
#                    verbs it allows (gh #117).
#   "decision_map" - `decision` also takes `{interrupt_id: [...]}`, which answers several
#                    approvals that are pending together (parallel branches).
#   "cancel"       - the `cancel` command: stop the session's in-flight turn
#                    cooperatively (`cancelled -> turn_end`), keeping the session and its
#                    memory (gh #67, #106).
#   "shutdown"     - the `shutdown` command: end the loop; the process exits 0 (gh #151).
#   "checkpointer" - `ready` reports the served agent's checkpointer (gh #152). It is
#                    absent from a `ready` whose agent could not be built.
CAPABILITIES = ("message", "decision", "cancel", "shutdown", "checkpointer", "decision_map")


def _load_traceback() -> str | None:
    """The active exception's traceback when debug is on, else None (gh #197).

    ``main()`` folds ``--traceback``, ``LANGSTAGE_DEBUG`` and the toml ``debug`` key into
    ``LANGSTAGE_DEBUG`` before the agent loads, so the env var is the one gate. Call it
    inside the ``except`` block of a failed load.
    """
    if os.environ.get("LANGSTAGE_DEBUG", "").strip().lower() not in ("1", "true", "yes", "on"):
        return None
    import traceback

    return traceback.format_exc()


def _handshake() -> dict[str, Any]:
    """The ``version`` / ``protocol`` / ``capabilities`` fields of ``ready`` and of the
    ``--selfcheck --json`` verdict (gh #89)."""
    from langstage_vscode import __version__  # the package imports this module first

    return {
        "version": __version__,
        "protocol": PROTOCOL_VERSION,
        "capabilities": list(CAPABILITIES),
    }


# Sentinel returned by the command intake when the input stream is exhausted (EOF /
# closed stdin), so an ordinary line and "no more commands" are never confused.
_EOF = object()


class _Undecodable:
    """A command line whose bytes are not valid UTF-8 (gh #119/#136).

    Returned by the command intake in place of the line so the loop can answer it
    with an ``error`` frame, like invalid JSON, instead of the reader thread dying
    on a ``UnicodeDecodeError`` and taking the whole sidecar with it."""

    def __init__(self, exc: UnicodeDecodeError) -> None:
        self.error = f"command is not valid UTF-8: {exc}"


def _decode_line(raw: Any) -> Any:
    """Decode one raw command line as UTF-8 (gh #119).

    The protocol is newline-delimited JSON, which is UTF-8, and the extension writes
    UTF-8 bytes (``JSON.stringify`` leaves non-ASCII characters literal). ``main()``
    therefore hands ``run()`` the BINARY stdin and decodes here, so the pipe's locale
    encoding (cp1252 on Western Windows) never touches the wire: it used to turn
    ``café`` into ``cafÃ©`` and crash outright on a byte cp1252 leaves undefined.
    ``str`` lines (every in-process caller) pass through unchanged."""
    if isinstance(raw, (bytes, bytearray)):
        try:
            return bytes(raw).decode("utf-8")
        except UnicodeDecodeError as exc:
            return _Undecodable(exc)
    return raw


def _runnable_graph_error(graph: Any, spec: str | None = None) -> str | None:
    """Return an actionable message if ``graph`` isn't a runnable CompiledGraph, else None.

    The single source of the "not a runnable graph" message, shared by ``--selfcheck``
    (preflight) and ``run()`` (the actual runtime path) so the two can't drift (gh #46).
    A runnable graph exposes a callable ``.stream``; a factory function, a StateGraph that
    was never compiled, or any non-graph value (``42``) does not.
    """
    if callable(getattr(graph, "stream", None)):
        return None
    label = f"agent spec {spec!r} " if spec else "the agent "
    return (
        f"{label}loaded a `{type(graph).__name__}`, not a runnable graph "
        "(no `.stream`). Point the spec at the compiled graph attribute, e.g. `module:graph`."
    )


class _ReadFailure:
    """The input stream itself failed (not one bad line): reported as an ``error``
    frame, after which the intake reaches EOF and the loop ends."""

    def __init__(self, error: str) -> None:
        self.error = error


def _raw_lines(read: Callable[[int], bytes | None], chunk_size: int = 65536) -> Iterator[bytes]:
    """``bytes`` lines split out of the chunks an UNBUFFERED ``read(n)`` returns.

    The raw stdio loop reads its commands through this, over ``sys.stdin.buffer.raw``,
    rather than by iterating ``sys.stdin.buffer`` (gh #151). The background reader
    thread (see ``_CommandIntake``) is a daemon, and after a ``shutdown`` command it is
    still blocked waiting for the next line, because the extension host keeps the pipe
    open until the process exits. Blocked inside a ``BufferedReader`` read, it held that
    object's internal lock, and when the interpreter finalized ``sys.stdin`` it could not
    take the lock: ``Fatal Python error: _enter_buffered_busy ... possibly due to daemon
    threads``, SIGABRT (134) on Linux, an access violation on Windows, instead of exit 0.
    The raw stream under the buffer (a ``FileIO``, or the Windows console reader) has no
    such lock: while it waits it has only released the GIL, so finalization runs
    normally. ``shutdown`` exits 0, with every frame already flushed (``emit`` flushes
    each one) and atexit handlers (tracing flushes, a checkpointer's cleanup) still run.

    The alternative, ``os._exit(0)`` on shutdown, would also stop the abort, but it skips
    those atexit handlers, and it can't be called from ``run()``, which tests and other
    in-process callers drive.

    Each ``read`` returns whatever is available (one system call), so a command is
    handed on as soon as its line is complete. Lines keep their ``\\n``; at EOF a final
    unterminated line is still returned."""
    pending: list[bytes] = []
    while True:
        data = read(chunk_size)
        if data is None:  # only a non-blocking stream does this; stdin never is
            raise BlockingIOError("stdin is in non-blocking mode")
        if not data:
            break
        start = 0
        while (nl := data.find(b"\n", start)) >= 0:
            pending.append(data[start : nl + 1])
            yield b"".join(pending)
            pending.clear()
            start = nl + 1
        if start < len(data):
            pending.append(data[start:])
    if pending:
        yield b"".join(pending)


def _stdin_lines(stdin: Any) -> Iterable[Any]:
    """The raw stdio loop's command source, as undecoded UTF-8 bytes (gh #119): lines
    read from the unbuffered raw stream under ``stdin`` (gh #151, see ``_raw_lines``).
    A stream without one (a test double) is used as is: its binary ``.buffer`` if it
    has one, else the stream itself."""
    raw = getattr(getattr(stdin, "buffer", None), "raw", None)
    if raw is not None and callable(getattr(raw, "read", None)):
        return _raw_lines(raw.read)
    return getattr(stdin, "buffer", stdin)


class _CommandIntake:
    """Feeds ``run()``'s loop one raw command line at a time, in one of two modes.

    DISABLED (every caller except the raw stdio path — ``--repl``/``--message``/
    ``--selfcheck``): a thin inline iterator over ``stdin``. No threads, so the
    REPL's lazy generator (which draws prompt N+1 only after turn N's frames have
    streamed) and the ordered one-shot/selfcheck scripts behave exactly as before.

    ENABLED (the raw stdio path, gh #67): a daemon thread drains ``stdin`` onto a
    queue so a ``cancel`` can be observed WHILE a turn is streaming — the single-
    threaded loop is otherwise blocked pumping frames and never reads stdin mid-turn.
    ``next_command`` still delivers commands in order; ``cancel_check(session_id)``
    returns a between-frames predicate that pulls whatever is currently queued,
    returns ``True`` iff a ``cancel`` for the active session is among it, and stashes
    the rest so they run in order after the turn. A ``cancel`` for a DIFFERENT session
    is stashed (it has no turn to stop here) and errors as "no turn in progress" when
    the loop reaches it — the same guard a cancel with nothing in flight gets.
    """

    def __init__(self, stdin: Iterable[str], *, enabled: bool) -> None:
        self._enabled = enabled
        self._deferred: deque[Any] = deque()
        if not enabled:
            self._it = (_decode_line(raw) for raw in stdin)
            return
        import queue
        import threading

        self._queue: "queue.Queue[Any]" = queue.Queue()

        def _pump() -> None:
            try:
                for raw in stdin:
                    self._queue.put(_decode_line(raw))
            except Exception as exc:  # noqa: BLE001 — a read failure must not be silent
                # gh #136: an exception here used to kill the thread (and, with it, the
                # process) with no frame at all. Report it; the EOF below ends the loop.
                self._queue.put(_ReadFailure(f"reading stdin failed: {type(exc).__name__}: {exc}"))
            finally:
                self._queue.put(_EOF)  # unblock the loop's blocking get on EOF

        threading.Thread(target=_pump, daemon=True).start()

    def next_command(self) -> Any:
        """The next raw command line, or ``_EOF`` when the input is exhausted."""
        if self._deferred:
            return self._deferred.popleft()
        if not self._enabled:
            return next(self._it, _EOF)
        return self._queue.get()

    def cancel_check(self, session_id: str) -> Callable[[], bool]:
        """A predicate ``run()`` calls between turn frames: drain the queue, return
        True iff a ``cancel`` for ``session_id`` arrived, and defer everything else so
        the loop processes it in order once the turn ends."""
        import queue

        def _check() -> bool:
            found = False
            while True:
                try:
                    nxt = self._queue.get_nowait()
                except queue.Empty:
                    break
                if nxt is _EOF:
                    self._deferred.append(_EOF)
                    break
                if not found and self._is_cancel_for(nxt, session_id):
                    found = True  # consume the cancel; do not defer it
                    continue
                self._deferred.append(nxt)
            return found

        return _check

    @staticmethod
    def _is_cancel_for(raw: Any, session_id: str) -> bool:
        try:
            cmd = json.loads(raw.strip())
        except (json.JSONDecodeError, AttributeError):
            return False
        return (
            isinstance(cmd, dict)
            and cmd.get("type") == "cancel"
            and cmd.get("session_id", "default") == session_id
        )


def run(
    graph: Any,
    stdin: Iterable[str],
    stdout: TextIO,
    *,
    spec: str | None = None,
    max_result_len: int = DEFAULT_MAX_RESULT_LEN,
    enable_cancel: bool = False,
    extractors: Iterable[Any] = (),
    configurable: dict[str, Any] | None = None,
    **_legacy: Any,  # accepts + ignores the removed stream_mode/agui kwargs
) -> bool:
    """Drive the command/event loop over the given streams.

    Returns whether the agent was served: ``False`` when it couldn't be (the spec isn't
    a runnable graph, or building the agent failed), in which case only ``ready`` and
    the startup ``error`` frame were written and no command was read; ``True`` once the
    loop has run and ended (``shutdown`` or EOF), however its turns went. ``main()``
    turns ``False`` into exit 1 on the raw stdio path (gh #158).

    Since langstage-core 1.0 (ADR 0003) turns stream through the in-process AG-UI
    adapter — the only path — emitting ``event_to_dict``-shaped frames so the TS
    extension is unchanged. ``stdin`` is any line iterable, of ``str`` or of UTF-8
    ``bytes`` (the raw stdio path passes the binary stdin, gh #119); ``stdout`` needs
    ``write``.

    ``enable_cancel`` (the raw stdio path only) spins up a background reader so a
    ``cancel`` command can stop an in-flight turn cooperatively — the loop is single-
    threaded and, while pumping a turn's frames, never reads stdin (gh #67). It is off
    for every other caller so their synchronous, lazily-pulled input is untouched.

    ``extractors`` (gh #77) are the ``ToolExtractor``s wired into every turn: core emits
    an ``extraction`` frame ONLY when one is present. The ``--demo=tools`` path passes
    ``demo_extractors()`` (the same source the demo graph uses) so the ``extraction``
    frame the README/``--help``/CHANGELOG advertise is actually produced; every other
    caller leaves it ``()`` so a real agent's turns are unaffected.

    ``configurable`` (gh #127) is the ``langstage.toml`` ``[configurable]`` table
    (``HostConfig.configurable()``), forwarded as the graph's ``config["configurable"]``
    on every turn, as ``langstage-agui`` does. ag-ui-langgraph sets ``thread_id`` per
    run from the ``session_id``, so a ``thread_id`` key in the table can't redirect a
    session. ``None``/``{}`` forwards nothing, as before.
    """

    def emit(obj: dict[str, Any]) -> None:
        stdout.write(json.dumps(obj) + "\n")
        stdout.flush()

    # The spec loaded, but if it isn't a runnable graph (a factory function, an
    # uncompiled StateGraph, a bare value), core's build_agent blows up deep inside
    # ag-ui with a raw `AttributeError: 'function' object has no attribute 'nodes'`
    # that ISN'T a RuntimeError — so it used to escape the handler below and kill the
    # process right after `ready`, with no protocol `error` frame (gh #46). Guard here
    # with the same actionable message `--selfcheck` gives, so the runtime path
    # degrades to a frame instead of a crash on this documented footgun.
    graph_error = _runnable_graph_error(graph, spec)
    agui_agent: Any = None
    if graph_error is None:
        from .agui_stream import build_session_agent

        try:
            agui_agent = build_session_agent(graph, configurable=configurable)
        except Exception as exc:  # noqa: BLE001 — any build failure becomes an error frame, not a crash
            graph_error = f"{type(exc).__name__}: {exc}"

    # gh #152: the agent is built before `ready`, so `ready` can say which checkpointer
    # the served agent actually uses (its own, or the in-memory one core attaches when
    # the graph has none) and whether it survives a restart. The panel uses it to decide
    # whether a restored transcript needs the "may not remember" note. A graph that
    # could not be built has no checkpointer to report: `ready` then has only the
    # handshake, followed by the `error` frame, in the same order as before.
    # gh #89: every `ready` carries the handshake (version, protocol, capabilities), so
    # the extension can check the sidecar even when the agent itself is broken.
    ready: dict[str, Any] = {"type": "ready", **_handshake()}
    if agui_agent is not None:
        ready["checkpointer"] = _checkpointer_info(agui_agent)
    emit(ready)
    if graph_error is not None:
        emit({"type": "error", "error": graph_error})
        # gh #158: tell the caller the agent was never served, so the raw stdio path
        # exits 1 like the other startup failures, not 0 like a clean `shutdown`.
        return False

    intake = _CommandIntake(stdin, enabled=enable_cancel)

    # Per-session pending-interrupt state, tracked off the frames this loop emits —
    # the raw-protocol analogue of ``_ReplSink.pending_interrupts`` (gh #63). A turn
    # that ends on an ``interrupt`` leaves its session PENDING; the next turn on that
    # session (a resume that completes, or a fresh message) clears it. A ``decision``
    # for a session with nothing pending has no interrupt to resume, so it must error
    # rather than ack + drive a spurious turn (gh #65 — the non-empty sibling of the
    # empty-list case gh #33 already closed). Keyed per session_id/thread because the
    # sidecar can hold several sessions at once.
    # The value is the turn's ``interrupt`` frames, in order: several when parallel
    # branches each wait for an approval. A ``decision`` is checked against them before
    # it is ACKed: its verb (gh #117) and its shape (core #227).
    pending_interrupts: dict[str, list[dict[str, Any]]] = {}
    # gh #211: sessions whose saved thread was already checked for a pending interrupt.
    checked_sessions: set[str] = set()

    while True:
        raw = intake.next_command()
        if raw is _EOF:
            break
        if isinstance(raw, (_Undecodable, _ReadFailure)):
            emit({"type": "error", "error": raw.error})
            continue
        line = raw.strip()
        if not line:
            continue
        try:
            cmd = json.loads(line)
        except json.JSONDecodeError as e:
            emit({"type": "error", "error": f"invalid JSON: {e}"})
            continue
        # gh #80: a syntactically valid JSON scalar/array/null (a bare `"hi"`, `5`,
        # `[1,2]`, `null`, `true`) parses fine but has no `.get`, so dispatch would
        # crash the whole loop with an uncaught AttributeError — unwinding out of run()
        # and main() and tearing down every live session + in-process checkpointer.
        # Degrade to an `error` frame and continue, exactly like the invalid-JSON and
        # unknown-command siblings, so a bad line stays a recoverable frame.
        if not isinstance(cmd, dict):
            emit({"type": "error", "error": "command must be a JSON object"})
            continue

        ctype = cmd.get("type")
        if ctype == "shutdown":
            break

        session_id = cmd.get("session_id", "default")
        # gh #122: `session_id` becomes the graph's thread_id. A non-string one (null, a
        # number) used to reach AG-UI's RunAgentInput and come back as a raw Pydantic
        # dump naming `thread_id`, and an unhashable one (a list) crashed the pending-
        # interrupt lookup below. Reject it for every session command. A rejected
        # message/decision still ends its turn (gh #118), but that `turn_end` carries no
        # session_id: echoing the bad value back would hand the client a non-string id.
        if ctype in ("message", "decision", "cancel") and not isinstance(session_id, str):
            emit({"type": "error", "error": f"{ctype} 'session_id' must be a string"})
            if ctype != "cancel":  # a cancel never opens a turn
                emit({"type": "turn_end"})
            continue
        config = {"configurable": {"thread_id": session_id}}
        # gh #211: the first time this process sees a session, its saved thread may
        # already be paused (the sidecar restarted with a durable checkpointer). Track
        # that interrupt as pending, so a `decision` answers it and a `message` is
        # refused by the gh #134 guard instead of being acked and not delivered.
        if (ctype in ("message", "decision") and session_id not in checked_sessions
                and session_id not in pending_interrupts):
            checked_sessions.add(session_id)
            saved = _saved_interrupts(agui_agent, session_id)
            if saved:
                pending_interrupts[session_id] = saved

        agui_message: str | None = None
        agui_resume: Any = None
        if ctype == "message":
            content = cmd.get("content", "")
            # gh #113: a non-string `content` (a number, a bool, an object) slipped past
            # the empty check and reached AG-UI's UserMessage model, which answered with
            # a multi-line ValidationError naming internal content-part types. A list is
            # passed through as before: it is AG-UI's multimodal content shape.
            if content and not isinstance(content, (str, list)):
                emit({"type": "error", "error": "message 'content' must be a string"})
                emit({"type": "turn_end", "session_id": session_id})
                continue
            if not content:
                emit({"type": "error", "error": "message requires 'content'"})
                # gh #118: the rejection is still the END of the turn the client
                # opened. The protocol docs promise every `message` command
                # terminates with `turn_end`, and clients — the bundled VS Code
                # extension's runTurn included — resolve the turn on exactly
                # that frame. A bare `error` with no `turn_end` leaves the
                # client's turn pending forever (the stuck-spinner hang). Treat
                # the rejected message as a zero-length turn: error -> turn_end.
                emit({"type": "turn_end", "session_id": session_id})
                continue
            # gh #134: a message to a session paused on an interrupt doesn't resume it:
            # the turn just re-interrupts and the message never reaches the agent. It
            # used to be acked and silently dropped. Refuse it, like the gh #65 guard on
            # the other side (a decision with nothing pending), and leave the interrupt
            # pending so a `decision` can still answer it.
            if session_id in pending_interrupts:
                emit({"type": "error",
                      "error": f"session {session_id!r} is paused on a pending interrupt; "
                               "answer it with a `decision` command (a new message would "
                               "not reach the agent)"})
                emit({"type": "turn_end", "session_id": session_id})
                continue
            emit({"type": "ack", "ref": "message"})
            agui_message = content
        elif ctype == "decision":
            decisions = cmd.get("decisions")
            # An empty list is as invalid as a non-list: there's no interrupt to
            # resume, so it must error, not ack + drive a spurious turn — mirroring
            # the `message` path's empty-content rejection above. (gh #33)
            # gh #118: like the message rejection, the refusal still ends the
            # turn the resuming client opened — pair the error with `turn_end`.
            if not isinstance(decisions, (list, dict)) or not decisions:
                emit({"type": "error", "error": "decision requires a non-empty 'decisions' list"})
                emit({"type": "turn_end", "session_id": session_id})
                continue
            # ...and a well-formed decision still needs an interrupt to resume: if this
            # session has none pending, there is nothing to resume, so error rather than
            # ack + drive a spurious turn (the invariant the gh #33 comment states, for
            # the non-empty case it left open). (gh #65)
            if session_id not in pending_interrupts:
                emit({"type": "error",
                      "error": f"no interrupt pending for session {session_id!r}"})
                # gh #118: same as above — a refused resume still terminates the
                # client's waiting turn with `turn_end`.
                emit({"type": "turn_end", "session_id": session_id})
                continue
            # gh #117: every decision's verb must be one the pending interrupt allows
            # (aliases included, via core's normalize_decision). One that isn't is
            # refused like the guards above: error -> turn_end, no ack, and the
            # interrupt stays pending so a valid decision can still answer it. Accepted
            # decisions are forwarded unchanged (see ``_decision_allowed``).
            agui_resume, refusal = _resume_payload(
                decisions, pending_interrupts[session_id], session_id
            )
            if refusal is not None:
                emit({"type": "error", "error": refusal})
                emit({"type": "turn_end", "session_id": session_id})
                continue
            emit({"type": "ack", "ref": "decision"})
        elif ctype == "cancel":
            # A cancel that reaches the dispatch loop has no turn in flight for this
            # session — a cancel arriving DURING a turn is consumed by that turn's
            # cancel check below and never gets here. Reject it cleanly, like the
            # decision/message guards, rather than acking or crashing. (gh #67)
            emit({"type": "error",
                  "error": f"no turn in progress for session {session_id!r}"})
            continue
        else:
            emit({"type": "error", "error": f"unknown command type: {ctype!r}"})
            continue

        should_cancel = intake.cancel_check(session_id) if enable_cancel else None
        # gh #106: remember where this session's thread stood before a `message` turn,
        # so a cancel can roll the thread back instead of leaving the cancelled turn's
        # human message committed with no reply after it.
        pre_turn = (
            _thread_head(agui_agent, session_id)
            if enable_cancel and agui_message is not None else _NO_ROLLBACK
        )
        # Keep this turn's interrupt frames, so their allowed_decisions can validate the
        # decision that answers them (gh #117).
        turn_interrupts: list[dict[str, Any]] = []

        def turn_emit(frame: dict[str, Any]) -> None:
            if frame.get("type") == "interrupt":
                _add_interrupt(turn_interrupts, frame)
            emit(frame)

        # gh #187: stdout is the frame wire (or the --message reply). What a node, a tool
        # or a chatty SDK prints DURING the turn goes to stderr, as import-time prints
        # already do; a partial line there used to glue onto the next frame, and the panel
        # dropped that frame as non-JSON. Frames still reach the real stream: emit() writes
        # to the `stdout` this loop was handed, captured before the redirect.
        with agent_stdout_to_stderr():
            saw_interrupt, cancelled = _run_turn_agui(
                agui_agent, agui_message, agui_resume, config, max_result_len, turn_emit,
                should_cancel=should_cancel, extractors=extractors,
            )
        # gh #67: a cancelled turn emits `cancelled` (not `complete`) then `turn_end`,
        # and leaves the session/checkpointer intact — the next turn keeps memory. gh
        # #65: otherwise, this turn's interrupt-or-not is the session's new pending
        # state (an interrupt turn leaves it PENDING; anything else clears it).
        if cancelled:
            _rollback_thread(agui_agent, session_id, pre_turn)
            emit({"type": "cancelled", "session_id": session_id})
            pending_interrupts.pop(session_id, None)
        elif saw_interrupt:
            pending_interrupts[session_id] = turn_interrupts or [{}]
        else:
            pending_interrupts.pop(session_id, None)
        emit({"type": "turn_end", "session_id": session_id})

    # The loop served the agent and ended on `shutdown` or EOF. An `error` frame along
    # the way (a bad command, a turn the agent failed) was answered and the loop kept
    # serving, so it doesn't make this a failure.
    return True


def _runtime_versions() -> str:
    """``langstage-core X, ag-ui-langgraph Y`` for ``--version`` (gh #132): the sidecar
    is a thin bridge, so most runtime behavior is set by these two packages."""
    from importlib.metadata import PackageNotFoundError, version

    parts = []
    for dist in ("langstage-core", "ag-ui-langgraph"):
        try:
            parts.append(f"{dist} {version(dist)}")
        except PackageNotFoundError:
            parts.append(f"{dist} not installed")
    return ", ".join(parts)


class _VersionAction(argparse.Action):
    """``--version`` without argparse's line wrapping, so the line stays greppable."""

    def __init__(self, option_strings: Any, dest: str, **kwargs: Any) -> None:
        super().__init__(option_strings, dest, nargs=0, default=argparse.SUPPRESS, **kwargs)

    def __call__(self, parser: Any, namespace: Any, values: Any, option_string: Any = None) -> None:
        from langstage_vscode import __version__

        safe_write(f"langstage-vscode-sidecar {__version__} ({_runtime_versions()})\n")
        parser.exit()


def _checkpointer_info(agent: Any) -> dict[str, Any]:
    """The checkpointer the served agent uses, for the ``ready`` frame (gh #152).

    ``{"kind": <class name or None>, "durable": <bool>}``, read from the built agent's
    graph, so it reports what turns actually run with: the agent's own checkpointer,
    or the ``InMemorySaver`` core's ``build_agent`` attaches to a graph compiled without
    one. An in-memory saver (``InMemorySaver`` / its ``MemorySaver`` alias, or any class
    named like one) loses its threads when the process ends, so it is not durable; no
    saver at all (``None``, or LangGraph's ``True``/``False`` flags) is not durable
    either. Anything else (``SqliteSaver``, ``PostgresSaver``, ...) is taken to persist
    its threads outside the process."""
    saver = getattr(getattr(agent, "graph", None), "checkpointer", None)
    if saver is None or isinstance(saver, bool):
        return {"kind": None, "durable": False}
    kind = type(saver).__name__
    in_memory = "memory" in kind.lower()
    try:
        from langgraph.checkpoint.memory import InMemorySaver

        in_memory = in_memory or isinstance(saver, InMemorySaver)
    except ImportError:  # pragma: no cover - langgraph is a core dependency
        pass
    return {"kind": kind, "durable": not in_memory}


# ``_thread_head`` result meaning "don't roll back": the turn is not a cancellable
# ``message`` turn, or the checkpointer can't be read synchronously.
_NO_ROLLBACK = object()


def _thread_head(agent: Any, session_id: str) -> Any:
    """The session thread's latest checkpoint config before a turn (gh #106).

    Returns the checkpoint's config (it carries ``checkpoint_id``), ``None`` when the
    thread has no checkpoint yet, or ``_NO_ROLLBACK`` when the state can't be read
    here (no graph, or an async-only checkpointer that has no sync ``get_state``)."""
    graph = getattr(agent, "graph", None)
    if graph is None or getattr(graph, "checkpointer", None) is None:
        return _NO_ROLLBACK
    try:
        snap = graph.get_state({"configurable": {"thread_id": session_id}})
    except Exception:  # noqa: BLE001 — e.g. an async-only saver; skip the rollback
        return _NO_ROLLBACK
    cfg = getattr(snap, "config", None) or {}
    return cfg if cfg.get("configurable", {}).get("checkpoint_id") else None


def _add_interrupt(frames: list[dict[str, Any]], frame: dict[str, Any]) -> None:
    """Add an ``interrupt`` frame to the ones pending together, in place.

    Parallel branches can each pause for an approval, and each frame then has its own
    ``interrupt_id``. A frame asked again (the same id), or one with no id to tell it
    apart (an older core), replaces what it repeats."""
    iid = frame.get("interrupt_id")
    if iid is None or any(f.get("interrupt_id") is None for f in frames):
        frames[:] = [frame]
        return
    for i, known in enumerate(frames):
        if known["interrupt_id"] == iid:
            frames[i] = frame
            return
    frames.append(frame)


def _resume_payload(
    decisions: list[Any] | dict[str, Any], frames: list[dict[str, Any]], session_id: str
) -> tuple[Any, str | None]:
    """What resumes the graph with ``decisions``, or why they can't answer ``frames``.

    Returns ``(resume, None)`` or ``(None, reason)``. ``decisions`` is one list for a
    single pending interrupt, or ``{interrupt_id: list}`` with an answer for each one
    when several are pending: one list can't say which approval it is for."""
    if isinstance(decisions, list):
        if len(frames) > 1:
            ids = ", ".join(repr(f.get("interrupt_id")) for f in frames)
            return None, (
                f"session {session_id!r} has {len(frames)} approvals pending; answer each "
                f"one by its interrupt_id: {{interrupt_id: [decisions]}} for {ids}"
            )
        refusal = _decisions_refusal(decisions, frames[0], session_id)
        return (None, refusal) if refusal else (decisions_resume(decisions), None)

    by_id = {f.get("interrupt_id"): f for f in frames}
    unknown = [k for k in decisions if k not in by_id]
    if unknown:
        return None, f"no approval {unknown[0]!r} is pending for session {session_id!r}"
    missing = [i for i in by_id if i not in decisions]
    if missing:
        return None, f"approval {missing[0]!r} still needs an answer; answer all of them together"
    for iid, answer in decisions.items():
        if not isinstance(answer, list) or not answer:
            return None, f"approval {iid!r} requires a non-empty list of decisions"
        refusal = _decisions_refusal(answer, by_id[iid], session_id)
        if refusal:
            return None, refusal
    if len(frames) == 1:
        return decisions_resume(next(iter(decisions.values()))), None
    return decisions_resume(decisions), None


def _decisions_refusal(
    decisions: list[Any], frame: dict[str, Any], session_id: str
) -> str | None:
    """Why ``decisions`` can't answer the interrupt ``frame``, or None: every verb must
    be one it allows (gh #117), and core's own resume rules must accept the list."""
    allowed = _interrupt_allowed(frame)
    for d in decisions:
        verb = d.get("type") if isinstance(d, dict) else None
        if not isinstance(verb, str) or not verb.strip():
            return "each decision must be an object with a string 'type'"
        if _decision_allowed(verb, allowed) is None:
            return (
                f"decision {verb!r} is not allowed by the pending interrupt for "
                f"session {session_id!r}; allowed: "
                + (" | ".join(allowed) if allowed else "(none advertised)")
            )
    return "; ".join(decision_problems({"decisions": decisions}, frame)) or None


def _saved_interrupts(agent: Any, session_id: str) -> list[dict[str, Any]]:
    """The interrupts the session's saved thread is paused on, as ``interrupt`` frames.

    Empty when the thread isn't paused, has no checkpoint, or can't be read here
    (no graph, or an async-only checkpointer with no sync ``get_state``). A sidecar
    tracks pending interrupts from the frames it emitted, so after a restart (a window
    reload) with a durable checkpointer it didn't know the thread was still paused: a
    ``decision`` was refused as "no interrupt pending" and a ``message`` was acked and
    then not delivered (gh #211). This reads the checkpoint instead.
    """
    graph = getattr(agent, "graph", None)
    if graph is None or getattr(graph, "checkpointer", None) is None:
        return []
    try:
        snap = graph.get_state({"configurable": {"thread_id": session_id}})
    except Exception:  # noqa: BLE001 - e.g. an async-only saver: fall back to frames
        return []
    interrupts = [i for task in (getattr(snap, "tasks", None) or ())
                  for i in (getattr(task, "interrupts", None) or ())]
    if not interrupts:
        return []
    from langstage_core.agui import _normalize_interrupt

    frames: list[dict[str, Any]] = []
    for pending in interrupts:
        try:
            action_requests, review_configs, allowed = _normalize_interrupt(
                getattr(pending, "value", None))
        except Exception:  # noqa: BLE001 - an unreadable value: fall back to frames
            return []
        _add_interrupt(frames, {
            "type": "interrupt", "action_requests": action_requests,
            "review_configs": review_configs, "allowed_decisions": allowed,
            "interrupt_id": getattr(pending, "id", None),
        })
    return frames


def _rollback_thread(agent: Any, session_id: str, head: Any) -> None:
    """Undo a cancelled ``message`` turn's writes to the session thread (gh #106).

    A cancel aborts the turn after LangGraph has committed its input, so the thread
    kept the human message with no reply after it, and the next turn saw two human
    messages in a row. This puts the thread back where it was before the turn: it
    forks the pre-turn checkpoint to the head of the thread (LangGraph's
    ``update_state(..., as_node="__copy__")``) or, if the thread was empty, deletes it.
    Best effort: when the state can't be restored the thread is left as it was, which
    is the old behavior."""
    if head is _NO_ROLLBACK:
        return
    graph = agent.graph
    try:
        if head is None:
            graph.checkpointer.delete_thread(session_id)
        else:
            graph.update_state(head, None, as_node="__copy__")
    except Exception as exc:  # noqa: BLE001 — never let a rollback break the command loop
        import sys

        safe_write(f"note: could not roll back the cancelled turn: {exc}\n", sys.stderr)


def _run_turn_agui(
    agent: Any,
    message: str | None,
    resume: Any,
    config: dict[str, Any],
    max_result_len: int,
    emit: Callable[[dict[str, Any]], None],
    *,
    should_cancel: Callable[[], bool] | None = None,
    extractors: Iterable[Any] = (),
) -> tuple[bool, bool]:
    """Stream one turn through the in-process AG-UI adapter, emitting
    ``event_to_dict``-shaped frames (the sidecar's only streaming path, ADR 0003).

    Returns ``(saw_interrupt, cancelled)``: whether the turn emitted an ``interrupt``
    frame (so the session is left paused awaiting a decision, gh #65), and whether it
    was stopped early by a cooperative ``cancel`` (gh #67).

    ``should_cancel`` (raw stdio path only) drives a cooperative ``cancel`` on TWO
    fronts, both WITHOUT touching the session/checkpointer (so the next turn on this
    thread still has memory):

    - it is forwarded to the pump, which polls it WHILE awaiting each frame and, when
      it fires, cancels the in-flight turn's task — aborting the underlying ag-ui run
      at its next await point (its ``aclose()`` teardown runs) and yielding the
      ``STREAM_CANCELLED`` sentinel. This is the gh #93 fix: it stops a turn that
      produces NO frames for seconds (a node awaiting a slow model/tool), which the
      between-frames check alone can never catch;
    - it is ALSO checked here between frames, so when frames ARE flowing a ``cancel``
      still stops the stream promptly at the next frame boundary (gh #67).

    Either way the turn returns cancelled and the generator is closed (running the
    same teardown the natural-end path runs).

    ``extractors`` (gh #77) are forwarded to the AG-UI stream so an ``extraction`` frame
    is emitted when one is wired (the ``--demo=tools`` path); ``()`` otherwise.
    """
    from .agui_stream import STREAM_CANCELLED, stream_events_sync

    thread_id = config.get("configurable", {}).get("thread_id", "default")
    saw_interrupt = False
    stream = stream_events_sync(
        agent,
        message or "",
        thread_id,
        resume=resume,
        max_result_len=max_result_len,
        extractors=extractors,
        should_cancel=should_cancel,
    )
    try:
        for frame in stream:
            # gh #93: the pump aborted the turn WHILE it awaited a frame (a `cancel` on a
            # turn producing no frames — the case the between-frames check below can never
            # catch, since it only runs when a frame arrives). The underlying task is
            # already cancelled; stop here and report cancelled.
            if frame is STREAM_CANCELLED:
                stream.close()
                return saw_interrupt, True
            # gh #67: cooperative cancel between frames. When frames ARE flowing, a client
            # `cancel` (surfaced here between frames) stops the stream promptly; closing the
            # generator runs its teardown and cancels the ag-ui task.
            if should_cancel is not None and should_cancel():
                stream.close()
                return saw_interrupt, True
            if frame.get("type") == "interrupt":
                saw_interrupt = True
            emit(frame)
    except BrokenPipeError:
        # The client went away (or `--json | head` stopped reading). That isn't an
        # agent error, and an `error` frame would go to the same dead pipe and raise
        # again; let main() end quietly. (gh #163)
        raise
    except Exception as exc:  # noqa: BLE001 — surfaced to the client as an event
        emit({"type": "error", "error": f"{type(exc).__name__}: {exc}"})
    return saw_interrupt, False


# The keyless built-in demo agents shipped with the shared core, keyed by the
# value of `--demo` (see main()). Bare `--demo` selects "echo" — the plain token
# echo stub, unchanged since it was the sole demo through 0.5.20 — while
# `--demo=tools` selects the rich-frame demo that exercises every non-content
# frame type: tool_start/tool_end/extraction/reasoning/interrupt (gh #73). This
# mirrors the langstage-agui sibling's DEMO_SPECS map
# (langstage_core/agui/__main__.py) so the two keyless surfaces share the same
# {echo,tools} choices and the muscle memory transfers across the family.
DEMO_SPECS = {
    "echo": "langstage_core.demo.stub:graph",
    "tools": "langstage_core.demo.tools:graph",
}
# Backward-compatible alias for the echo stub — the sole `--demo` agent through
# 0.5.20. Kept so the --selfcheck fallback below (and any external reference)
# still names the keyless echo spec directly.
DEMO_AGENT_SPEC = DEMO_SPECS["echo"]


def _spec_base_dir(cfg: Any, *, launch_cwd: str, from_config: bool) -> str:
    """The directory core's ``load_agent_spec(..., base_dir=)`` resolves ``spec`` against.

    The sidecar ``chdir``s into the workspace BEFORE importing the agent (gh #88), so by
    load time the cwd is no longer where the user typed the spec. Core (>=1.0.36) owns
    the rest of spec handling: it strips whitespace (gh #135), expands ``~`` (gh #125),
    rebases a relative file-form ``[agent] spec`` onto its langstage.toml's directory
    (gh #123), and resolves a relative file path, or retries a project-local dotted
    ``pkg.mod:attr``, from ``base_dir``. The sidecar only has to say which directory:

    - a spec named in a langstage.toml -> that file's directory
      (``cfg.toml_dir_for("agent_spec")``), so a dotted spec there resolves like the
      file form does;
    - anything else (``--agent``, ``LANGSTAGE_AGENT_SPEC``) -> the launch cwd, captured
      before the chdir, where the user typed it (cli gh #30).

    This replaces the local ``_absolutize_spec_path`` pre-pass, which ran
    ``os.path.abspath`` before any ``~`` expansion and so turned ``~/a.py:graph`` into
    ``<cwd>/~/a.py`` (gh #125).
    """
    toml_dir = cfg.toml_dir_for("agent_spec") if from_config else None
    return str(toml_dir) if toml_dir is not None else launch_cwd


def _apply_workspace_error(root: Any) -> str | None:
    """Apply the resolved workspace root; return an actionable message if it can't be.

    Core's ``apply_workspace`` creates a missing root (intended), but a root that is an
    existing FILE raised an uncaught ``FileExistsError`` out of ``main()``: a traceback,
    no frame, a dead sidecar before ``ready``, and a crashed ``--selfcheck`` (gh #121).
    """
    try:
        apply_workspace(root)
    except (FileExistsError, NotADirectoryError):
        return f"workspace root {str(root)!r} is not a directory"
    except OSError as exc:
        return f"workspace root {str(root)!r} is not usable: {type(exc).__name__}: {exc}"
    return None


def _load_spec(spec: str, *, base_dir: str | None) -> Any:
    """Load ``spec`` through core, with the workspace as a second import root for a
    dotted spec (gh #116).

    The extension spawns ``python -m langstage_vscode`` with cwd == the workspace, so
    the workspace is on ``sys.path`` and a workspace-local ``my_agent:graph`` loads in
    chat. The console script (``--selfcheck`` / ``--message``) has only its ``bin/``
    directory there, and core's own fallback searches ``base_dir`` (the launch cwd), so
    a preflight launched from outside the workspace false-FAILed. When core can't find
    a dotted spec's package from ``base_dir``, retry with the workspace as ``base_dir``:
    core applies the same guard (only when the spec's own package is missing and exists
    there), so this can't mask a missing dependency. The first error is the one
    reported if both fail.
    """
    from langstage_core.host.loader import is_file_spec, parse_agent_spec

    try:
        return load_agent_spec(spec, base_dir=base_dir, stdout_to_stderr=True)
    except ModuleNotFoundError:
        ws = str(workspace_root())
        same_dir = base_dir is not None and (
            os.path.normcase(os.path.abspath(base_dir)) == os.path.normcase(ws)
        )
        if same_dir or is_file_spec(parse_agent_spec(spec)[0]):
            raise
        try:
            return load_agent_spec(spec, base_dir=ws, stdout_to_stderr=True)
        except ModuleNotFoundError:
            pass
        raise


def _agent_key_typos(cfg: Any) -> list[str]:
    """Unknown ``langstage.toml`` keys that were probably meant to name the agent:
    anything under an ``[agent]``/``[agents]`` table, or a ``spec`` key in any table
    (gh #124)."""
    try:
        unknown = cfg.unknown_toml_keys()
    except Exception:  # noqa: BLE001 - a diagnostic must never break the preflight
        return []
    return [
        k for k in unknown
        if k.split(".")[0] in ("agent", "agents") or k.split(".")[-1] in ("spec", "agent_spec")
    ]


def _malformed_tomls(cfg: Any) -> list[dict]:
    """``langstage.toml`` files found on the search path but dropped because they don't
    parse: ``[{"path", "error"}]`` (gh #169)."""
    try:
        return list(cfg.malformed_toml())
    except Exception:  # noqa: BLE001 - a diagnostic must never break the preflight
        return []


def _ignored_spec_reason(cfg: Any) -> str | None:
    """Why no agent spec resolved when the config *tried* to name one: a typo'd key
    (gh #124) or a langstage.toml that doesn't parse (gh #169). ``None`` when nothing
    was configured at all. Shared by ``--selfcheck`` and the run path (gh #171)."""
    typos = _agent_key_typos(cfg)
    if typos:
        return (
            f"langstage.toml has unknown keys that look like one: {', '.join(typos)} "
            "(expected `[agent]` + `spec = ...`)"
        )
    malformed = _malformed_tomls(cfg)
    if malformed:
        files = "; ".join(f"{m['path']} ({m['error']})" for m in malformed)
        return f"a config file was ignored because it doesn't parse: {files}"
    return None


# `--selfcheck` exit code for an agent whose preflight turn paused on an interrupt
# (gh #130) — the same "paused awaiting a decision" code `--message` / `--repl` use.
# The LangStage family exit codes (core ADR 0007,
# https://github.com/dkedar7/langstage-core/blob/main/docs/adr/0007-family-exit-codes.md):
# 0 ok / 1 failed / 2 paused on a HITL interrupt / 64 usage error. Defined locally (not
# imported from langstage_core.cli) so the sidecar doesn't need core >= 1.0.38.
EXIT_OK = 0
EXIT_FAIL = 1
EXIT_PAUSED = 2
EXIT_USAGE = 64


class _ArgumentParser(argparse.ArgumentParser):
    """argparse exits 2 on a usage error, which the family reserves for "paused"; exit
    64 instead (ADR 0007). The message format is unchanged."""

    def error(self, message: str):  # type: ignore[override]
        import sys

        self.print_usage(sys.stderr)
        self.exit(EXIT_USAGE, f"{self.prog}: error: {message}\n")


SELFCHECK_PAUSED_EXIT = EXIT_PAUSED


def _selfcheck(
    spec: str,
    cfg: Any,
    *,
    as_json: bool,
    base_dir: str | None = None,
    configurable: dict[str, Any] | None = None,
    demo_fallback: bool = False,
) -> int:
    """Preflight the spawned interpreter + agent spec, then exit 0/non-zero.

    ``demo_fallback`` means no agent is configured and ``spec`` is the demo stub, so a
    pass only proves the runtime works. The verdict says so (``--json`` adds
    ``"demo_fallback": true``), and if a ``langstage.toml`` key that looks like a typo'd
    agent spec was ignored, or a ``langstage.toml`` was dropped because it doesn't parse,
    it FAILs rather than validating the stub (gh #124, gh #169).

    Answers the question the VS Code extension needs before wiring up the chat
    participant: does this interpreter have a working sidecar, and does the
    configured spec load into a *runnable* graph? Several misconfigs — most
    sharply a spec that points at a factory/module rather than the compiled
    graph — otherwise stay invisible until the first ``@langstage`` message, where
    they surface as a cryptic ``'...' object has no attribute 'stream'``. (gh #21)
    """
    import sys

    from langstage_vscode import __version__

    # gh #152: the served agent's checkpointer, from the preflight turn's `ready` frame,
    # added to the --json verdict once the agent has been built.
    checkpointer: dict[str, Any] | None = None

    def verdict(
        ok: bool, msg: str, traceback: str | None = None, *, paused: bool = False
    ) -> int:
        # gh #83: when --traceback / LANGSTAGE_DEBUG is on and the preflight turn errored,
        # core carries the crash's Python traceback in the error frame; thread it into the
        # verdict so a FAIL says WHERE, not just what — a "traceback" field in --json (CI can
        # log it) and printed under the FAIL line in text mode. Absent otherwise.
        if as_json:
            # gh #89: the same version / protocol / capabilities as the `ready` handshake,
            # so a script can check them without driving the stdio loop.
            payload = {
                "type": "selfcheck", "ok": ok, "spec": spec, "message": msg, **_handshake(),
            }
            if demo_fallback:
                payload["demo_fallback"] = True
            if traceback:
                payload["traceback"] = traceback
            if paused:
                payload["interrupt"] = True
            if checkpointer is not None:
                payload["checkpointer"] = checkpointer
            sys.stdout.write(json.dumps(payload) + "\n")
            sys.stdout.flush()
        else:
            # The message echoes the user's spec, which may not encode on a cp1252
            # stderr; write it console-safe like every other human-readable path.
            label = "OK: " if ok else ("PAUSED: " if paused else "FAIL: ")
            safe_write(label + msg + "\n", sys.stderr)
            if traceback:
                safe_write(traceback if traceback.endswith("\n") else traceback + "\n", sys.stderr)
        if paused:
            return SELFCHECK_PAUSED_EXIT
        return 0 if ok else 1

    # gh #124: no agent resolved, but the toml has a key that looks like a typo'd spec
    # (`[agent] specc`, an `[agents]` table). Validating the stub here would green-light
    # the very misconfiguration `--show-config` flags, so FAIL and name the key.
    if demo_fallback:
        typos = _agent_key_typos(cfg)
        if typos:
            return verdict(
                False,
                "no agent spec resolved, and langstage.toml has unknown keys that look like "
                f"one: {', '.join(typos)} (expected `[agent]` + `spec = ...`). Not validating "
                "the demo stub in its place; pass --demo to check the runtime alone.",
            )
        # gh #169: the residual -- the toml didn't parse at all, so its whole [agent]
        # table was dropped. Validating the stub would be just as false a green.
        malformed = _malformed_tomls(cfg)
        if malformed:
            files = "; ".join(f"{m['path']} ({m['error']})" for m in malformed)
            return verdict(
                False,
                f"no agent spec resolved, and a config file was ignored because it doesn't "
                f"parse: {files}. Not validating the demo stub in its place; fix the file, "
                "or pass --demo to check the runtime alone.",
            )

    # Publish the resolved workspace to the agent's env (canonical + legacy names).
    # The cwd half of "same as the real run path" — os.chdir(workspace_root()) — is done
    # below, AFTER the spec resolves, exactly like run() (gh #79). An unusable root (a
    # file) is a FAIL verdict, not a traceback (gh #121).
    ws_error = _apply_workspace_error(cfg.workspace_root)
    if ws_error is not None:
        return verdict(False, ws_error)

    # gh #79 + gh #88: enter the workspace as cwd BEFORE importing the agent — and before
    # driving the preflight turn — so the whole preflight is faithful to the real run path,
    # where the extension spawns the sidecar with cwd == workspace. gh #79 moved the TURN
    # into the workspace; gh #88 moves the IMPORT there too — the residual — so an agent
    # that does module-level (import-time) relative I/O (loading a prompt/config/data file)
    # loads the same way it will at runtime, instead of false-FAILing from the LAUNCH cwd.
    # A relative spec still resolves from where the user pointed (cli gh #30), not from
    # inside the workspace: ``base_dir`` is the launch cwd (or the langstage.toml's dir for
    # a toml-named spec), handed to core's loader — see ``_spec_base_dir``.
    # ("selfcheck != runtime -> false result" class, cf. the agui path #28.)
    os.chdir(workspace_root())

    # 1. The spec must import.
    try:
        # Import-time prints go to stderr: stdout is the NDJSON protocol / --json /
        # reply channel on every sidecar path, so a banner there would corrupt it.
        graph = _load_spec(spec, base_dir=base_dir)
    except Exception as exc:  # noqa: BLE001 — reported as the verdict
        return verdict(
            False,
            f"agent spec {spec!r} failed to load: {type(exc).__name__}: {exc}",
            traceback=_load_traceback(),  # gh #197
        )

    # 2. Runnable check — the sharp case: it loaded, but it isn't a CompiledGraph.
    # Name the spec and what it actually loaded instead of deferring to a
    # first-message AttributeError. Shares the message with the runtime path (gh #46).
    runnable_error = _runnable_graph_error(graph, spec)
    if runnable_error is not None:
        return verdict(False, runnable_error)

    # 3. Drive one real turn through the actual command loop and assert the
    # documented terminal sequence (ready -> ack -> content... -> complete ->
    # turn_end), with no error frame.
    import io

    commands = [
        json.dumps({"type": "message", "content": "selfcheck ping"}),
        json.dumps({"type": "shutdown"}),
    ]
    out = io.StringIO()
    run(graph, iter(commands), out, configurable=configurable)
    frames = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
    types = [f.get("type") for f in frames]
    checkpointer = next(
        (f["checkpointer"] for f in frames if f.get("type") == "ready" and "checkpointer" in f),
        None,
    )

    if "error" in types:
        err_frame = next(f for f in frames if f.get("type") == "error")
        err = err_frame.get("error")
        return verdict(
            False,
            f"agent spec {spec!r} errored driving a turn: {err}",
            traceback=err_frame.get("traceback"),
        )
    if "complete" not in types or "turn_end" not in types:
        return verdict(
            False, f"agent spec {spec!r} did not complete a turn (frames: {types})"
        )

    # gh #130: an interrupt turn still ends `complete -> turn_end`, but the agent paused
    # without replying. Report the pause as its own verdict: ok false, "interrupt": true,
    # exit 2 (the code --message uses for it), so a script can tell it from a reply.
    # gh #155: since extension 0.6.0 the editor can answer the pause (the panel's
    # approval card, @langstage's decision buttons), so the message says where it is
    # answered instead of claiming approval is not wired into the chat UI. ASCII only:
    # the text verdict goes to a stderr that may be cp1252.
    if "interrupt" in types:
        return verdict(
            False,
            f"agent spec {spec!r} paused on a human-in-the-loop interrupt on its first "
            "turn instead of replying. In the editor, the LangStage panel shows an "
            "approval card to answer it, and @langstage shows decision buttons (Approve, "
            "Reject, ...); from the CLI, --repl answers it inline with `:decision <verb>`.",
            paused=True,
        )

    ok_msg = (
        f"langstage-vscode {__version__} - {spec} drove a turn; interpreter has a working sidecar."
    )
    if demo_fallback:
        ok_msg += " (no agent configured: validated the runtime with the demo stub only)"
    return verdict(True, ok_msg)


# The longest action name / verb the interrupt notice prints before cutting it off.
_NOTICE_TEXT_MAX = 80

# A name made only of these needs no quoting in the notice: every real tool name and
# the README's own examples (``confirm``, ``approve_tool``, ``fs.delete``).
_PLAIN_NAME = re.compile(r"[A-Za-z0-9_.:/@+-]+\Z")

# Unicode categories that never belong in one line of CLI chrome: control characters
# (newline, ESC, ...), format characters (bidi overrides, zero-width joiners), lone
# surrogates, private use, unassigned, and the line / paragraph separators.
_NOTICE_UNSAFE = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})


def _one_line(value: Any) -> str:
    """``str(value)`` as one line with no control or format characters (they become
    spaces, and whitespace runs collapse to one space). ``_notice_text`` adds the
    length cap; a refusal reason that quotes core's checks uses this uncapped, since
    it can name the agent's tools (gh #184)."""
    text = "".join(
        " " if unicodedata.category(ch) in _NOTICE_UNSAFE else ch for ch in str(value)
    )
    return " ".join(text.split())


def _notice_text(value: Any) -> str:
    """``value`` as one safe line of text for the interrupt notice, or ``""``.

    An action name (and a decision verb) comes from the agent's interrupt payload, so
    it is untrusted: a tool name is whatever the graph says it is. It is printed in the
    notice a person reads before approving, so it must not be able to start a new
    notice line, forge an ``allowed:`` segment or send terminal escapes (gh #182).
    Control and format characters become spaces, runs of whitespace collapse to one
    space, and the result is capped at ``_NOTICE_TEXT_MAX`` characters. Only scalars
    count as a name; a dict or list is not one."""
    if value is None or isinstance(value, (dict, list, tuple, set, bytes, bytearray)):
        return ""
    text = _one_line(value)
    if len(text) > _NOTICE_TEXT_MAX:
        text = text[: _NOTICE_TEXT_MAX - 3].rstrip() + "..."
    return text


def _notice_name(value: Any) -> str:
    """``_notice_text`` for an action name, quoted unless it is a plain token.

    The notice joins names with ``, `` and follows them with ``allowed: ...`` on the
    same line, so a name with spaces, commas or quotes is put in double quotes: a tool
    called ``x   allowed: approve`` reads as one odd name, not as extra notice text."""
    text = _notice_text(value)
    if not text or _PLAIN_NAME.match(text):
        return text
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _interrupt_action_name(req: Any) -> str:
    """The display name of one entry of ``action_requests``, or ``""`` if it has none.

    Three shapes reach the wire (the panel's ``summarizeActions`` in
    ``extension/src/hitl.ts`` reads the same ones):

    - LangChain's ``HumanInTheLoopMiddleware`` sends its ``ActionRequest`` unchanged:
      ``{"name": "delete_file", "args": {...}, "description": "..."}`` (gh #182);
    - the standard HumanInterrupt LIST ``interrupt([{...}])`` is UNWRAPPED to
      ``{"action": "approve_tool", "args": {...}}`` (gh #40/#44);
    - a single-dict ``interrupt({...})`` keeps the request NESTED:
      ``{"action_request": {"action": "confirm", ...}, "description": "..."}``.

    A keyed-dict interrupt may name a ``tool`` instead. The nested request is read
    first, then the top level; within each, ``name`` before ``action``, as the panel
    does."""
    if not isinstance(req, dict):
        return ""
    inner = req.get("action_request")
    sources = [inner, req] if isinstance(inner, dict) else [req]
    for key_set in (("name", "action"), ("tool",)):
        for src in sources:
            for key in key_set:
                name = _notice_name(src.get(key))
                if name:
                    return name
    return ""


def _interrupt_actions(frame: dict[str, Any]) -> list[str]:
    """Pull the human-readable action name(s) out of an ``interrupt`` frame's
    ``action_requests``, tolerating every shape the core normalizer emits (see
    ``_interrupt_action_name``). Each name is one safe line of text; a missing or odd
    entry contributes nothing rather than raising."""
    requests = frame.get("action_requests")
    if not isinstance(requests, list):
        return []
    return [name for name in map(_interrupt_action_name, requests) if name]


def _interrupt_action_decisions(frame: dict[str, Any]) -> list[tuple[str, list[str]]]:
    """``(name, verbs)`` per named action, when the actions don't all allow the same
    verbs; ``[]`` when they do (or when the frame doesn't say).

    ``HumanInTheLoopMiddleware`` sends one ``review_configs`` entry per action, and the
    frame's ``allowed_decisions`` is their union. With one tool that may be edited and
    one that may only be approved or rejected, the union alone would offer ``edit`` for
    both, so the notice says which verbs belong to which action. The pairing is core's
    (``resume._allowed_for``): index-aligned when the lists are the same length, else
    by ``action_name``."""
    requests = frame.get("action_requests")
    configs = frame.get("review_configs")
    if not isinstance(requests, list) or not isinstance(configs, list) or not configs:
        return []
    out: list[tuple[str, list[str]]] = []
    for i, req in enumerate(requests):
        name = _interrupt_action_name(req)
        if not name:
            continue
        if len(configs) == len(requests):
            rc = configs[i]
        else:
            raw = req.get("name") if isinstance(req, dict) else None
            rc = next(
                (c for c in configs if isinstance(c, dict) and c.get("action_name") == raw),
                None,
            )
        allowed = rc.get("allowed_decisions") if isinstance(rc, dict) else None
        if not isinstance(allowed, (list, tuple)) or not allowed:
            return []  # one action without its own list: the frame-level line stands
        out.append((name, [v for v in map(_notice_text, allowed) if v]))
    if len(out) < 2 or all(set(verbs) == set(out[0][1]) for _, verbs in out):
        return []
    return out


def _interrupt_action_count(frame: dict[str, Any]) -> int:
    """How many decisions an answer to ``frame`` must carry.

    Core's resume check (``decision_problems``) wants one decision per entry of
    ``action_requests``, so a ``HumanInTheLoopMiddleware`` interrupt holding parallel
    tool calls needs one per call (gh #184). A frame without a non-empty
    ``action_requests`` list takes a single decision."""
    requests = frame.get("action_requests")
    return len(requests) if isinstance(requests, list) and requests else 1


# The explicit `--repl` form for answering a pending interrupt, in the same
# `:`-prefixed command namespace as `:quit` (see ``_REPL_QUIT``). Named here because
# the interrupt notice prints it as the literal syntax to type (gh #63).
_DECISION_CMD = ":decision"


def _interrupt_allowed(frame: dict[str, Any]) -> list[str]:
    """The decision verbs THIS interrupt advertises, straight from the frame.

    The single source of truth for what an answer may say: the notice prints it, the
    REPL parser validates against it, and neither hard-codes a verb list — a middleware
    that allows only ``approve``/``reject`` must not have ``edit`` offered or accepted
    (gh #63)."""
    return [str(d) for d in (frame.get("allowed_decisions") or [])]


def _decision_allowed(verb: Any, allowed: list[str]) -> str | None:
    """The canonical verb for a decision ``verb`` if the interrupt advertising
    ``allowed`` accepts it, else ``None``.

    Both drivers (the raw stdio ``decision`` handler and ``--repl``) check through
    here, so they accept and refuse exactly the same input (gh #117). It is core's
    ``normalize_decision``: case-insensitive, and the legacy aliases ``accept`` /
    ``ignore`` / ``response`` count as ``approve`` / ``reject`` / ``respond``.

    The verb is only checked here, never rewritten. The decision goes to the graph as
    the client spelled it: core rewrites aliases for a HumanInTheLoopMiddleware request,
    which needs canonical verbs, and passes every other interrupt its payload verbatim,
    because that graph reads its own vocabulary."""
    return normalize_decision(verb, allowed)


# Payload grammar per decision verb, for rendering usage hints and parsing a REPL
# answer line. NOTE: which verbs are ACCEPTED never comes from here — that is always
# the frame's own ``allowed_decisions`` (see ``_interrupt_allowed``). This table only
# describes what a given verb's payload looks like, for the four canonical langchain
# HITL decisions (``ApproveDecision``/``RejectDecision``/``RespondDecision``/
# ``EditDecision``). ``(required, kind)``; ``kind=None`` means "takes no payload".
_DECISION_ARGS: dict[str, tuple[bool, str | None]] = {
    "approve": (False, None),
    "reject": (False, "text"),  # optional message explaining the rejection
    "respond": (True, "text"),  # required message answering on the tool's behalf
    "edit": (True, "json"),  # required object, e.g. {"edited_action": {...}}
}
# An advertised verb this build has never heard of: accept it (the frame says it is
# valid) with an optional free-text payload, rather than refusing something the agent
# explicitly allows.
_DECISION_ARGS_DEFAULT: tuple[bool, str | None] = (False, "text")


# The per-action answer form the notice and refusal hints print (gh #184).
_LIST_EXAMPLE = '[{"type": "approve"}, {"type": "reject"}]'


def _decision_usage(verb: str) -> str:
    """One token of usage help for ``verb`` — ``approve`` / ``reject [<text>]`` /
    ``respond <text>`` / ``edit <json>``."""
    required, kind = _DECISION_ARGS.get(verb, _DECISION_ARGS_DEFAULT)
    if kind is None:
        return verb
    return f"{verb} <{kind}>" if required else f"{verb} [<{kind}>]"


def _format_interrupt_notice(frame: dict[str, Any], *, repl: bool = False) -> str:
    """Render the concise human-mode notice for an ``interrupt`` turn.

    ASCII-only on purpose: this is CLI chrome that must survive a cp1252 (strict)
    console/pipe unmangled (the same constraint the em-dash-free ``--help`` and the
    ``safe_write`` guard enforce), so no ``U+23F8`` pause glyph. Names the pending
    action(s) and the decisions the frame advertises.

    The closing line depends on WHO can answer (gh #63): one-shot ``--message`` has no
    way to answer (the process exits), so it points at the raw ``decision`` command;
    ``--repl`` CAN answer inline, so it prints the literal syntax to type — built from
    this frame's own advertised verbs, never a hard-coded list, so an interrupt that
    allows only ``approve``/``reject`` never advertises ``edit``."""
    actions = _interrupt_actions(frame)
    allowed = _interrupt_allowed(frame)
    shown = [v for v in map(_notice_text, allowed) if v]
    per_action = _interrupt_action_decisions(frame)
    lines = ["interrupt: agent paused awaiting a decision"]
    detail = []
    if per_action:
        detail.append(
            "action: "
            + ", ".join(f"{name} ({' | '.join(verbs)})" for name, verbs in per_action)
        )
    elif actions:
        detail.append("action: " + ", ".join(actions))
    if shown:
        detail.append("allowed: " + " | ".join(shown))
    if detail:
        lines.append("  " + "   ".join(detail))
    if not repl:
        lines.append("  resume by sending a `decision` command (add --json to see the full request)")
        return "\n".join(lines) + "\n"
    lines.append(
        f"  answer it here: `{_DECISION_CMD} <verb>` (or a bare `<verb>`) using a verb above"
    )
    count = _interrupt_action_count(frame)
    if count > 1:
        lines.append(
            f"  one verb answers all {count} actions; to answer each one, give a JSON "
            f"list in order: `{_DECISION_CMD} " + _LIST_EXAMPLE + "`"
        )
    payloads = [_decision_usage(v) for v in shown if _DECISION_ARGS.get(v, _DECISION_ARGS_DEFAULT)[1]]
    if payloads:
        lines.append("  payloads: " + " | ".join(payloads))
    return "\n".join(lines) + "\n"


class _OneShotSink:
    """A write-only NDJSON sink handed to ``run()`` in place of an in-memory
    ``StringIO`` buffer, so a one-shot ``--message`` turn streams to the real stdout
    frame-by-frame instead of buffering the whole turn and dumping it at the end
    (gh #50).

    ``run()`` writes one ``event_to_dict`` frame per line (and ``flush()``es after
    each); this sink forwards them the instant they arrive:

    - ``--json``: write every frame to stdout as it's emitted (error frames included,
      matching the buffered contract) — a genuine streaming NDJSON source, so
      ``... --message x --json | jq -c .`` sees frames live instead of all at once.
    - human mode: print each ``content`` frame's text as it arrives (the reply types
      out live, with no trailing newline until the turn ends), routing ``error``
      frames to stderr and keeping stdout the clean reply channel.

    Either way it records whether any ``error`` frame appeared, for the ``0`` clean /
    non-zero on error exit contract ``--message`` has carried since gh #48, and — new
    in gh #58 — whether the turn ended on a HITL ``interrupt`` (no ``content``), which
    used to render as a silent blank exit-0 indistinguishable from an empty reply.
    An interrupt turn now surfaces a concise notice to STDERR (keeping stdout the clean
    reply channel) and flags ``saw_interrupt`` so ``--message`` can exit with a distinct
    non-zero code; ``--json`` still forwards the raw ``interrupt`` frame verbatim (a
    consumer keys on ``type == "interrupt"``). Every write goes through ``safe_write``,
    so a non-Latin-1 char in the reply still degrades to an escape on a cp1252 stdout
    instead of crashing (gh #51 holds after the switch to streaming).
    """

    # Whether the interrupt notice should advertise the inline `--repl` answer syntax
    # (gh #63). False here: a one-shot `--message` process exits at turn_end, so it can
    # only point at the raw `decision` command. `_ReplSink` flips it.
    _interrupt_answerable = False

    def __init__(self, out: TextIO, err: TextIO, *, as_json: bool) -> None:
        self._out = out
        self._err = err
        self._as_json = as_json
        self._buf = ""
        self.saw_error = False
        self.saw_interrupt = False
        self.printed_reply = False
        self._line_open = False  # reply text is on stdout with no newline after it yet
        # The `message_id` of the last content frame rendered (gh #108 boundaries).
        self._message_id: Any = None

    def write(self, s: str) -> None:
        # run()'s emit() writes each frame as a single "<json>\n", but buffer and
        # split on newlines so a coalesced or partial write can't split a frame.
        self._buf += s
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            line = line.strip()
            if line:
                self._on_frame(line)

    def flush(self) -> None:
        self._out.flush()

    def _on_frame(self, line: str) -> None:
        try:
            frame = json.loads(line)
        except json.JSONDecodeError:
            return
        ftype = frame.get("type")
        if ftype == "error":
            self.saw_error = True
        elif ftype == "interrupt":
            # A turn that ends on a HITL interrupt (no content) — record it so the
            # one-shot exit code can flag the pause, before the --json early return
            # so it's tracked on both channels (gh #58).
            self.saw_interrupt = True

        if self._as_json:
            # Forward the frame verbatim (run() emitted it via json.dumps, so it's
            # already ASCII-safe), flushing so a piped consumer sees it immediately.
            # The raw `interrupt` frame rides this stream unchanged, so a --json
            # consumer already keys on it (gh #58).
            safe_write(line + "\n", self._out)
            self._out.flush()
            return

        if ftype == "content":
            text = frame.get("content", "")
            # gh #108: core (>=1.0.36) stamps every content frame with the `message_id`
            # of the AIMessage it belongs to, so a change of id is a message boundary
            # (two nodes' replies, planner -> answer). Render it as a paragraph break so
            # distinct messages aren't glued into one run-together line. Token chunks of
            # ONE message share an id, so streaming is unaffected; a frame without the
            # key (an older core, a test double) never introduces a break.
            mid = frame.get("message_id")
            if text and mid is not None:
                if self._message_id is not None and mid != self._message_id and self.printed_reply:
                    safe_write("\n\n", self._out)
                self._message_id = mid
            if text:
                safe_write(text, self._out)
                self._out.flush()
                self.printed_reply = self._line_open = True
        elif ftype == "error":
            # stdout stays the clean reply channel; surface the failure on stderr.
            safe_write(f"error: {frame.get('error', '')}\n", self._err)
            # gh #83: under --traceback / LANGSTAGE_DEBUG, core carries the failing turn's
            # Python traceback in the `error` frame — render it to STDERR (never stdout, so
            # a captured reply stays clean) so a developer sees WHERE the agent crashed, not
            # just the type + message. The key is absent unless debug is on, so default
            # output is byte-identical. --json forwards the frame verbatim above, so the
            # traceback already rides that stream; this is the text-mode surfacing.
            tb = frame.get("traceback")
            if tb:
                safe_write(tb if tb.endswith("\n") else tb + "\n", self._err)
            self._err.flush()
        elif ftype == "interrupt":
            # gh #58: never render an interrupt turn as blank. Surface a concise
            # notice on stderr (stdout stays the clean reply channel, exactly like the
            # error path) so a paused agent isn't invisible. The full request is on the
            # --json stream for a consumer that needs the payload.
            self.close_reply()  # in a terminal the notice starts on its own line
            safe_write(
                _format_interrupt_notice(frame, repl=self._interrupt_answerable), self._err
            )
            self._err.flush()

    def close_reply(self) -> None:
        """Terminate a live human-mode reply with the trailing newline the old
        ``print(reply)`` added, so the shell prompt returns on its own line. No-op in
        ``--json`` mode and when the turn produced no ``content``."""
        if self._line_open:
            self._line_open = False
            safe_write("\n", self._out)
            self._out.flush()


# Lines that end the interactive --repl session. `:quit` is the documented one
# (see the flag help + README); `:q`/`:exit` are conventional REPL aliases accepted
# for muscle memory. A bare EOF (Ctrl-D / closed stdin) ends the session too. These
# are checked BEFORE decision parsing, so `:quit` still works while an interrupt is
# pending — the always-available way out of a paused session (gh #63).
_REPL_QUIT = frozenset({":quit", ":q", ":exit"})


def _parse_repl_decision(
    text: str, allowed: list[str]
) -> tuple[dict[str, Any] | None, str | None]:
    """Parse one ``--repl`` answer line into a single decision dict.

    Returns ``(decision, None)`` on success or ``(None, reason)`` on refusal — the
    caller surfaces ``reason`` on stderr and re-prompts, so an unparseable answer is
    never silently downgraded to a fresh ``message`` (today's bug, gh #63) nor
    swallowed.

    ``text`` is the answer with any ``:decision`` prefix already stripped: a verb plus
    an optional payload. ``allowed`` is the pending frame's own ``allowed_decisions``
    and is the ONLY source of which verbs are valid — a verb the interrupt didn't
    advertise is refused even if it is a canonical HITL verb. Verbs resolve through
    ``_decision_allowed`` (the same check the raw stdio handler uses, gh #117):
    case-insensitive, legacy aliases accepted. The decision carries the frame's
    spelling, or the alias as typed.

    Payload grammar (see ``_DECISION_ARGS``):

    - no payload -> ``{"type": verb}`` (``approve``);
    - a JSON object -> merged into the decision, so the full typed shapes are reachable
      (``edit {"edited_action": {"name": "x", "args": {}}}``); the verb always wins the
      ``type`` key;
    - any other text -> ``{"type": verb, "message": text}`` (``respond``/``reject``,
      whose langchain shapes carry exactly a ``message``).
    """
    verb, _, payload = text.partition(" ")
    payload = payload.strip()
    canon = _decision_allowed(verb, allowed)
    if canon is None:
        return None, f"`{_notice_text(verb)}` is not a decision this interrupt allows"
    # Send the frame's spelling when the verb names an advertised entry, else the alias
    # as typed (lowercased). The payload grammar is looked up by the canonical verb.
    match = next((a for a in allowed if a.lower() == verb.lower()), verb.lower())
    # The frame's spelling is the agent's text: echo it only as one safe token.
    shown = _notice_text(match)

    required, kind = _DECISION_ARGS.get(canon, _DECISION_ARGS_DEFAULT)
    if kind is None and payload:
        # `approve some junk` is a typo or a misunderstanding, not an approval with a
        # note — refuse rather than send a decision carrying a field the shape has no
        # room for.
        return None, f"`{shown}` takes no payload (got {payload!r})"
    if required and not payload:
        return None, f"`{shown}` needs a payload -- {_decision_usage(canon)}"
    if not payload:
        return {"type": match}, None
    if kind == "json" or payload.startswith("{"):
        try:
            obj = json.loads(payload)
        except json.JSONDecodeError as exc:
            return None, f"`{shown}` payload is not valid JSON: {exc}"
        if not isinstance(obj, dict):
            return None, f"`{shown}` payload must be a JSON object -- {_decision_usage(canon)}"
        return {**obj, "type": match}, None
    return {"type": match, "message": payload}, None


def _repl_decisions(
    text: str, frame: dict[str, Any]
) -> tuple[list[dict[str, Any]] | None, str | None]:
    """The ``decisions`` list one ``--repl`` answer line sends to ``frame``.

    Returns ``(decisions, None)`` or ``(None, reason)``. Core wants one decision per
    waiting action (gh #184):

    - a verb (``approve``, ``reject <text>``, ...) answers every action the same way,
      as the panel and ``@langstage`` do. It goes out once per action;
    - a JSON list (``[{"type": "approve"}, {"type": "reject"}]``) answers each action
      in order, and must have exactly one decision per action.

    Either way the list is checked with core's own ``decision_problems`` before it is
    sent, so an answer core would refuse (``edit`` repeated onto an action that only
    allows ``approve``/``reject``, a list of the wrong length) is refused here, inline,
    and the interrupt stays pending."""
    allowed = _interrupt_allowed(frame)
    count = _interrupt_action_count(frame)
    repeated = not text.startswith("[")
    if repeated:
        decision, reason = _parse_repl_decision(text, allowed)
        if decision is None:
            return None, reason
        decisions = [dict(decision) for _ in range(count)]
    else:
        try:
            items = json.loads(text)
        except json.JSONDecodeError as exc:
            return None, f"the decision list is not valid JSON: {exc}"
        if not isinstance(items, list) or not items:
            return None, "a decision list must be a non-empty JSON list of objects"
        for i, item in enumerate(items, 1):
            verb = item.get("type") if isinstance(item, dict) else None
            if not isinstance(verb, str) or not verb.strip():
                return None, f'decision {i} must be an object with a string "type"'
            if _decision_allowed(verb, allowed) is None:
                return None, (
                    f"decision {i}: `{_notice_text(verb)}` is not a decision this "
                    "interrupt allows"
                )
        if len(items) != count:
            return None, (
                f"{count} action(s) are waiting but the list has {len(items)} "
                "decision(s); give one per action, in order"
            )
        decisions = items
    problems = decision_problems({"decisions": decisions}, frame)
    if problems:
        reason = "; ".join(_one_line(p) for p in problems)
        if repeated and count > 1:
            reason += (
                f" -- that verb can't answer all {count} actions; answer each one with "
                f"a JSON list in order, e.g. `{_DECISION_CMD} " + _LIST_EXAMPLE + "`"
            )
        return None, reason
    return decisions, None


def _decision_refusal_notice(
    text: str, reason: str, allowed: list[str], *, pending: bool, actions: int = 1
) -> str:
    """The stderr note for a ``--repl`` line that could not be answered as a decision.

    Obvious (names what was typed and why it was refused) and recoverable (says what
    state the session is actually in and what to type next) — the two halves of the
    "never silently misinterpret" contract (gh #63).

    ``pending`` picks which recovery hint is true: with an interrupt still pending, the
    next line gets another try, so repeat the syntax and the verbs THIS frame
    advertises plus the way out; with nothing pending (an explicit ``:decision`` typed
    out of context) there is nothing to answer, so say so and point back at plain chat.

    The chrome is ASCII-only (same cp1252 rule as the interrupt notice); the echoed
    input is whatever the user typed, and the ``safe_write`` writer guards that."""
    lines = [f"not a decision: {text!r} -- {reason}"]
    if pending:
        hint = (
            "  the interrupt is still pending -- answer with "
            f"`{_DECISION_CMD} <verb>` or a bare `<verb>`"
        )
        shown = [v for v in map(_notice_text, allowed) if v]
        if shown:
            hint += ": " + " | ".join(_decision_usage(v) for v in shown)
        lines.append(hint)
        if actions > 1:
            lines.append(
                f"  a verb answers all {actions} actions; a JSON list "
                f"(`{_DECISION_CMD} " + _LIST_EXAMPLE + "`) answers each one in order"
            )
        lines.append("  (`:quit` ends the session and leaves the interrupt unanswered)")
    else:
        lines.append(
            f"  `{_DECISION_CMD}` answers a pending HITL interrupt; nothing is paused right "
            "now, so send a plain line to chat"
        )
    return "\n".join(lines) + "\n"


class _ReplSink(_OneShotSink):
    """The multi-turn sink for interactive ``--repl``.

    ``--repl`` feeds ``run()`` one ``message`` command per input line and lets the
    SAME ``run()`` loop stay alive across turns — so a checkpointer-backed agent's
    memory persists (gh #54's invariant). This sink reuses ``_OneShotSink``'s live
    ``content`` rendering, ``error``-to-stderr routing, ``--json`` frame forwarding,
    ``saw_error`` tracking, the gh #58 ``interrupt``-notice-to-stderr surfacing, and
    cp1252-safe ``safe_write`` writes verbatim — the ONLY thing it adds is a per-turn
    boundary: ``run()`` emits ``turn_end`` after every turn, so on each one (in human
    mode) it closes off the streamed reply with the trailing newline ``_OneShotSink``
    would otherwise add just once, and resets for the next turn. In ``--json`` mode
    ``turn_end`` is forwarded verbatim like any other frame (the base class already
    does that), so the raw NDJSON stream is unbroken for a scripting consumer.

    An interrupt turn in a REPL session is surfaced (the stderr notice) but does NOT
    end the interactive session — like a per-turn ``error``, it is visible but
    non-fatal. It also leaves the session in a PENDING state (gh #63): the frame is
    kept in ``pending_interrupts`` so the REPL loop knows the next line must answer it
    (via ``decision``) rather than start a fresh ``message`` turn, and so
    ``_run_repl`` can tell an answered interrupt from one abandoned at exit.

    ``pending_interrupts`` tracks the LIVE session's state off the frames themselves:
    every ``ack`` (a new command was accepted) clears it and an ``interrupt`` sets it,
    so a resumed turn that interrupts AGAIN correctly stays pending, and a resumed turn
    that completes clears. ``run()`` writes frames synchronously into this sink and only
    then pulls the next input line, so by the time the REPL loop reads this attribute it
    already reflects the finished turn.

    The interrupt notice differs from the one-shot one here: ``--repl`` CAN answer, so
    it prints the literal syntax to type instead of pointing at the raw protocol.
    """

    _interrupt_answerable = True  # the notice advertises the inline answer syntax

    def __init__(self, out: TextIO, err: TextIO, *, as_json: bool) -> None:
        super().__init__(out, err, as_json=as_json)
        self.turns = 0  # number of turn_end boundaries seen (a driven turn ran)
        # The interrupt frames this session is currently paused on. See above.
        self.pending_interrupts: list[dict[str, Any]] = []

    def _on_frame(self, line: str) -> None:
        try:
            frame = json.loads(line)
        except json.JSONDecodeError:
            return
        ftype = frame.get("type")
        if ftype == "ack":
            # A command was accepted: whatever this session was paused on is being
            # acted on now (a `decision` answers it; a `message` starts a fresh turn).
            self.pending_interrupts = []
        elif ftype == "interrupt":
            _add_interrupt(self.pending_interrupts, frame)
        if ftype == "turn_end":
            self.turns += 1
            if not self._as_json:
                # Close the finished reply (trailing newline iff it printed anything)
                # and reset so the next turn streams onto its own line.
                self.close_reply()
                self.printed_reply = False
                self._message_id = None  # a new turn starts a fresh message sequence
                if len(self.pending_interrupts) > 1:
                    safe_write(
                        f"{len(self.pending_interrupts)} approvals are waiting: answer them "
                        "one at a time, in the order above (sent together after the last)\n",
                        self._err,
                    )
                    self._err.flush()
                return
        # Everything else — content, error, ready/ack/complete, and turn_end in
        # --json mode — is handled exactly as the one-shot sink handles it.
        super()._on_frame(line)


def _fresh_session(prefix: str) -> str:
    """A new session id (hence thread_id) for one ``--message`` run or ``--repl`` process.

    A constant id ("once", "repl") meant an agent with a durable checkpointer replayed
    every earlier run's history into the next one, and a run left paused on an
    interrupt made every later ``--message`` re-raise it and exit 2 (langstage-core
    #221, gh #174). The VS Code panel's own sessions stay persistent; only the CLI
    entry points get a fresh thread per invocation.
    """
    return f"{prefix}-{uuid.uuid4().hex}"


def _run_repl(
    graph: Any,
    *,
    spec: str | None,
    as_json: bool,
    stdin: Iterable[str] | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    session_id: str | None = None,
    prompt: str = "> ",
    show_prompt: bool | None = None,
    extractors: Iterable[Any] = (),
    configurable: dict[str, Any] | None = None,
) -> int:
    """Interactive multi-turn REPL: the conversational companion to one-shot
    ``--message`` (gh #56).

    Reads one prompt per input line, drives a turn, prints the assembled reply, and
    loops until EOF (Ctrl-D) or a ``:quit`` line. Because every turn goes through a
    single long-lived ``run()`` loop under one fixed ``session_id`` (hence one
    ``thread_id``), a checkpointer-backed agent REMEMBERS prior turns — the exact
    per-conversation shape the VS Code extension uses (gh #54), so it reproduces the
    real memory semantics instead of the fresh-process-per-turn shape that hides
    them. This is what makes the README's "does turn 2 remember turn 1?" caveat
    verifiable from the CLI in ten seconds ("tell it your name, ask on the next
    line").

    It is a thin front-end over the existing machinery: each input line becomes a
    ``{"type": "message", ...}`` command and EOF/``:quit`` becomes ``shutdown``, fed
    lazily to ``run()``; the reply is rendered by ``_ReplSink`` (a ``_OneShotSink``
    that also closes each turn's reply at ``turn_end``). Nothing about the turn,
    streaming, or ``safe_write`` plumbing is duplicated. ``--json`` composes with it
    (raw ``event_to_dict`` frames instead of assembled text), same as ``--message``.

    **Answering a HITL interrupt inline (gh #63).** When a turn ends on an
    ``interrupt``, the session is PENDING (``_ReplSink.pending_interrupts``) and the loop
    switches to DECISION MODE for the next line: it becomes a
    ``{"type": "decision", "session_id": ..., "decisions": [...]}`` command on the SAME
    session (so it lands on that thread's pending interrupt) instead of a fresh
    ``message``. This completes the ``interrupt`` -> ``decision`` round-trip from the
    CLI, which previously required hand-writing NDJSON over the raw protocol. The mode
    is explicit both ways:

    - ``:decision <verb> [payload]`` — the explicit form, in the same ``:``-prefixed
      namespace as ``:quit``, and the form the interrupt notice tells you to type. Used
      outside decision mode it is refused ("no interrupt is pending"), never sent as
      chat text.
    - a BARE ``<verb>`` — accepted only while pending, because that is the only state
      in which it is unambiguous. Outside decision mode a bare ``approve`` is ordinary
      chat text and still starts a normal turn, exactly as before.

    While pending, EVERY line is an answer attempt (``:quit`` excepted): one that
    doesn't parse into a verb the frame advertises is REFUSED on stderr and re-prompted,
    with the interrupt left pending. It is deliberately never downgraded to a fresh
    ``message`` — that silent downgrade is the gh #63 bug (the message just re-interrupts,
    so the answer looks accepted and the round-trip never completes).

    Exit codes: ``1`` if the agent could not even start a turn (e.g. a non-runnable
    spec, where ``run()`` emits an ``error`` and returns before any ``turn_end``); ``2``
    if the session ended (EOF/``:quit``) with an interrupt still PENDING — the same
    "paused awaiting a decision" signal one-shot ``--message`` has carried since gh #58,
    now that ``--repl`` is able to answer and so leaving one unanswered is a real
    outcome; otherwise ``0``, including a turn that interrupted and WAS answered, and a
    session that merely had a bad turn (per-turn ``error`` frames are surfaced to stderr
    but don't fail an interactive session).
    """
    import sys

    if session_id is None:
        session_id = _fresh_session("repl")
    stdin = sys.stdin if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr
    if show_prompt is None:
        # Only draw a prompt for a human at a real TTY, and never in --json mode
        # (machine-readable output). Scripted/piped stdin gets a clean channel.
        isatty = getattr(stdin, "isatty", None)
        show_prompt = (not as_json) and bool(isatty and isatty())

    lines = iter(stdin)
    sink = _ReplSink(stdout, stderr, as_json=as_json)

    def refuse(text: str, reason: str, frame: dict[str, Any] | None) -> None:
        """Surface a refused answer line on stderr (stdout stays the reply/NDJSON
        channel, exactly like the error and interrupt notices) and leave any pending
        interrupt pending, so the next line gets another try."""
        safe_write(
            _decision_refusal_notice(
                text,
                reason,
                _interrupt_allowed(frame or {}),
                pending=frame is not None,
                actions=_interrupt_action_count(frame or {}),
            ),
            stderr,
        )
        stderr.flush()

    def commands() -> Iterable[str]:
        """Translate REPL input lines into NDJSON commands for run(), lazily — so
        the prompt for turn N+1 is drawn only after turn N's reply has streamed.

        Laziness is also what makes decision mode correct: ``run()`` pulls the next
        line only after the previous turn's frames have gone through the sink, so
        ``sink.pending_interrupts`` here already reflects the finished turn."""
        # Answers given so far when several approvals are pending together, by id.
        answers: dict[str, list[dict[str, Any]]] = {}
        while True:
            # Read the live session's state fresh each iteration: an interrupt from the
            # turn that just finished puts this line in decision mode (gh #63).
            waiting = sink.pending_interrupts
            if len(waiting) < 2:
                answers.clear()
            pending = next((f for f in waiting if f.get("interrupt_id") not in answers), None)
            if show_prompt:
                # A distinct prompt makes the mode switch visible at a TTY, on top of
                # the notice the interrupt already printed.
                safe_write(("decision" + prompt) if pending else prompt, stderr)
                stderr.flush()
            line = next(lines, None)
            if line is None:  # EOF (Ctrl-D / closed stdin): end the session.
                if show_prompt:
                    safe_write("\n", stderr)  # move off the dangling prompt line
                    stderr.flush()
                yield json.dumps({"type": "shutdown"})
                return
            text = line.strip()
            if not text:
                continue  # blank line: re-prompt, don't drive an empty-content turn
            # Checked first, so `:quit` is always available — including as the way out
            # of a pending interrupt you don't want to answer.
            if text in _REPL_QUIT:
                yield json.dumps({"type": "shutdown"})
                return

            explicit = text == _DECISION_CMD or text.startswith(_DECISION_CMD + " ")
            if explicit or pending is not None:
                # Decision mode. Either the user asked for it explicitly with
                # `:decision ...`, or an interrupt is pending and EVERY line is an
                # answer attempt. A line that doesn't parse is refused out loud and
                # re-prompted — never silently downgraded to a `message` (which would
                # just re-interrupt and look like it worked, the gh #63 bug) and never
                # swallowed.
                answer = text[len(_DECISION_CMD):].strip() if explicit else text
                if pending is None:
                    refuse(text, "no interrupt is pending", None)
                    continue
                if not answer:
                    refuse(text, f"`{_DECISION_CMD}` needs a verb", pending)
                    continue
                # One decision per waiting action (gh #184), checked with core's
                # own resume rules before anything is sent.
                decisions, reason = _repl_decisions(answer, pending)
                if decisions is None:
                    refuse(text, reason or "unparseable", pending)
                    continue
                payload: Any = decisions
                if len(waiting) > 1:
                    # Parallel approvals: LangGraph resumes them together, so hold each
                    # answer until the last one is in.
                    answers[pending["interrupt_id"]] = decisions
                    left = [f for f in waiting if f["interrupt_id"] not in answers]
                    if left:
                        if not as_json:
                            safe_write(
                                f"approval {len(answers) + 1} of {len(waiting)}\n"
                                + _format_interrupt_notice(left[0], repl=True),
                                stderr,
                            )
                            stderr.flush()
                        continue
                    payload = dict(answers)
                    answers.clear()  # refused answers start over
                # Same session_id (hence thread_id) as the turn that interrupted, so
                # the decision resumes THAT pending interrupt (gh #63).
                yield json.dumps(
                    {
                        "type": "decision",
                        "session_id": session_id,
                        "decisions": payload,
                    }
                )
                continue

            yield json.dumps(
                {"type": "message", "session_id": session_id, "content": text}
            )

    run(graph, commands(), sink, spec=spec, extractors=extractors, configurable=configurable)

    # A pre-loop failure (e.g. a non-runnable spec) emits an error before any turn
    # ran, so no turn_end was seen — treat that as a hard start failure (exit 1),
    # mirroring --message.
    if sink.saw_error and sink.turns == 0:
        return 1
    # The session ended while the agent was still paused awaiting a decision: the same
    # "unanswered interrupt" signal --message has exited 2 on since gh #58. Before gh #63
    # --repl could not answer, so an interrupt was purely informational and this was 0;
    # now that answering is a first-class REPL action, walking away from one is a real,
    # scriptable outcome (`printf 'do it\napprove\n' | ... --repl; echo $?` -> 0 proves
    # the round-trip completed; 2 proves it did not).
    if sink.pending_interrupts:
        return 2
    # Clean termination — including an interrupt that WAS answered and resumed, and a
    # session that merely had a bad turn.
    return 0


def _run_once(
    graph: Any, message: str, *, spec: str | None, as_json: bool,
    extractors: Iterable[Any] = (),
    configurable: dict[str, Any] | None = None,
) -> int:
    """Drive exactly ONE turn with ``message`` and stream the result, then exit — no
    ``shutdown`` handshake required from the caller (gh #48).

    Human mode types out the assistant reply (the ``content`` frames) as it's
    produced; ``--json`` streams the raw ``event_to_dict`` frames (one per line) for
    scripting. Both stream frame-by-frame as ``run()`` emits them rather than
    buffering the whole turn and dumping it at the end (gh #50) — so a slow or
    token-streaming agent no longer looks frozen.

    Exit code is a three-way signal (gh #58): ``0`` on a clean reply, ``1`` if an
    ``error`` frame appears (the stdio loop's ``error`` contract), and ``2`` if the
    turn ended on a HITL ``interrupt`` (the agent paused awaiting a decision) — a
    distinct, scriptable code so an interrupt turn is no longer a silent blank exit-0
    indistinguishable from an empty reply. The notice is on stderr in human mode and
    the raw ``interrupt`` frame is on the ``--json`` stream; the exit code flags it on
    either. Internally this is the ``run()`` loop fed an in-memory
    ``[message, shutdown]`` script (like ``_selfcheck``), but writing to a streaming
    sink instead of a ``StringIO`` buffer.
    """
    import sys

    commands = [
        json.dumps({"type": "message", "session_id": _fresh_session("once"), "content": message}),
        json.dumps({"type": "shutdown"}),
    ]
    sink = _OneShotSink(sys.stdout, sys.stderr, as_json=as_json)
    run(graph, iter(commands), sink, spec=spec, extractors=extractors, configurable=configurable)
    sink.close_reply()  # human mode: close the streamed reply with a trailing newline

    if sink.saw_error:
        return 1
    if sink.saw_interrupt:
        return 2  # the turn paused on an interrupt awaiting a decision (gh #58)
    return 0


class _GuardedStdout:
    """``sys.stdout``, with a closed pipe reported the same way on every OS (gh #163).

    Writing to a pipe whose reader has gone raises ``BrokenPipeError`` on POSIX, but
    ``OSError: [Errno 22] Invalid argument`` on Windows. Only stdout writes are
    translated, so an agent's own ``OSError`` is still an agent error.
    """

    def __init__(self, stream: Any) -> None:
        self._stream = stream

    @staticmethod
    def _closed(exc: OSError) -> bool:
        import errno
        import sys

        return isinstance(exc, BrokenPipeError) or (sys.platform == "win32" and exc.errno == errno.EINVAL)

    def write(self, text: str) -> int:
        try:
            return self._stream.write(text)
        except OSError as exc:
            if self._closed(exc):
                raise BrokenPipeError(32, "stdout was closed") from exc
            raise

    def flush(self) -> None:
        try:
            self._stream.flush()
        except OSError as exc:
            if self._closed(exc):
                raise BrokenPipeError(32, "stdout was closed") from exc
            raise

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)


def _no_restore(reattach: bool = True) -> None:
    """``_move_wire_off_fd1``'s restore when nothing moved."""


def _move_wire_off_fd1(stream: Any) -> tuple[Any, Callable[..., None]]:
    """Give stdout's writes their own fd and point fd 1 at stderr (gh #189).

    stdout is the frame wire (or the one-shot reply). gh #187 swaps ``sys.stdout``
    during a turn, which catches Python-level prints, but a child process the agent
    starts (``os.system``, ``subprocess.run`` without ``capture_output``) inherits
    file descriptor 1, and native code writes to it directly. Either put bytes on the
    wire that could glue onto the next frame. So, once at startup: duplicate fd 1 for
    the wire, then make fd 1 a copy of stderr. Anything the agent's process tree
    writes to fd 1 lands on stderr; the sidecar's own writes go through the returned
    stream, which writes exactly as ``stream`` did (same encoding, error handler and
    newline translation).

    Returns ``(wire, restore)``. ``restore`` flushes and closes the wire and puts the
    original fd 1 back, so an in-process caller (a test) is left as it was.
    ``restore(reattach=False)`` closes the wire but leaves fd 1 on stderr, for a
    process that is about to exit: what agent code prints after the last frame (an
    ``atexit`` hook, a daemon thread) still goes to stderr (gh #195). When ``stream`` isn't
    the process's real fd 1 (a test double, captured output), nothing moves and
    ``(stream, no-op)`` comes back.
    """
    try:
        if stream.fileno() != 1:
            return stream, _no_restore
        stream.flush()
        wire_fd = os.dup(1)
    except (AttributeError, OSError, ValueError):
        return stream, _no_restore
    try:
        os.dup2(2, 1)
    except OSError:
        os.close(wire_fd)
        return stream, _no_restore
    # newline=None writes os.linesep, as the interpreter's own stdout does, so the
    # frames on the wire are byte-for-byte what they were.
    wire = open(  # noqa: SIM115 - closed by restore()
        wire_fd, "w", encoding=getattr(stream, "encoding", None) or "utf-8",
        errors=getattr(stream, "errors", None) or "strict", newline=None,
        buffering=1 if getattr(stream, "line_buffering", False) else -1,
    )

    def restore(reattach: bool = True) -> None:
        try:
            wire.flush()
        except (OSError, ValueError):
            pass
        if reattach:
            try:
                os.dup2(wire_fd, 1)
            except OSError:
                pass
        try:
            wire.close()
        except (OSError, ValueError):
            pass

    return wire, restore


def _move_commands_off_fd0(stdin: Any) -> tuple[Any, Callable[[], None]]:
    """Give the command reader its own fd and point fd 0 at devnull (gh #191).

    The input-side twin of ``_move_wire_off_fd1``. In the stdio loop, stdin is the
    panel's command pipe. The agent's process tree shared it: a child process inherits
    file descriptor 0 (a CLI that prompts with no TTY, ``read``, ``head``), and agent
    code can call ``input()`` or ``sys.stdin.readline()``. Either consumed a command
    meant for the sidecar, which then never answered it, so that conversation's turn
    queue stalled. So, once at startup: duplicate fd 0 for the command reader, make
    fd 0 a copy of devnull and point ``sys.stdin`` at devnull. The agent reading stdin
    gets EOF, as under any non-interactive host, and only the sidecar reads commands.

    Returns ``(commands, restore)``: ``commands`` is the line source for ``run()``
    (undecoded bytes, read unbuffered, as ``_stdin_lines`` gives). ``restore`` puts
    ``sys.stdin`` back for an in-process caller. fd 0 stays devnull and the private
    fd stays open, since the daemon reader thread may still be blocked reading it. When
    ``stdin`` isn't the process's real fd 0 (a test double), or is a Windows console
    (whose reader decodes keyboard input itself), nothing moves and
    ``(_stdin_lines(stdin), no-op)`` comes back.
    """
    import io
    import sys

    try:
        if stdin.fileno() != 0:
            return _stdin_lines(stdin), lambda: None
        if os.name == "nt" and stdin.isatty():
            return _stdin_lines(stdin), lambda: None
        cmd_fd = os.dup(0)
    except (AttributeError, OSError, ValueError):
        return _stdin_lines(stdin), lambda: None
    try:
        null_fd = os.open(os.devnull, os.O_RDONLY)
        try:
            os.dup2(null_fd, 0)
        finally:
            os.close(null_fd)
    except OSError:
        os.close(cmd_fd)
        return _stdin_lines(stdin), lambda: None
    # The reader reads the private fd unbuffered, as it read sys.stdin.buffer.raw
    # (gh #151: a daemon thread blocked in a buffered read aborts finalization).
    commands = io.FileIO(cmd_fd, "rb", closefd=False)
    original = sys.stdin
    sys.stdin = open(os.devnull, encoding="utf-8")  # noqa: SIM115 - closed by restore()
    null_stdin = sys.stdin

    def restore() -> None:
        # fd 0 stays devnull. Putting the pipe back (dup2) while the daemon reader is
        # still blocked reading it hangs on Windows, which serializes I/O on a
        # synchronous pipe, so `shutdown` never exited. Nothing reads fd 0 after the
        # loop: only sys.stdin, the Python-level object, is put back.
        if sys.stdin is null_stdin:
            sys.stdin = original
        try:
            null_stdin.close()
        except (OSError, ValueError):
            pass

    return _raw_lines(commands.read), restore


def main(argv: list[str] | None = None) -> int:
    """Entry point for ``langstage-vscode-sidecar`` and ``python -m langstage_vscode``."""
    import sys

    original = sys.stdout
    wire, restore = _move_wire_off_fd1(original)
    sys.stdout = wire if isinstance(wire, _GuardedStdout) else _GuardedStdout(wire)
    try:
        return _main(argv)
    except BrokenPipeError:
        # A reader that stops early (`--message --json | head`) or a client that goes
        # away closes stdout mid-turn. That's normal use, not a crash: exit quietly,
        # as langstage-cli does (langstage-cli#74). Point stdout at devnull so the
        # interpreter's shutdown flush doesn't raise a second BrokenPipeError. (gh #163)
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, wire.fileno())
        except (OSError, ValueError):  # no real fd (e.g. under test capture)
            pass
        return 0
    finally:
        # gh #195: the process is about to exit, but agent code can still print: an
        # atexit hook, a daemon thread. Close the wire and leave fd 1 on stderr, so that
        # output lands on stderr instead of after the last frame on stdout.
        sys.stdout = original
        restore(reattach=False)


def _main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    from langstage_core.host import HostConfig

    parser = _ArgumentParser(
        prog="langstage-vscode-sidecar",
        epilog="Exit codes: 0 ok, 1 failed (no/bad agent, turn error, selfcheck failed), "
        "2 paused on a human-in-the-loop interrupt, 64 usage error.",
    )
    parser.add_argument(
        "-a",
        "--agent",
        default=None,
        help="Agent spec 'path.py:var' or 'module:var' "
        "(overrides LANGSTAGE_AGENT_SPEC / langstage.toml [agent].spec).",
    )
    parser.add_argument(
        "--workspace",
        default=None,
        help="Workspace root (overrides LANGSTAGE_WORKSPACE_ROOT / langstage.toml).",
    )
    parser.add_argument(
        "--demo",
        nargs="?",
        const="echo",
        choices=["echo", "tools"],
        default=None,
        help="Run a built-in keyless demo agent (no API key needed). Bare --demo "
        "serves the echo stub; --demo=tools serves the rich-frame demo that exercises "
        "tool_start/tool_end/extraction/reasoning/interrupt. Those frames appear only when "
        "the message contains a trigger phrase: 'use a tool' (tool_start/tool_end/"
        "extraction), 'think' (reasoning) or 'ask me' (interrupt); any other message is "
        "echoed.",
    )
    parser.add_argument(
        "--show-config",
        action="store_true",
        help="Print the resolved configuration (defaults < langstage.toml < env < CLI) and exit.",
    )
    parser.add_argument(
        "--selfcheck",
        "--smoke",
        action="store_true",
        dest="selfcheck",
        help="Preflight: load the configured agent (or the demo stub), assert it is a runnable "
        "graph, drive one turn, and exit 0 (healthy), 2 (the turn paused on a human-in-the-loop "
        "interrupt) or 1 (failed). Does not enter the command loop.",
    )
    parser.add_argument(
        "--message",
        "--prompt",
        default=None,
        dest="message",
        metavar="TEXT",
        help="One-shot: drive a single turn with TEXT, print the agent's reply, and exit "
        "(0 on a reply, 2 if the agent pauses on a HITL interrupt, 1 on an error frame) "
        "with no stdio protocol handshake. Pair with --json to emit the raw event frames "
        "instead of the assembled text.",
    )
    parser.add_argument(
        "--repl",
        action="store_true",
        help="Interactive multi-turn REPL: read one prompt per line, drive a turn, print the "
        "reply, and loop over ONE long-lived session (same session_id) so a checkpointer-backed "
        "agent remembers prior turns. The multi-turn companion to --message; verifies "
        "conversational memory from the CLI. If a turn pauses on a HITL interrupt, answer it "
        "inline with ':decision <verb>' (or a bare verb) to resume the same session. "
        "Exit with EOF (Ctrl-D) or a ':quit' line (0 clean, 2 if an interrupt was left "
        "unanswered). Pair with --json for raw event frames.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="With --show-config, emit the resolved config + provenance as one JSON object; "
        "with --selfcheck, emit a machine-readable JSON verdict; with --message or --repl, "
        "emit the raw event_to_dict frames (one per line) instead of the assembled reply text.",
    )
    parser.add_argument(
        "--traceback",
        "--debug",
        action="store_true",
        dest="traceback",
        help="On an agent error, also show the full Python traceback so you can see WHERE your "
        "agent crashed (not just the exception type + message). Printed to stderr in text mode "
        "(stdout stays the clean reply channel) and carried in the error frame in --json mode. "
        "Also enabled via LANGSTAGE_DEBUG=1 (the env path for the extension / CI, where you "
        "can't add argv). Off by default - today's terse behavior is 100%% unchanged.",
    )
    parser.add_argument(
        "--version",
        action=_VersionAction,
        help="Print the version, and the langstage-core / ag-ui-langgraph runtime it "
        "runs on, and exit.",
    )
    # Removed in 0.5.0 (AG-UI is the only streaming path now, ADR 0003), but the
    # 0.5.0 CHANGELOG promised --agui would be *accepted-and-ignored* so existing
    # launch configs carrying the old opt-in flag don't crash on upgrade. That shim
    # was never actually implemented, so passing --agui hard-crashed argparse with
    # exit 2 — the exact breakage the promise meant to prevent (gh #38). Accept and
    # ignore it (hidden from --help; the env-var half was already tolerated).
    parser.add_argument("--agui", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    # Same resolution chain as every other deep-agent surface:
    # defaults < langstage.toml < LANGSTAGE_* env < CLI flags.
    cfg = HostConfig.resolve(
        overrides={"agent_spec": args.agent, "workspace_root": args.workspace}
    )

    # gh #83 / #90: the crash-location traceback (gh #83) has THREE interchangeable opt-ins
    # that are meant to be layers of ONE setting on the family config chain (defaults <
    # langstage.toml < LANGSTAGE_* env < CLI flags): the --traceback/--debug flag,
    # LANGSTAGE_DEBUG=1 in the env, and debug = true in langstage.toml. langstage-core
    # (>=1.0.32) includes the failing turn's Python traceback in the terminal `error` frame
    # ONLY when LANGSTAGE_DEBUG is set, so fold ALL the sources into that single gate: the
    # flag (args.traceback) OR the resolved cfg.debug — which HostConfig already layered
    # from the toml `debug` key + LANGSTAGE_DEBUG env (so the env sibling is covered here
    # too, and core reads it directly regardless). Set AFTER resolve() so cfg.debug is
    # available. gh #90: the toml layer used to be dropped — only the flag/env turned the
    # traceback on — so `debug = true` silently did nothing; now it's honored like its
    # siblings. Default off -> the error frame is byte-identical to today's.
    if args.traceback or cfg.debug:
        os.environ["LANGSTAGE_DEBUG"] = "1"

    # gh #127: the langstage.toml [configurable] table, forwarded to the graph's
    # config["configurable"] on every turn and rendered by --show-config.
    configurable = cfg.configurable()
    # The directory the user launched from, captured BEFORE the workspace chdir below;
    # core resolves a relative --agent / env spec against it (see _spec_base_dir).
    launch_cwd = os.getcwd()

    if args.show_config:
        # This is a pure stdio sidecar — it never opens a socket or renders a
        # UI, so the inherited host/port/title keys do nothing here.
        # Hide them so --show-config only advertises what the sidecar honors
        # (agent_spec, workspace_root, debug) — in BOTH the text and --json forms,
        # from the SAME omit list, so the two agree on which keys show. (gh #14)
        # `debug` IS honored (the error-frame traceback, gh #83/#90), so it shows
        # (gh #95).
        omit_keys = ["host", "port", "title"]
        # gh #127: the [configurable] table is forwarded to the graph (below), so the
        # diagnostic shows it too, through core's own renderer (describe/config_dict take
        # it as `configurable=`), so every surface prints it the same way.
        # gh #107 / #110: core's config_dict also reports `toml.paths` (every file read,
        # the global ~/.langstage/config.toml included) and a present-but-malformed file
        # as `malformed`/`malformed_files` rather than absent; describe() names it
        # MALFORMED. The sidecar passes both through unchanged.
        if args.json:
            # gh #71: --show-config is the sidecar's "why isn't my agent loading?"
            # verb — it reports the resolved agent_spec/workspace_root, WHICH layer
            # each came from, and which langstage.toml was read. It was the ONLY
            # diagnostic verb with no machine-readable form: its siblings all honor
            # --json (--selfcheck -> {"type": "selfcheck", ...}; --message/--repl ->
            # raw event frames), but here --json was silently accepted and IGNORED —
            # it printed the aligned text with exit 0, so a caller expecting JSON got
            # text and no error. Emit one object that mirrors the human text: the
            # resolved values + provenance, straight from config_dict() (core's
            # machine-readable twin of describe(), 1.0.27+), with the SAME omit list
            # so the JSON and text agree on which keys show and the `source` labels
            # match. The "type" discriminator follows the sibling --selfcheck --json
            # envelope ({"type": "selfcheck", ...}) so a client can switch on it. A
            # WindowsPath (the resolved workspace value, the toml path) is stringified
            # via default=str; the write goes through the shared cp1252-safe writer
            # for consistency with every other stdout write (json.dumps is already
            # ASCII via ensure_ascii, so this can only pass it through).
            payload = {
                "type": "show_config",
                **cfg.config_dict(omit_keys=omit_keys, configurable=configurable),
            }
            safe_write(json.dumps(payload, default=str) + "\n", sys.stdout)
            return 0
        text = cfg.describe(omit_keys=omit_keys, configurable=configurable)
        # A resolved value with a non-Latin-1 char (a CJK/Cyrillic agent spec or
        # project path) made this raw-text print crash with UnicodeEncodeError on the
        # cp1252 (strict) stdout the extension spawns the sidecar on, emitting nothing.
        # Degrade unrepresentable chars to escapes via the shared cp1252-safe writer
        # instead of crashing (gh #42; shared with --message so they can't drift, #51).
        safe_write(text + "\n", sys.stdout)
        return 0

    def fail(msg: str, code: int = EXIT_FAIL, traceback: str | None = None) -> int:
        # gh #78 / #84: --message and --repl are the human/CLI front doors — in TEXT mode
        # they keep stdout the clean reply channel and route diagnostics to STDERR as
        # `error: <msg>`, and --json is the switch for raw frames. gh #78 gave the
        # load-failure path that treatment; folding it into fail() extends it to the sibling
        # `fail()` sites the same front doors reach FIRST — "no agent spec" and
        # mutually-exclusive-flag misuse — which used to leak `{"type":"error",...}` to
        # stdout, poisoning a captured `reply=$(... --message ...)` (gh #84). The raw stdio
        # protocol loop the extension drives (no --message/--repl) still gets the stdout
        # NDJSON `error` frame — exactly what that consumer wants — and so does --json.
        # gh #197: a load failure under debug carries its traceback, on stderr after the
        # error line and as a "traceback" field on the frame. None otherwise.
        tb_text = (traceback if traceback.endswith("\n") else traceback + "\n") if traceback else ""
        if (args.message is not None or args.repl) and not args.json:
            safe_write(f"error: {msg}\n", sys.stderr)
            if tb_text:
                safe_write(tb_text, sys.stderr)
            sys.stderr.flush()
            return code
        frame = {"type": "error", "error": msg}
        if tb_text:
            frame["traceback"] = traceback
            # The panel shows the message; the output channel (stderr) gets the location.
            safe_write(tb_text, sys.stderr)
            sys.stderr.flush()
        sys.stdout.write(json.dumps(frame) + "\n")
        sys.stdout.flush()
        return code

    spec = cfg.agent_spec
    spec_from_config = True
    if args.demo:
        if args.agent:
            # A usage error (ADR 0007): 64, not 1.
            return fail("--demo and --agent are mutually exclusive", EXIT_USAGE)
        # args.demo is "echo" (bare --demo, via const) or "tools" — never an
        # invalid value, which argparse rejects up front via choices=.
        spec = DEMO_SPECS[args.demo]
        spec_from_config = False

    # gh #77: the rich-frame demo advertises an `extraction` frame (README/--help/
    # CHANGELOG), which core emits ONLY when a `ToolExtractor` is wired into the turn.
    # Wire the demo's own paired extractors — the same `demo_extractors()` the demo
    # graph uses — on the `--demo=tools` path, so the documented frame is actually
    # produced instead of being unreachable through the sidecar.
    # gh #98: every other path wires core's `TodoExtractor`, so a real agent's
    # `write_todos` call (the deepagents planning tool) emits the `todos` extraction
    # frame the extension renders as its Tasks checklist, as the README advertises.
    # It only fires on a `write_todos` tool result; other turns are unchanged.
    extractors: Iterable[Any]
    if args.demo == "tools":
        from langstage_core.demo.tools import demo_extractors

        extractors = demo_extractors()
    else:
        from langstage_core import TodoExtractor

        extractors = (TodoExtractor(),)

    # --message is one-shot, --repl is multi-turn interactive; both drive turns but
    # over different input models, so asking for both is a contradiction.
    if args.repl and args.message is not None:
        return fail("--repl and --message are mutually exclusive", EXIT_USAGE)

    if args.selfcheck:
        # With no agent configured, validate the runtime itself via the demo stub.
        return _selfcheck(
            spec or DEMO_AGENT_SPEC,
            cfg,
            as_json=args.json,
            base_dir=_spec_base_dir(
                cfg, launch_cwd=launch_cwd, from_config=spec_from_config and bool(spec)
            ),
            configurable=configurable,
            demo_fallback=not spec,
        )

    if not spec:
        # gh #171: when the toml tried to name an agent (a typo'd key, a file that
        # doesn't parse), say so -- the same diagnosis --selfcheck gives. The text keeps
        # its "no agent spec" prefix, which the extension's panel matches.
        reason = _ignored_spec_reason(cfg)
        if reason:
            return fail(f"no agent spec: {reason}. Fix langstage.toml, or pass --agent or --demo.")
        return fail(
            "no agent spec (pass --agent or --demo, set LANGSTAGE_AGENT_SPEC, "
            "or set [agent].spec in langstage.toml)"
        )

    # Hand the RESOLVED workspace to the agent via the shared source of truth
    # (ADR 0005). cfg.workspace_root already applied precedence (CLI --workspace >
    # env > toml), so it is authoritative; apply_workspace publishes it to the env
    # the agent reads (canonical + legacy names) and records it as the active
    # workspace for workspace_root(). Replaces the manual env-assign (gh #19). A root
    # that can't be a directory is a clean config error through fail() (gh #121).
    ws_error = _apply_workspace_error(cfg.workspace_root)
    if ws_error is not None:
        return fail(ws_error)
    # Operate the agent from the workspace as cwd (ADR 0006). gh #88: enter the workspace
    # BEFORE importing the agent (was: AFTER load_agent_spec), so an agent that does
    # module-level (import-time) relative I/O is imported the same way the extension spawns
    # the sidecar — cwd == workspace — not from the launch cwd. A relative -a ./x.py:graph
    # still loads from where the user pointed (cf. cli gh #30): core resolves it against
    # base_dir (see _spec_base_dir); and a bring-your-own agent's raw relative file writes
    # at both import time and turn time land in the workspace. Single-process, single-agent.
    base_dir = _spec_base_dir(cfg, launch_cwd=launch_cwd, from_config=spec_from_config)
    os.chdir(workspace_root())
    try:
        # Import-time prints go to stderr: stdout is the NDJSON protocol / --json /
        # reply channel on every sidecar path, so a banner there would corrupt it.
        graph = _load_spec(spec, base_dir=base_dir)
    except Exception as exc:  # noqa: BLE001
        msg = f"failed to load agent {spec!r}: {type(exc).__name__}: {exc}"
        load_tb = _load_traceback()
        # gh #78: a load failure honors the same front-door contract as every other
        # `fail()` site — `error: <msg>` on STDERR in text mode (identical in shape to the
        # runtime-error path, `_OneShotSink`), the JSON frame under --json, and the stdout
        # NDJSON frame on the raw stdio loop. That routing now lives in fail() itself (gh
        # #84), so this path is just a fail() call like the others.
        return fail(msg, traceback=load_tb)

    # One-shot: drive a single turn and print the reply, then exit — no interactive
    # command loop, no caller-crafted NDJSON + shutdown line (gh #48).
    if args.message is not None:
        return _run_once(
            graph, args.message, spec=spec, as_json=args.json, extractors=extractors,
            configurable=configurable,
        )

    # Interactive multi-turn: read a prompt per line and drive turns over ONE
    # long-lived session so a checkpointer-backed agent remembers prior turns —
    # the conversational companion to --message (gh #56).
    if args.repl:
        return _run_repl(
            graph, spec=spec, as_json=args.json, extractors=extractors,
            configurable=configurable,
        )

    # The raw stdio command loop (what the VS Code extension drives). enable_cancel
    # spins up the background reader so a `cancel` command can stop an in-flight turn
    # cooperatively — keeping the long-lived session and its in-process checkpointer —
    # instead of the extension having to kill the whole sidecar (gh #67).
    #
    # gh #119/#136: read the BINARY stdin and decode each line as UTF-8 in the intake.
    # The text stdin decodes with the pipe's locale encoding (cp1252 on Western
    # Windows), which turned non-ASCII input into mojibake and crashed the reader on a
    # byte cp1252 leaves undefined.
    # gh #151: the bytes come from the unbuffered sys.stdin.buffer.raw, not through the
    # buffer, so the reader thread still blocked on the open pipe after a `shutdown`
    # holds no buffer lock when the interpreter finalizes (see _raw_lines): `shutdown`
    # exits 0 instead of aborting. A stream without a raw layer (a test double) is used
    # as-is.
    # gh #191: only the sidecar reads the command pipe. The reader gets its own fd and
    # fd 0 / sys.stdin become devnull, so an agent or child that reads stdin sees EOF
    # instead of swallowing the panel's next command.
    # gh #195: and only the sidecar writes the frame wire, whenever the agent's code
    # prints. #187 diverted Python-level prints during a turn only, so a background
    # thread, an asyncio task that outlived its turn or a flush thread printing between
    # turns glued onto the next frame. For the whole loop, sys.stdout is stderr; run()
    # writes frames to the wire captured here.
    commands, restore_stdin = _move_commands_off_fd0(sys.stdin)
    try:
        with agent_stdout_to_stderr() as wire:
            served = run(
                graph, commands, wire, spec=spec,
                enable_cancel=True, extractors=extractors, configurable=configurable,
            )
    finally:
        restore_stdin()
    # gh #158: a spec that loads but can't be served (an uncompiled StateGraph, a factory
    # function, a bare int, or an agent build that fails) is a startup failure, so exit 1,
    # like a spec that fails to load. run() has written `ready` and the `error` frame
    # by then. It used to return 0 here, so a supervisor keying on the exit code read
    # the common forgot-`.compile()` mistake as success. A turn error inside a served
    # loop doesn't count: the loop keeps serving, and ends with 0.
    return EXIT_OK if served else EXIT_FAIL


if __name__ == "__main__":
    raise SystemExit(main())
