# Changelog

All notable changes to this project will be documented in this file.

## [Extension] - Unreleased

### Fixed
- **The panel keeps following the conversation** (gh #219). It could still stop on its own
  when a line at the end went away, and the approval card then landed below the view.
  Answering an approval now also brings you to what comes next, when you gave the last
  answer from higher up in a tall card.
- **An approval card shows what it asks** (gh #221). A graph's own `interrupt("Send it?")` or
  `interrupt({"question": ..., "amount": ...})` showed only "an action" next to Approve. The
  card and `@langstage` now show the question and every other value in the request, such as the
  name in `{"action": "delete_customer", "name": "Acme Corp"}`.
- **Edit…** opens with the values in the request instead of `{}`, and isn't offered for a question
  with nothing to edit (gh #204).
- Answers already given on a card with several actions are kept when you look at another
  conversation and come back.
- **Reject…** and **Respond…** scroll their buttons into view.
- Cards for `HumanInTheLoopMiddleware` no longer show the arguments twice.
- Hebrew and Arabic text reads in the right order.

## Unreleased (sidecar)

### Fixed
- In a terminal, `--message` and `--repl` start the approval notice on its own line instead of
  at the end of the reply.

## [0.5.56] - 2026-12-29

### Changed
- **Rejecting a plain `interrupt("Send it?")` no longer runs the action** (gh langstage
  #276), in the panel, `@langstage` and `--repl`. The answer was a dict, which is true in
  LangGraph's documented `if interrupt(...):`. Your graph now gets `True`, `False` or the
  typed text. If it reads `interrupt(...)["decisions"]`, add
  `"allowed_decisions": ["approve", "reject"]` to the payload to keep the list.
  `HumanInTheLoopMiddleware` approvals are unchanged. Needs langstage-core 1.1.0.

## [Extension 0.6.14] - 2026-12-28

### Added
- **Answer each action on its own** (gh #186). When one approval asks about several actions
  (parallel tool calls), the panel gives each its own buttons, so you can approve one and
  reject another. Each action offers only what it allows; before, the card showed the verbs
  of all of them together, and some were refused. The answers go together after the last one
  and can be changed until then. **Approve all** and **Reject all** still answer in one click.
  `@langstage` gives every action the same answer.

## [0.5.55] / [Extension 0.6.13] - 2026-12-28

### Fixed
- **Two approvals pending at once can be answered.** When parallel branches each paused for
  an approval, only the last was tracked, and every answer was refused because it didn't say
  which approval it was for. The panel now takes an answer on each card and sends them
  together after the last one; you can change an answer until then. `--repl` asks for each
  in turn. `@langstage` gives them all the same answer, with the verbs they all allow.
  On the wire, `decision` takes `{interrupt_id: [decisions]}` (new capability
  `decision_map`). After a restart with a durable checkpointer, all of them are still
  answerable.

### Added
- **Progress updates.** What a tool or node reports with LangGraph's `get_stream_writer()`
  or `dispatch_custom_event` ("checked 12/30 packages") shows in the panel and in
  `@langstage` while it works, in place of "Working…". It is a new `progress` frame, and
  isn't saved in the transcript.

### Changed
- Needs langstage-core 1.0.82 or newer.

## [Extension 0.6.12] - 2026-12-27

### Fixed
- **A call approved with edits shows the arguments that ran** (gh #213). The tool card kept
  the original arguments, in its header and under ARGUMENTS, next to the edited call's
  result and a green check, also after a reload. It now takes the call as the resumed
  turn announces it: the edited arguments, and the tool's name if that was edited too.

## [0.5.54] / [Extension 0.6.11] - 2026-12-26

### Fixed
- **A thread paused before a restart is still paused** (gh #211). The sidecar knew only
  the interrupts it had emitted, so after a restart with a durable checkpointer a
  `decision` was refused as "no interrupt pending" and a `message` was acked and not
  delivered. The first command for a session now reads its saved thread: a `decision`
  answers the saved interrupt, and a `message` is refused (`error → turn_end`) like any
  message to a paused session.

Extension 0.6.11:

### Fixed
- **The panel keeps following the conversation** (gh #210). It stopped following on its
  own when more content rendered before its own scroll event arrived, so the approval
  card could land below the view while the box said "Answer the request above". Only a
  scroll that moves up stops following now, reaching the end starts it again, and
  sending a message follows again.
- **A pending request survives a reload with a durable checkpointer** (gh #211). The card
  said "No longer pending: the agent restarted" although the saved thread was still
  paused, and a message sent then was not delivered. With a durable checkpointer the card
  stays live and Approve/Reject work (needs sidecar 0.5.54); with an in-memory one it
  expires as before. A message core reports as not delivered (`message_dropped`) now
  says so in the transcript.

## [0.5.53] / [Extension 0.6.10] - 2026-12-25

READMEs only; no code changes.

### Docs
- **The README's agent example runs as written, and says where the API key comes from**
  (gh #208). The only example was `create_deep_agent(...)`, which needs a package the
  install doesn't include and fails on the literal `...`. Both READMEs now show a keyless
  graph that runs on the base install, a real-model one with its `pip install` line, and
  that the editor's environment (not your terminal's) reaches the agent: call
  `load_dotenv()` in the agent file or start the editor from a shell that has the key.

## [Extension 0.6.9] - 2026-12-24

Extension only; the sidecar is unchanged.

### Fixed
- **Tool cards keep their height once the conversation scrolls** (gh #201). When the
  transcript grew taller than the panel, every tool card collapsed to a 2px line (only its
  borders), and an opened card stayed that way.
- **A later turn that reuses a tool call id gets its own card** (gh #202). The keyless demo
  names every call `demo_lookup_1`, so the second "use a tool" showed no card and wrote its
  result into the first turn's card, beside the first turn's arguments. Tool cards are now
  matched within the current turn only (as the web UI does since langstage 0.13.69); a call
  resumed after an approval still completes its own card.
## [0.5.52] - 2026-12-24

Sidecar only; the extension is unchanged.

### Fixed
- **`SqliteSaver` and `PostgresSaver` work** (gh #205). The README names them for memory
  that survives a reload, but the sidecar drives the graph through LangGraph's async API
  and those savers have only sync methods: every turn failed with `NotImplementedError:
  The SqliteSaver does not support async methods`, while `ready` reported
  `"durable": true`. When a saver's async method isn't implemented, the sidecar now
  answers the call with the sync one. The README has a copy-paste SQLite recipe and says
  why `AsyncSqliteSaver` built at import doesn't work.

## [Extension 0.6.8] - 2026-12-16

Extension only; the sidecar is unchanged.

### Fixed
- **`langstage.agentSpec` takes the same variables as `langstage.pythonPath`** (gh #199).
  `"${workspaceFolder}/backend/agent.py:graph"` was passed to the sidecar literally and
  failed as `Agent file not found: <ws>/${workspaceFolder}/...`, so a team couldn't commit
  both settings the same way. `${workspaceFolder}`, `${workspaceFolder:<name>}` (an agent
  in another folder of a multi-root workspace), `${userHome}`, `${env:<NAME>}` and a
  leading `~` now expand; the `:attr` part is kept. An unknown variable or folder name is
  refused by name before anything starts.

## [0.5.51] - 2026-12-10

Sidecar only; the extension is unchanged.

### Fixed
- **Debug mode shows where an agent crashed while loading** (gh #197). `--traceback`,
  `LANGSTAGE_DEBUG=1` and `debug = true` showed the crash location only for an error
  during a turn (gh #83). An error raised while importing the agent, or anything it
  imports, printed just `KeyError: 'api_base'`. With debug on, `--message`, `--repl` and
  `--selfcheck` now print the traceback on stderr after the error line;
  `--selfcheck --json` and the stdio loop's startup `error` frame carry a `traceback`
  field, and the stdio loop also writes it to stderr for the output channel. With
  debug off, the output is unchanged.

## [0.5.50] - 2026-12-08

Sidecar only; the extension is unchanged.

### Fixed
- **What agent code prints between turns goes to stderr too** (gh #195). Since 0.5.46
  (gh #187), prints during a turn went to stderr, but between turns `sys.stdout` was the
  frame wire again. A background thread a tool started, an asyncio task that outlived
  its turn, a tracer's flush thread or an `atexit` hook printed onto the NDJSON stdout,
  and a partial line (a progress bar) glued onto the next frame, which the panel then
  dropped. Now only the sidecar writes the wire for the whole session, and at exit
  stdout stays on stderr, so the agent's output lands on stderr whenever it's printed.

## [0.5.49] - 2026-11-30

Sidecar only; the extension is unchanged.

### Fixed
- **Every panel turn works with OpenAI-compatible models** (gh #193). With an agent on
  `ChatOpenAI` (OpenAI, OpenRouter, vLLM, Ollama), every other turn failed with
  `RuntimeError: Event loop is closed`: each turn ran on a new event loop that was
  closed afterwards, and the OpenAI SDK's cached client keeps its connections bound to
  the loop that opened them. The sidecar now runs every turn of a session on one loop.
  Cancel and the quiet teardown are unchanged.

## [0.5.48] - 2026-11-24

Sidecar only; the extension is unchanged.

### Fixed
- **Only the sidecar reads the panel's commands; the agent's stdin is empty** (gh #191).
  In the stdio loop, stdin is the pipe the panel sends commands on, and the agent's
  process tree shared it. A tool that shelled out to a CLI that reads stdin (a prompt
  such as `Proceed (y/n)?` or a git credential prompt, `read`, `head`), or agent code
  calling `input()` or `sys.stdin.readline()`, could take the panel's next command.
  That command got no reply, so the conversation waited forever, and the agent was
  fed a line of protocol JSON. The sidecar now reads commands on its own descriptor
  and gives the agent an empty stdin, as a non-interactive host does: reading it
  returns end-of-file at once, so a prompting CLI fails fast instead of hanging, and
  `input()` raises `EOFError`. `--message` and `--repl` are unchanged.

## [0.5.47] - 2026-11-23

Sidecar only; the extension is unchanged.

### Fixed
- **Output from a process the agent starts goes to stderr too** (gh #189). 0.5.46 sent
  Python-level prints to stderr by swapping `sys.stdout`, but a child process (a tool
  calling `os.system(...)` or `subprocess.run(...)` without capturing, such as `pip`,
  `git` or a build script) inherits file descriptor 1, and native code writes to it
  directly. That output still landed on the frame wire, and without a trailing newline
  it was glued onto the next frame, which the panel dropped. The sidecar now gives its
  own output a separate descriptor at startup and points fd 1 at stderr, so whatever
  the agent's process tree writes there shows in the sidecar's stderr. Frames are
  written exactly as before. This covers the stdio loop, `--message` (plain and
  `--json`), `--repl` and `--selfcheck`.

## [0.5.46] - 2026-11-22

Sidecar only; the extension is unchanged.

### Fixed
- **What an agent prints during a turn goes to stderr, so it can't corrupt a frame**
  (gh #187). stdout is the NDJSON wire the panel reads. Prints at import time already
  went to stderr, but a node, a tool or a chatty SDK printing during the turn wrote onto
  stdout. A print without a newline (`print("working...", end="")`) was glued onto the
  front of the next frame, and the panel dropped that line as non-JSON, so the reply
  (or a `tool_end`, or the `interrupt`) never arrived. A print with a newline was
  dropped too, and on `--message` it ended up in the reply. Now every turn runs with
  `sys.stdout` pointed at stderr, using langstage-core's `agent_stdout_to_stderr()`:
  the stdio loop, `--message` (plain and `--json`), `--repl` and `--selfcheck` keep
  stdout for frames or the reply, and the agent's own output goes to the sidecar's
  stderr (on the command line, it shows in the terminal).

## [0.5.45] - 2026-11-19

Sidecar only; the extension is unchanged.

### Fixed
- **`--repl` can answer an interrupt with several tools waiting** (gh #184). When the
  model makes parallel tool calls, `HumanInTheLoopMiddleware` asks about all of them in
  one interrupt, and langstage-core wants one decision per tool. `--repl` sent exactly
  one, so every answer was refused ("2 action(s) are waiting for a decision but 1 were
  sent"), and the session could only end with `:quit` (exit `2`). Now:
  - a verb (`approve`, `:decision reject not now`, ...) answers every waiting tool the
    same way, as the panel and `@langstage` already do;
  - a JSON list answers each tool in the order the notice names them:
    `:decision [{"type": "approve"}, {"type": "reject"}]`;
  - the answer is checked with core's own resume rules before it is sent. A verb that
    one of the tools doesn't allow, or a list of the wrong length, is refused inline,
    with the interrupt still pending. The refusal says which tool and what to type.

  The `--repl` notice says this when more than one tool is waiting:

  ```
    one verb answers all 2 actions; to answer each one, give a JSON list in order: `:decision [{"type": "approve"}, {"type": "reject"}]`
  ```
- **Refusal messages keep the agent's text to one safe line.** When `--repl` refuses an
  answer, it no longer echoes raw control characters from the interrupt. This covers
  the verbs the interrupt allows and the tool names core's check quotes back. They get
  the same treatment as the 0.5.44 notice.

## [0.5.44] - 2026-11-18

Sidecar only; the extension is unchanged.

### Fixed
- **The interrupt notice names the tool for a `HumanInTheLoopMiddleware` approval**
  (gh #182). `--message` and `--repl` print a notice on stderr when a turn pauses, and in
  `--repl` you answer from it. For LangChain's `HumanInTheLoopMiddleware` (the usual
  `create_agent` / `deepagents` approval) the `action:` part was missing, so you were
  asked to `approve` without being told which tool was waiting. The middleware names the
  tool under `name` and the notice read only `action`. It now reads `name`, `action` and
  `tool`, nested or not, the same shapes the panel reads:

  ```
  interrupt: agent paused awaiting a decision
    action: delete_file   allowed: reject | edit | respond | approve
  ```

- **Several tools waiting with different rules each show their own verbs.** The
  `allowed:` list is the union across the waiting tools, so on its own it could offer
  `edit` for a tool that only allows approve or reject. When the tools differ, each is
  listed with its own: `action: delete_file (approve | reject), send_note (approve | edit | reject)`.
- **An action name is kept to one safe line.** The name is the agent's own text. Control
  and format characters (newlines, terminal escapes, bidi overrides) become spaces, a
  name longer than 80 characters is cut off, and a name that isn't a plain token is put
  in double quotes, so a tool name can't add notice lines or pass itself off as the
  `allowed:` list. The verbs in the notice get the same treatment.

`--json` output is unchanged: the frame goes out exactly as before.

## [Extension 0.6.7] - 2026-11-15

Works with any sidecar; needs no new one.

### Added
- **`langstage.pythonPath` takes variables, and an unset one finds the workspace venv**
  (gh #178). The setting was passed to `spawn` verbatim, so the only value that worked
  everywhere was a per-machine absolute path, and a team could not commit it. Now:
  - `${workspaceFolder}`, `${workspaceFolder:<name>}`, `${userHome}`, `${env:<NAME>}` and
    a leading `~` are expanded; a relative path is resolved against the first workspace
    folder on every OS (POSIX did that by accident, through `cwd`).
  - A venv's folder stands for its interpreter (`bin/python`, or `Scripts\python.exe` on
    Windows), so `"langstage.pythonPath": "${workspaceFolder}/.venv"` is one value for
    every OS.
  - With nothing set, the order is `deepagent.pythonPath` (legacy), `LANGSTAGE_PYTHON` in
    the editor's environment, the first workspace folder's `.venv` then `venv` if it has
    an interpreter for this OS, and last `python` on `PATH`.
  - The panel's status line names the interpreter and how it was chosen
    (`Ready · my_agent.py:graph · Python: .venv (auto-detected)`), with the full path in
    the tooltip and on a failed start, so the choice is never silent. The install and
    upgrade commands the panel offers are for that interpreter.
  - An absolute path with no variable, and a bare command, are passed through unchanged.
  - No dependency on the Python extension, so it works the same in Cursor, VSCodium,
    Windsurf and code-server. The extension stays disabled in Restricted Mode, so a venv
    is only ever picked from a workspace you trust.

### Changed
- An unknown `${...}` (for example `${workspaceRoot}` or `${command:...}`) fails the start
  with the variable's name and the supported list, and spawns nothing. An interpreter that
  doesn't exist is reported as `Python interpreter not found: <path> (from <where>)`. Both
  used to surface as `spawn ... ENOENT`.
- `langstage.pythonPath`'s contributed default is now empty (it was `python`). Behaviour
  is the same when there is no workspace venv: `python` on `PATH`.

## [0.5.43] - 2026-11-12

### Changed
- **Requires langstage-core >= 1.0.62**, so a turn stopped mid-tool no longer leaves an
  unanswered tool call in the thread (langstage-core #237). Before, pressing Stop while a
  tool ran could leave the model's tool call with no result, and the next message on that
  session could be refused by the model provider. Core now answers each such call with a
  "Cancelled by user" result before the next turn starts. No sidecar code changed.

## [0.5.42] - 2026-11-06

### Fixed
- **A decision with the wrong shape no longer loses the pending approval** (langstage-core
  #227). The sidecar already refused a verb the interrupt doesn't allow (gh #117). An
  allowed verb with the wrong shape, such as an `edit` without `edited_action` or a
  `respond` without a `message`, was ACKed and sent. The approval middleware refused it,
  the turn errored, and the session forgot its interrupt, so a correct answer was then
  refused with "no interrupt pending". The decision is now checked with
  `langstage_core.decision_problems` before the ACK and refused like a bad verb (`error`,
  then `turn_end`, nothing sent), and the approval stays answerable. `--repl` gets the same
  check. Requires langstage-core >= 1.0.58, which also recovers a thread an older version
  left stuck on a refused answer.

## [0.5.41] - 2026-10-31

### Fixed
- **`--message` and `--repl` start a fresh thread on every run** (gh #174). They used the
  constant session ids `"once"` and `"repl"`, which become the graph's `thread_id`, so an
  agent with a durable checkpointer replayed every earlier run's messages into the next one,
  and one run left paused on an interrupt made every later `--message` re-raise it and exit
  2. Each `--message` run now uses `once-<uuid>` and each `--repl` process `repl-<uuid>`; a
  REPL still remembers its own turns. The VS Code panel's sessions are unchanged. Same bug
  as langstage-core #221.

## [0.5.40] - 2026-10-26

### Fixed
- **A typo'd agent key in `langstage.toml` is named when the agent starts** (gh #171).
  `[agent] specc = ...`, a top-level `spec` or an `[agents]` table used to give the stdio
  loop the extension starts, `--message` and `--repl` only the generic "no agent spec",
  so the panel suggested the demo with no hint that a key was ignored. The error now
  names the key, or the `langstage.toml` that doesn't parse and its parse error, the way
  `--selfcheck` already did. The text still starts with "no agent spec", so any
  extension version shows it under "No agent configured".

## [Extension 0.6.6] - 2026-10-19

Works with any sidecar; needs no new one.

### Fixed
- **The legacy `deepagent.pythonPath` setting is read again** (gh #168). The README
  promises the old `deepagent.*` names still work, but `langstage.pythonPath`'s
  contributed default (`python`) always won, so a project that kept the old setting ran
  the sidecar under whatever `python` was on PATH. Now only a `langstage.*` value someone
  set (user, workspace or folder) beats the legacy one.

## [0.5.39] - 2026-10-19

### Fixed
- **`--selfcheck` fails when `langstage.toml` doesn't parse** (gh #169). A malformed
  file is dropped whole, so no agent resolved and `--selfcheck` validated the demo stub
  and reported `OK` / `"ok": true`, exit 0. Like an ignored typo'd agent key (gh #124),
  it is now a FAIL (exit 1) that names the file and the parse error. `--selfcheck --demo`
  still checks the runtime alone.

## [Extension 0.6.5] - 2026-10-14

Works with any sidecar; needs no new one.

### Fixed
- **A tool card stops spinning when its turn ends** (gh #166). A turn that ended without
  the call's `tool_end` (Stop during a slow tool: `tool_start → cancelled → turn_end`; a
  tool that raised: `tool_start → error → turn_end`) left the card on "Running…" for
  good, and a reload replayed it. When the turn ends, a call still open is now closed:
  after a failed turn it fails with the turn's error, otherwise it shows a new
  "did not finish" mark and "Stopped before it finished.". A restored transcript settles
  the same way. The call a turn paused in for an approval stays open, since the resumed
  turn completes it, unless the agent restarts before it's answered.
- **The editor honors `[workspace] root` and `LANGSTAGE_WORKSPACE_ROOT`** (gh #165). The
  extension launched the sidecar with `--workspace <folder>` and overwrote
  `LANGSTAGE_WORKSPACE_ROOT`, so a root set in `langstage.toml` or the environment was
  dropped without notice, and the editor ran the agent somewhere other than the
  `--selfcheck` / `--message` preflight did. The sidecar now starts in the workspace
  folder with no flag and the environment as it is: the folder is the default root, and
  `langstage.toml` (found from the folder up) and `LANGSTAGE_WORKSPACE_ROOT` win over it,
  as documented. With neither set, nothing changes.

## [0.5.38] - 2026-10-12

### Fixed
- **A closed stdout ends the sidecar quietly** (gh #163). Piping the `--json` frame
  stream into a reader that stops early (`--message --json | head -4`), or a client
  that goes away, closed stdout mid-turn. The turn's error handler took the failed
  write for an agent error and wrote an `error` frame to the same dead pipe, so the
  sidecar died with a double `BrokenPipeError` traceback and exit 1. It now exits 0
  with nothing on stderr, as langstage-cli does. On Windows a closed pipe shows up as
  `OSError: [Errno 22]` rather than `BrokenPipeError`; that's handled too, without
  hiding an agent's own `OSError`.

## [Extension 0.6.4] - 2026-10-11

Works with any sidecar; 0.5.37 is recommended (see below).

### Fixed
- **An approved tool call doesn't spin forever.** After you approve a paused tool call,
  the resumed turn announces that call again, with the same id, before its result.
  The panel added a second card for it, the result completed only that one, and the
  first card kept spinning. The panel now keeps the one card and completes it.

## [0.5.37] - 2026-10-11

### Changed
- **Requires langstage-core 1.0.47.** 1.0.46: a turn resumed after an approval no
  longer re-sends what it said before it paused, so the panel and `@langstage` don't
  show that part twice. 1.0.47: the agent's own recursion limit is honored; every
  agent, including deepagents ones, used to stop with `GraphRecursionError` after 25
  steps.

## [Extension 0.6.3] - 2026-10-11

Needs no new sidecar. The Python package is unchanged at 0.5.36.

### Fixed
- **The store page has a README (gh #160).** The VSIX shipped no `README.md` or
  `CHANGELOG.md` (`extension/` had neither, and `vsce` doesn't pick up the repo-root
  README), so the Details page on the VS Code Marketplace, Open VSX and the editor's
  Extensions view was blank, and a store-only user never learned the extension needs
  `pip install langstage-vscode`. There is now an `extension/README.md` written for
  extension users: the two-part install with `langstage.pythonPath`, **Try the demo**,
  `langstage.agentSpec`, the settings and commands, what the panel does, and links to the
  repo and the docs, all with absolute URLs. The VSIX now carries the
  `Microsoft.VisualStudio.Services.Content.Details` asset. `extension/CHANGELOG.md` holds
  the extension-only history (0.3.1 to 0.6.3) for the store's Changelog tab; each
  extension release now adds its entry there as well as here.
- **A missing sidecar names the fix (gh #160).** When `langstage.pythonPath`'s interpreter
  has no langstage-vscode, startup failed with
  `sidecar exited before it was ready: ModuleNotFoundError: No module named langstage_vscode`.
  `SidecarClient` now recognizes `No module named langstage_vscode` and fails with a
  `SidecarNotInstalledError`. Its message says the package isn't installed in that
  interpreter and ends with `<python> -m pip install langstage-vscode` (quoted, with
  PowerShell's `& ` on Windows, like the outdated-sidecar warning's command). The status
  carries the command as `installCommand`, and the panel shows a **Copy install command**
  button next to **Open settings**. `@langstage` shows the same message. A different missing
  module, such as one of your agent's dependencies, still shows the last stderr line.

### Docs
- The README no longer says Marketplace and Open VSX publishing "come next": the extension
  is published on both. The release steps mention `extension/CHANGELOG.md`.

### Tests
- CI's `extension-build` job fails if the built VSIX lacks the Details or Changelog
  asset. `src/test/storePage.test.ts` checks that the store README documents every
  setting and palette command in `package.json`, uses only absolute links, and that
  `extension/CHANGELOG.md` has an entry for the `package.json` version.

## [0.5.36] - 2026-10-10

No new langstage-core requirement. The extension is unchanged.

### Fixed
- **An agent that can't be served exits 1 over the stdio loop (gh #158).** A spec that
  loads to something that isn't a runnable graph (an uncompiled `StateGraph`, the
  forgot-`.compile()` mistake; a factory function; a bare value such as `42`), or an agent
  whose build fails, gets `ready` and then the `error` frame, and the process exited `0`.
  A spec that fails to load (a `str` value, a missing file) exits `1`, and `--selfcheck`
  and `--message` exit `1` for all of these, so a supervisor or script keying on the exit
  code read the most common LangGraph mistake as success. It now exits `1`, as the exit
  code table documents. The frames are unchanged: `ready` with the handshake and no
  `checkpointer`, then the `error` frame. `run()` returns whether it served the agent, and
  `main()` exits `1` when it didn't. A loop that served the agent still exits `0` on
  `shutdown` or EOF, including when a turn failed along the way: that `error` frame is
  answered and the loop keeps serving. The extension doesn't read the exit code once
  `ready` has arrived, so the panel and `@langstage` behave as before.

## [Extension 0.6.2] - 2026-09-30

Needs no new sidecar, but expects langstage-vscode 0.5.35 or newer and warns about an
older one.

### Added
- **The extension checks which sidecar it spawned (gh #89).** It reads the handshake in the
  sidecar's `ready` frame (sidecar 0.5.35) before it sends a command, in `SidecarClient`,
  so the panel and `@langstage` both get it:
  - **A newer protocol is refused.** A sidecar whose `protocol` is newer than the one this
    extension supports (`1`) could have removed or redefined a command it sends, so it
    doesn't start: the status is `failed` with, for example, *"The langstage-vscode sidecar
    in python (0.7.0) speaks protocol 2, but this version of the LangStage extension
    supports protocol 1. Update the LangStage extension."*, and the process is stopped.
  - **An older sidecar gets a warning.** A sidecar older than 0.5.35, or one that doesn't
    report its version (every release before 0.5.35), still runs, but a warning names the
    interpreter and its version and offers a **Copy command** button for
    `<python> -m pip install -U langstage-vscode`. It shows once per interpreter per
    activation, however many sidecars the panel and `@langstage` start.
  - **`cancel` only where it is served.** Stop sends `cancel` when the sidecar lists it in
    its `capabilities`, or lists none (a sidecar older than 0.5.35, which serves it: no
    change there). A sidecar that lists capabilities without `cancel` couldn't stop the
    turn, so Stop ends the turn in the extension and stops that sidecar process instead.
  - `SidecarClient` exposes the handshake as `info` and on its `ready` status, next to
    `checkpointer`, and takes an `onReady` callback.

## [0.5.35] - 2026-09-30

No new langstage-core requirement.

### Added
- **`ready` carries a handshake (gh #89):** the sidecar's `version`, the `protocol` version
  and its `capabilities`:
  `{"type": "ready", "version": "0.5.35", "protocol": 1, "capabilities": ["message",
  "decision", "cancel", "shutdown", "checkpointer"], "checkpointer": {...}}`. `protocol`
  (`PROTOCOL_VERSION`) is bumped only for a breaking change: a command or frame removed or
  redefined. `capabilities` (`CAPABILITIES`) is the additive channel: the commands the
  stdio loop handles, plus `checkpointer` for the `ready` field gh #152 added. Every
  `ready` carries the three, including the one written before the `error` frame when the
  agent can't be built (which still has no `checkpointer`). The order of frames is
  unchanged, and a client that ignores unknown keys is unaffected. `--selfcheck --json`
  carries the same `version`, `protocol` and `capabilities`.

## [Extension 0.6.1] - 2026-09-30

### Changed
- **The "may not remember" note shows only when memory was lost (gh #152).** The panel marks
  a restored conversation (and every sidecar restart) with *"The agent may not remember the
  conversation above"*. It now reads the checkpointer the sidecar reports in its `ready`
  frame (sidecar 0.5.34) and leaves the note out when it is durable (`SqliteSaver`,
  `PostgresSaver`, ...), since that agent still has the conversation. With an in-memory
  checkpointer, before the sidecar is ready, or with an older sidecar that doesn't report
  one, the note is shown as before. `SidecarClient`'s `ready` status and the panel's
  `status` message carry the new `checkpointer` field.

## [0.5.34] - 2026-09-30

No new langstage-core requirement.

### Fixed
- **`shutdown` exits 0 (gh #151).** With stdin still open after `{"type": "shutdown"}`
  (the extension host keeps the pipe open until the process exits), the sidecar aborted at
  exit with `Fatal Python error: _enter_buffered_busy ... possibly due to daemon threads`:
  exit 134 (SIGABRT) on Linux, an access violation on Windows, every time. The daemon
  thread that reads commands was blocked inside `sys.stdin.buffer` holding its lock when
  the interpreter finalized. It now reads the unbuffered `sys.stdin.buffer.raw`, which has
  no such lock, so shutdown is a normal interpreter exit: exit 0, every frame already
  flushed, and atexit handlers (tracing flushes, a checkpointer's cleanup) still run. The
  EOF path was already clean and is unchanged.
- **`--selfcheck`'s PAUSED verdict no longer says approval is unwired (gh #155).** It said
  "Interactive approval is not wired into the chat UI yet, so this agent will wait on its
  first @langstage turn", which extension 0.6.0 made untrue. It now says the agent paused
  on a human-in-the-loop interrupt on its first turn, that the LangStage panel shows an
  approval card for it and `@langstage` decision buttons, and that `--repl` answers it with
  `:decision <verb>`. Exit `2`, `"ok": false` and `"interrupt": true` are unchanged.

### Added
- **`ready` reports the agent's checkpointer (gh #152):**
  `{"type": "ready", "checkpointer": {"kind": "InMemorySaver", "durable": false}}`. `kind`
  is the class name of the saver turns actually run with (read from the built agent, so
  the in-memory one core attaches to a graph compiled without one shows as
  `InMemorySaver`); `durable` is false for an in-memory saver or none, true for any other
  (`SqliteSaver`, `PostgresSaver`, ...). The agent is now built before `ready` is written;
  an agent that can't be built still gets a bare `ready` and then the `error` frame, as
  before. `--selfcheck --json` carries the same `checkpointer` object. `--show-config` does
  not, because it never loads the agent.

## [Extension 0.6.0] - 2026-09-26

The LangStage panel (still a preview) answers approvals, keeps several conversations and
remembers them across a window reload, and is now tested end to end without Copilot
([ADR 0001](docs/adr/0001-standalone-panel.md), build plan milestones M3 to M5). The
sidecar is unchanged (no protocol change, no Python release).

### Added
- **Approval card (M3).** A human-in-the-loop interrupt renders as an inline card (ported
  from the web app's `InterruptDialog`): each requested action with its arguments, and one
  button per verb in `allowed_decisions`: **Approve**, **Reject** with an optional reason,
  **Respond** with text, **Edit** with a JSON editor prefilled with the action's arguments
  (validated before sending; other actions are approved as they are), and a generic button
  for a custom verb. Decisions are built with `hitl.ts` `buildDecisions`, so the frame's own
  spelling and core's aliases (`accept`, `ignore`, `response`) carry through.
  - A decision the sidecar refuses (`error → turn_end`, no `ack`) keeps the card live and
    shows the error; an accepted one (`ack`) records the answer on the card.
  - While a conversation is paused, the message box says *Answer the request above to
    continue* and won't send (the sidecar refuses it too, gh #134).
- **Conversations (M4).** A conversation list in the panel's header: new, switch, rename,
  delete. Each conversation has its own `vscode-<uuid>` session id, so agent memory is never
  shared between conversations. The title is the first line of the first message.
  - One turn at a time per sidecar: a message sent while another conversation streams is
    queued by the host and shown as *queued*; Stop stops only its own conversation. Delete
    is offered only while a conversation has no turn in flight, and removes the transcript
    only.
- **Persistence (M4).** Conversations and their transcripts are saved per workspace in the
  extension's `storageUri` (per machine, not synced; atomic writes; a damaged file loads as
  empty) and restored on reload. When the sidecar process serving a conversation is
  replaced (a reload, a restart, a crash), the transcript is marked: *"The agent may not
  remember the conversation above"*, since an in-memory checkpointer has forgotten it, and a
  request still awaiting a decision is shown as no longer answerable. With no folder open,
  conversations last only as long as the window, and the list says so.
- **Tests without Copilot (M5).**
  - Playwright (`npm run test:e2e`): the real webview bundle in Chromium, wired through the
    real host logic (`PanelSession`, `ConversationStore`, `SidecarClient`) to the real
    sidecar, keyless: streaming, the tool card, reasoning, Approve / Respond / Reject with a
    reason / Edit JSON, a refused decision, Stop mid-turn, a second conversation queued,
    rename and delete, restore after a reload, an expired interrupt, no agent → Try the
    demo, and a bad agent spec. Every run records video.
  - An editor smoke test (`npm run test:smoke`, `@vscode/test-electron`): the extension
    activates with the chat API hidden (as in Cursor, VSCodium and code-server), the panel's
    view resolves, and a `--demo=tools` turn and a new conversation round-trip through the
    real host.
  - `npm run record` re-records `docs/assets/panel-demo.webm` and `.gif` from the harness.
  - CI runs both, on Ubuntu (the smoke test under `xvfb-run`).

### Changed
- **New conversation** keeps the previous conversations (it used to drop idle ones), and
  reuses the active conversation if it is still empty.
- The panel protocol gains a `decision` host message and a `decision` log entry, a `title`
  on `user`, `persistent` on `restore`, and the host-written `memory_reset` frame.

## [Extension 0.5.0] - 2026-09-26

The **LangStage panel (preview)**: the extension's own webview chat, which works with or
without Copilot and in every VS Code-based editor
([ADR 0001](docs/adr/0001-standalone-panel.md), build plan milestones M0 to M2). The
sidecar is unchanged (no protocol change, no Python release).

### Added
- **The LangStage panel.** An activity-bar view (`langstage.chat`) whose UI is a small
  React app bundled with esbuild (`dist/webview/main.js`, 188 KB), under a strict CSP
  (`default-src 'none'`, nonce'd script, no `connect-src`). It talks to the extension host
  over `postMessage` (a versioned protocol in `src/shared/panelProtocol.ts`), and the host
  to the panel's own stdio sidecar.
  - Streamed markdown replies; a new `message_id` starts a new block (gh #108).
  - Tool-call cards: name, arguments, result (truncated with an expand control), status and
    duration; `tool_start` and `tool_end` paired by `id`; other extractions shown on the
    card.
  - Reasoning as a collapsed block that streams in place.
  - One live **Tasks** checklist per conversation, updated in place by each `todos`
    extraction.
  - Errors inline, with the `traceback` collapsible.
  - Stop: a cooperative `cancel` that keeps the conversation's memory.
  - A status line: starting, ready, failed (the startup error verbatim, gh #131) or stopped;
    **Open settings** and **Try the demo** when no agent is configured; Retry / Restart.
  - Links in agent output open only through the host, after a confirmation, and only for
    http(s) and mailto. Raw HTML is never rendered.
  - Commands: **Open the LangStage panel**, **New conversation**, **Restart the agent**.
- Components are ported from the web app's frontend (`MessageBubble`, `ToolCallCard`,
  `TodoPanel`, and `useAgentStream`'s frame handling as a pure reducer), re-themed with
  the editor's `--vscode-*` colors.

### Changed
- **Shared `SidecarClient`** (`src/sidecar.ts`): spawn, `ready` gating, startup-error
  capture, frame routing, a turn queue, cooperative cancel and dispose, moved out of the chat
  participant. The participant (`src/participant.ts`) and the panel each own one; the
  participant's behavior is unchanged.
- **The chat participant is registered only where `vscode.chat` exists.** Activation used
  to call it unconditionally, which threw in editors without the chat API (Cursor,
  VSCodium, code-server).
- The extension declares `untrustedWorkspaces: { supported: false }` (running the agent
  executes workspace code) and `virtualWorkspaces: false` (the sidecar needs a folder on
  disk).
- The webview renders with Preact through `preact/compat`: 188 KB against React 19's
  387 KB for the same source (ADR 0001, open question 6). `node esbuild.mjs --react` builds
  with React.

### Tests
- `npm test` runs unit tests for the `SidecarClient` (a fake child process replaying a
  recorded `--demo=tools` transcript), the panel's host logic, the message protocol and the
  webview reducer: 43 tests, up from 8.
- `test/real-sidecar-check.js` drives the panel's host logic against the real sidecar
  (`--demo=tools`, keyless): the no-agent status and **Try the demo**, a streamed reply, a
  tool card, reasoning, and a cooperative cancel.
- `test/harness/` renders the real webview bundle in Chromium from a recorded transcript
  (the screenshot in the README).

## [0.5.33] - 2026-09-25

The sidecar adopts the LangStage family exit codes
([core ADR 0007](https://github.com/dkedar7/langstage-core/blob/main/docs/adr/0007-family-exit-codes.md)):
`0` ok, `1` failed, `2` paused on a human-in-the-loop interrupt, `64` usage error. No new
langstage-core requirement: the constants are defined in the sidecar.

### Changed (breaking for scripts that matched the old codes)
- **Usage errors exit `64`.** argparse errors (an unknown flag, `--demo=bogus`, a flag missing
  its value) were `2`, the code for "paused". Conflicting flags (`--demo` with `--agent`,
  `--repl` with `--message`) were `1`. The error text and where it is printed are unchanged.

### Unchanged (now pinned by tests)
- `--selfcheck`: `0` healthy, `2` paused on an interrupt, `1` failed. `--message`: `0` / `1` /
  `2`. `--repl`: `2` if an interrupt is left unanswered. No agent spec, a load failure and a bad
  workspace: `1`.

### Docs
- README "Exit codes" table; `--help` lists the codes.

## [0.5.32] - 2026-09-25

Deferred-backlog pass, plus answering human-in-the-loop interrupts from the chat panel.
Sidecar tests are in `tests/test_deferred_pass.py`; the extension's interrupt logic has
unit tests (`npm test`).

_Also ships VS Code extension 0.4.0 (`extension/package.json` 0.3.4 -> 0.4.0)._

### Added
- **Answer an interrupt from the chat (extension).** A turn that pauses on a
  human-in-the-loop interrupt used to tell you to start a new chat. It now shows each
  requested action (name, description, arguments) and a button per verb in the frame's
  `allowed_decisions`: **Approve**, **Reject**, **Respond…**, **Edit…**. They map to the
  new `@langstage /approve`, `/reject [reason]`, `/respond <text>` and `/edit <json>`
  slash commands, which send a `decision` on the conversation's own session (gh #133)
  and stream the resumed turn into the chat. Verbs are sent in the frame's spelling
  (`accept` for a legacy interrupt), one decision per requested action. A verb the
  interrupt doesn't allow is refused before it is sent, and the sidecar checks it again
  with core's `normalize_decision`. While the agent is paused, a plain message is not
  sent; the chat shows the buttons again. A decision the sidecar refuses keeps the
  buttons.
- **Installable `.vsix` (gh #138).** `npm run package` (`@vscode/vsce`) builds
  `langstage-vscode-<version>.vsix`, and CI uploads it as the `langstage-vscode-vsix`
  artifact on every run. The README documents `code --install-extension` as the install
  path until the extension is on the Marketplace. The extension now declares its
  license and repository, and CI runs `npm test`.
- **`--version` names the runtime (gh #132):** `langstage-vscode-sidecar 0.5.32
  (langstage-core 1.0.37, ag-ui-langgraph 0.0.45)`, the packages that set most of the
  sidecar's behavior.

### Fixed
- **A cancelled turn no longer leaves its prompt in the agent's history (gh #106).**
  A `cancel` aborted the turn after LangGraph had committed the human message, so the
  next turn saw two human messages in a row. A cancelled `message` turn now rolls the
  thread back to its checkpoint from before the turn (LangGraph's
  `update_state(..., as_node="__copy__")`), or deletes the thread if the cancelled turn
  was its first. The session and the rest of its memory are kept, as before. With an
  async-only checkpointer the rollback is skipped.

### Docs
- **`--help` lists the `--demo=tools` trigger phrases (gh #97)**: `use a tool`,
  `think`, `ask me`. Any other message is echoed, which used to look like a broken demo.

## [0.5.31] - 2026-09-25

Adopts langstage-core 1.0.37 for decision-verb matching. Tests are in
`tests/test_decision_verbs.py`. The extension is unchanged.

### Fixed
- **The raw stdio `decision` command checks each verb against the interrupt
  (gh #117).** Only `--repl` refused a verb the pending interrupt didn't list in
  `allowed_decisions`. Over the stdio protocol, which the extension uses, a disallowed
  verb was ACKed and resumed the graph. The sidecar now keeps each session's
  `allowed_decisions` and checks every decision with core's `normalize_decision`. A
  decision whose verb is missing or not allowed gets `error → turn_end` with no `ack`,
  and the interrupt stays pending. If one decision in the list is refused, none are
  sent.
- **An interrupt's `config` limits both the verbs offered and the verbs accepted
  (gh #114).** Since core 1.0.36, `allowed_decisions` follows the interrupt's
  `config`, so an approve-only interrupt advertises `["approve"]`. With the fix above,
  the stdio path also refuses the other verbs, so "offers and accepts exactly" is true
  on both paths.

### Changed
- **Both drivers accept the legacy aliases `accept` / `ignore` / `response`** for
  `approve` / `reject` / `respond`, in any case, when the interrupt allows the verb
  they stand for. `--repl` now uses the same core check as the stdio path. A
  decision reaches the graph as sent. Core rewrites aliases only for a
  `HumanInTheLoopMiddleware` interrupt, so a legacy `HumanInterrupt` graph still
  receives `accept`. The README's Sidecar protocol section lists the verbs and aliases.
- `langstage-core[agui]` floor raised to `>=1.0.37`. `--show-config --json` gains
  core's `omitted` key (the shared keys this surface doesn't use).

## [0.5.30] - 2026-09-25

Wave 4: advertised-not-honored + docs. Each fix has a regression test built from its
issue's repro (`tests/test_wave4_advertised.py`). The extension is unchanged.

### Fixed
- **`--show-config` shows `debug` (gh #95).** The sidecar honors `debug` (toml
  `debug = true`, `LANGSTAGE_DEBUG`, `--traceback`: the error frame carries the traceback),
  but `--show-config` and `--show-config --json` still hid it as an inert server key
  (gh #14). It is now a resolved row with its value and source. `host` / `port` / `title`
  stay hidden, since the stdio sidecar ignores them.
- **A real agent's `write_todos` renders as the Tasks checklist (gh #98).** The README
  advertises todo updates, and the extension renders a `todos` `extraction` frame as a
  **Tasks** checklist, but the sidecar wired extractors only for `--demo=tools`, so no real
  agent ever produced that frame. Every non-demo turn now wires core's `TodoExtractor`, so a
  `write_todos` result (the `deepagents` planning tool) emits
  `{"type": "extraction", "tool_name": "write_todos", "extracted_type": "todos", ...}`.
  Other tool results are unchanged.
- **`--selfcheck` reports an interrupt pause distinctly (gh #130).** An agent whose
  preflight turn paused on a human-in-the-loop interrupt got `OK`, `ok: true` and exit 0,
  while `--message` on the same turn exits 2. Interactive approval is not wired into the
  chat UI yet, so such an agent waits on its first `@langstage` turn. The verdict is now
  `PAUSED: ...` (`"ok": false, "interrupt": true` in `--json`), exit `2`, the same pause
  code `--message` / `--repl` use. `--help` and the README document the codes.

### Docs
- **The README's Events list names every frame the sidecar emits (gh #102).** It was
  missing `reasoning` and `extraction`. It now also shows the current keys:
  `message_id` / `role` / `node` on `content`, `id` / `args` / `status` / `duration_ms` on
  the tool frames, `review_configs` / `allowed_decisions` on `interrupt`, `outcome` on
  `complete`, and `traceback` on `error` in debug mode. A test compares the list against
  the frames the sidecar actually emits.

## [0.5.29] - 2026-09-24

_Also ships VS Code extension 0.3.4 (`extension/package.json` 0.3.3 -> 0.3.4)._

Wave 3: surface-local correctness. Every fix has a regression test built from its issue's
repro (`tests/test_wave3_local_correctness.py`).

### Fixed
- **Non-ASCII chat input reaches the agent intact on Windows (gh #119, #136).** The sidecar
  decoded incoming commands with the pipe's locale encoding (cp1252 on Western Windows), so
  `café 世界 🚀` reached the agent as `cafÃ© ä¸–ç•Œ ðŸš€`. A character with a byte cp1252 leaves
  undefined (`🍁` and much of the emoji block) crashed the stdin reader thread and the whole
  sidecar, with no `error` or `turn_end`. The raw stdio loop now reads the binary stdin and
  decodes each line as UTF-8. A line that isn't UTF-8 gets an `error` frame and the loop keeps
  serving, and a failure reading stdin is reported as a frame, never a silent exit.
- **A `message` with a non-string `content` gets a one-line `error` (gh #113).** `content: 123`
  or `true` returned a multi-line Pydantic `ValidationError` naming AG-UI's internal content
  types. It is now `message 'content' must be a string`, as `error → turn_end` with no `ack`
  (the gh #118 rule for rejected commands). List content (AG-UI's multimodal shape) still
  passes through.
- **A non-string `session_id` gets a one-line `error` (gh #122).** On a `message`, `null` or
  `99` returned a raw `RunAgentInput`/`thread_id` error and was echoed back in `turn_end`; on a
  `decision`, an unhashable id (a list) crashed the command loop. `message`, `decision` and
  `cancel` now reject it (`<command> 'session_id' must be a string`). The rejected
  `message`/`decision` still ends with `turn_end`, which carries no `session_id`.
- **A `message` sent while its session is paused on an interrupt is refused, not silently
  swallowed (gh #134).** It was acked, re-drove the turn (which just re-interrupted), and never
  reached the agent. It is now `error → turn_end` telling you to answer with a `decision`; the
  interrupt stays pending, so a `decision` still resumes it. Other sessions are unaffected.
  The extension can't send a `decision` yet, so its interrupt card now says the conversation
  stays paused and to start a new chat to continue.
- **A workspace root that is an existing file is a clean config error (gh #121).** It raised
  an uncaught `FileExistsError`: a traceback and a dead sidecar before `ready`, and a crashed
  `--selfcheck --json`. It is now `workspace root '…' is not a directory`: an `error` frame on
  the stdio loop, `error:` on stderr for `--message`/`--repl`, a FAIL verdict for `--selfcheck`.
  A missing root is still created, as before.
- **`--selfcheck` no longer reports healthy by validating the demo stub in place of a
  misconfigured agent (gh #124).** With `[agent] specc = ...` (or an `[agents]` table) no spec
  resolved, so the preflight fell back to the stub and said OK / `"ok": true`. It now FAILs and
  names the key. With no config at all it still passes, but says it only validated the runtime
  with the demo stub, and `--json` adds `"demo_fallback": true`.
- **The console-script preflight finds a dotted spec in the workspace (gh #116).**
  `langstage-vscode-sidecar --selfcheck --agent my_agent:graph --workspace <ws>` launched from
  outside `<ws>` false-FAILed with `ModuleNotFoundError`, although the extension (`python -m`,
  cwd = workspace) loads it. When core can't find a dotted spec's package from the launch
  directory, the sidecar retries core's loader with the workspace as `base_dir`. Core's guard
  still applies, so a missing dependency inside the agent is never masked. (Launching from the
  workspace itself already worked since 0.5.28.)
- **Extension: a startup failure shows the sidecar's own message, not "sidecar exited before it
  was ready" (gh #131).** The sidecar reports a missing spec, a spec that fails to load, or a bad
  workspace as an `error` frame before `ready`; the extension dropped it because no turn was
  listening yet. It now keeps that frame and shows its text. If the sidecar dies before writing
  any frame (say, the interpreter lacks `langstage-vscode`), it shows the last line of stderr.
  The extension also reads the sidecar's stderr now, so a chatty agent can't fill that pipe and
  block.
- **Extension: the interrupt card names the action for a single-object `interrupt({...})` (gh
  #101).** Core keeps that request nested (`{"action_request": {"action": ...}}`), and the card
  read only the top-level `action`, so it said "an action". It now reads both shapes, like the
  sidecar's `--message`/`--repl` notice.

### Changed
- **Protocol: the README documents the new `error → turn_end` rejections, UTF-8 input, and the
  pre-`ready` startup `error` frame.** `--selfcheck --json` gains `demo_fallback` (additive).

## [0.5.28] - 2026-09-24

_Also ships VS Code extension 0.3.3 (`extension/package.json` 0.3.2 -> 0.3.3)._

Requires **langstage-core >=1.0.36** (up from >=1.0.32). Most of the fixes below are core's
Wave 2 root-cause fixes, which this release adopts. The sidecar now calls core's APIs instead
of keeping its own copies, and every fix has a regression test on the vscode path, built from
its issue's repro (`tests/test_core_1036_adoption.py`).

### Fixed
- **A stray space around the agent spec no longer breaks loading (gh #135).** `"agent.py:graph "`
  (a copy-paste artifact in `langstage.agentSpec`) failed with `has no attribute 'graph '`.
  Core now strips the spec.
- **A leading `~` in the agent spec or workspace root expands to your home directory (gh #125).**
  It used to be read literally, so the spec failed with `FileNotFoundError` and a
  `[workspace] root = "~/..."` quietly created a literal `~` directory in the project.
- **A relative `[agent] spec` or `[workspace] root` in `langstage.toml` resolves against that
  file's directory, not the cwd (gh #123, #126).** `--selfcheck` / `--message` from a project
  subdirectory no longer false-FAIL or create a junk workspace directory there. A dotted
  `pkg.mod:graph` spec in `langstage.toml` also resolves from the file's directory: the sidecar
  passes `cfg.toml_dir_for("agent_spec")` to core's loader as `base_dir`.
- **The `[configurable]` table in `langstage.toml` reaches the graph (gh #127).** It was accepted
  and silently dropped. It is now forwarded as the graph's `config["configurable"]` on every turn
  (extension, `--message`, `--repl`, `--selfcheck`), and `--show-config` shows it (a
  `configurable` key in `--json`).
- **`--show-config` reports a malformed `langstage.toml` as MALFORMED, with the parse error, not
  as absent (gh #110).** `--json` adds `toml.malformed` and `toml.malformed_files`.
- **`--show-config --json` lists every config file it read in `toml.paths`, global first (gh
  #107).** `toml.path` keeps its old meaning (the highest-precedence file).
- **A legacy `DEEPAGENT_*` env var is announced once, not twice (gh #112).** The raw
  `DeprecationWarning` pointing at `sys.exit(main())` is gone; the `note:` stays.
- **An interrupt advertises only the decisions its own config allows (gh #114).** An approve-only
  `HumanInterrupt` used to advertise all four verbs; `--message` and `--repl` now offer, and
  `--repl` accepts, only the allowed ones.
- **Answering an interrupt no longer prints ag-ui-langgraph's
  `forwardedProps.command.resume is deprecated` warning to stderr (gh #103).**
- **Separate assistant messages get a paragraph break (gh #108).** Content frames now carry
  `message_id`. When it changes, the extension's chat panel and the `--message` / `--repl` text
  output start a new paragraph, so two nodes' replies are no longer glued into one line.
- **Content from an earlier node is kept when a later node errors (gh #105).** The partial reply
  now streams before the `error` frame, where only the error used to reach the client.
- **An agent that prints at import no longer corrupts stdout.** An import-time `print` (a
  banner or a debug line) went to stdout, which is the NDJSON protocol channel. That broke the
  extension's frame stream and `--json`, and polluted the `--message` reply. The sidecar now
  loads the agent with core's `load_agent_spec(..., stdout_to_stderr=True)` on every path (the
  stdio protocol, `--message`, `--repl`, `--selfcheck`, `--json`), so those prints go to stderr.

### Changed
- **Content frames carry `message_id`, and `complete` carries `outcome`** (`"complete"` or
  `"interrupted"`). Both keys are additive; the README's protocol section documents them.
- **`--show-config --json` gains `toml.paths`, `toml.malformed`, `toml.malformed_files`,
  a top-level `issues` list and a `configurable` object.** No existing key changed.

### Removed
- **`_absolutize_spec_path`**, the sidecar's own spec pre-pass. It ran before `~` expansion. The
  launch-cwd behavior it provided (a relative `--agent` still loads from where you typed it, even
  though the sidecar enters the workspace before importing, gh #88) now comes from core's
  `load_agent_spec(spec, base_dir=<launch cwd>)`.
- **`_write_safe`**, the sidecar's copy of the cp1252-safe writer. `--message`, `--repl`,
  `--show-config` and the `--selfcheck` verdict now write through `langstage_core.console.safe_write`.

## [0.5.27] - 2026-09-23

_Also ships VS Code extension 0.3.2 (`extension/package.json` 0.3.1 -> 0.3.2)._

### Security
- **Each VS Code chat conversation now gets its own `session_id`, so one chat's memory can no longer
  bleed into another (gh #133).** The extension sent every turn of every conversation with the constant
  `session_id: "vscode"` (hence one LangGraph `thread_id`) and isolated conversations only by restarting
  the sidecar on a conversation's **first** turn. Resuming an earlier chat never hits that restart, so
  after using chat B, a follow-up in chat A reused B's warm process and landed on B's thread: A's reply
  was built from B's messages (anything pasted there included), with no signal. With a durable
  checkpointer the constant id was worse still: every chat, across restarts, shared one thread. The
  extension now mints a random `vscode-<uuid>` on a conversation's first turn, returns it in the
  `ChatResult` metadata, and reads it back from `chatContext.history` on later turns, sending it on both
  `message` and `cancel`. A conversation with no id in its history (one begun before this release) gets a
  fresh id, never a derived one that could collide with another chat's. The new-chat restart is kept, so
  resuming an older chat after starting a new one now begins on a clean in-process thread instead of
  someone else's. The sidecar already isolated threads per `session_id`; new tests pin that interleaved
  turns of two ids in one process each see only their own history (with the graph's own checkpointer and
  with the auto-attached one) and that a shared id is what bled.

### Fixed
- **A rejected `message` or `decision` now ends its turn with `turn_end`, so an empty `@langstage` prompt
  no longer hangs the chat forever (gh #118, PR #120 by @agenticarus).** An empty-`content` `message`, a
  malformed `decision` (gh #33) and a `decision` with no pending interrupt (gh #65) emitted only an
  `error` frame; the extension ends a turn on `turn_end`, so the spinner never stopped. Each rejection is
  now a zero-length turn, `error → turn_end` with no `ack`, and the README's protocol section documents
  that shape next to the agent-failure `ack → error → turn_end`. The extension also short-circuits an
  empty or whitespace-only prompt with a hint instead of sending it. Thanks to @agenticarus for the fix.

## [0.5.26] - 2026-08-08

### Fixed
- **`cancel` now actually aborts the in-flight turn instead of only relabelling its natural-completion
  frame (gh #93).** The streaming `cancel` command (gh #67 / #69) did the "keep the process/session
  alive" half correctly but not the "stop pumping the AG-UI stream and cancel the underlying task" half:
  the sidecar's single-threaded pump blocked inside one `agen.__anext__()` for the whole turn, so a
  `cancel` was only observed *between frames* — never during a turn that produced **no** frames for
  seconds (a node awaiting a slow model/tool, the textbook cancel case). The underlying turn therefore
  ran to **full natural completion**; the sidecar withheld/discarded the real reply and emitted `cancelled`
  only at the moment the turn would have finished on its own. Cancel interrupted no work, saved no time,
  and (worse) the reply the graph actually produced was silently dropped from the stream while the turn
  still ran through the checkpointer — an assistant turn the user never saw leaking into the next turn's
  memory. The pump (`stream_events_sync`) now polls the cancel predicate **while awaiting each frame** and,
  when it fires, `task.cancel()`s the in-flight turn's task — which throws `CancelledError` into the core
  async generator at its current await point (its `aclose()` teardown runs and the ag-ui run task is torn
  down), aborting the turn at once and yielding a `STREAM_CANCELLED` sentinel — **without** touching the
  session/checkpointer, so the next turn on that thread still has memory. The between-frames check (gh #67)
  is kept for turns that *are* streaming frames. Verified against the issue's repro (a node awaiting ~6s in
  0.2s slices, `cancel` ~1s in): `cancelled` now arrives ~0.05s after `cancel` (was ~5.5s — the turn's
  natural end), the node's reply is never produced (not produced-then-swallowed), no `complete`/`finished-normally`
  frame is emitted, and the session survives for the next command. This is sidecar-local — the core
  `iter_*` generators already respond to task cancellation; the gap was the sidecar not cancelling the task.

## [0.5.25] - 2026-08-06

### Fixed
- **`--workspace` now enters the workspace *before* the agent module is imported, so a preflight no
  longer false-FAILs an agent that does import-time relative I/O (gh #88).** The sidecar `chdir`ed into
  the workspace only **after** `load_agent_spec()` had already imported the agent module, so an agent that
  does module-level (import-time) relative file I/O — loading a prompt/config/`.env`/data file at import —
  was imported from the **launch cwd**, not the workspace. In the real extension run path this is invisible
  (the extension spawns the sidecar with `cwd: workspace`, so import-time cwd already *is* the workspace),
  but the documented preflight (`--selfcheck` / `--message` with `--workspace`, launched from an arbitrary
  shell dir) imported the agent at that shell's cwd and gave a **false FAIL**
  (`FileNotFoundError: 'prompt.txt'`) for an agent that runs fine in `@langstage` chat. This is the residual
  of the same "enter the workspace before doing work" class fixed for the *turn* in gh #79, applied one step
  earlier — before import. `os.chdir(workspace_root())` now runs **before** `load_agent_spec()` on both the
  run path and `--selfcheck`; a relative `-a ./x.py:graph` spec is absolutized against the launch cwd first
  (so it still loads from where you pointed, cf. cli gh #30), then imported from inside the workspace —
  faithful to the extension's spawn. Regression tests pin that the agent module is imported (and reads a
  workspace-relative file) with cwd == the workspace on both the `--message` and `--selfcheck` paths.
- **`debug = true` in `langstage.toml` is now honored, not silently ignored (gh #90, finishes gh #83).**
  Since 0.5.24 (gh #83) the crash-location traceback had three documented, interchangeable opt-ins meant to
  be layers of one setting on the family config chain (`defaults < langstage.toml < LANGSTAGE_* env < CLI
  flags`): the `--traceback`/`--debug` flag, `LANGSTAGE_DEBUG=1` in the env, and `debug = true` in
  `langstage.toml`. `HostConfig.resolve()` **did** resolve `cfg.debug` from the TOML key, but the sidecar
  only ever enabled the traceback via `args.traceback` or the env var core reads directly — it never
  consulted the resolved `cfg.debug`, so the **TOML layer was dead** while its env/flag siblings worked. A
  project that pins `debug = true` to keep crash tracebacks on (exactly as it pins `[agent] spec`) got terse
  errors with no hint why. The debug gate now reads `if args.traceback or cfg.debug:` (moved **after**
  `resolve()` so the resolved value is available), so all three sources set `LANGSTAGE_DEBUG` for the turn
  and the error sinks render the traceback identically — `debug = true` in the toml alone now produces the
  full Python traceback, same as `LANGSTAGE_DEBUG=1` / `--traceback`. A regression test pins the TOML-only
  path (no env, no flag).

## [0.5.24] - 2026-08-03

Requires **langstage-core >=1.0.32** (up from >=1.0.30) — two of the changes below surface
mechanisms core added in 1.0.32.

### Added
- **`--show-config` now surfaces unknown / misspelled `langstage.toml` keys (gh #82).** `--show-config`
  is the sidecar's "why isn't my agent loading?" verb, but a one-character typo in the config path the
  README steers users to (`specc` for `spec`, a stray `modell`, a whole misspelled `[agents]` section)
  was **silently dropped** — the single most common real-world misconfiguration, and the only case in an
  otherwise thoroughly-instrumented config chain with no diagnostic. It read identically to "no config at
  all." core 1.0.32 collects those ignored keys (`HostConfig.unknown_toml_keys()`) and both `describe()`
  and `config_dict()` now report them, so the sidecar's `--show-config` — which renders through both —
  surfaces them with no local wiring, purely on the `>=1.0.32` floor bump: the human text gains an
  `unknown TOML keys (ignored - a typo or wrong table?): agent.modell` line, and `--show-config --json`
  reports them under `toml.unknown_keys`. A clean, fully-recognized toml reports none.
- **`--traceback` / `--debug` flag (also honored via `LANGSTAGE_DEBUG=1`) shows WHERE your agent crashed
  (gh #83).** Every agent-error path surfaced only `Type: message` and discarded the traceback, so on a
  *real* failing agent you couldn't tell which line threw — you'd abandon the preflight verbs and re-run
  under a bare `python -c` to get a stack. core 1.0.32 carries the failing turn's Python traceback in the
  terminal `error` frame when `LANGSTAGE_DEBUG` is set; `--traceback` sets that env for the turn and the
  error sinks render the frame's `traceback` — to **stderr** in text mode (stdout stays the clean reply
  channel, per gh #78) and in the raw / `--json` error frame as-is. `--selfcheck --json` gains a matching
  `traceback` field (and prints it under the FAIL line in text mode) so CI can log it. Default off →
  today's terse output is byte-identical; `LANGSTAGE_DEBUG=1` alone works for the extension / CI path
  where argv can't be extended.
  ```console
  $ langstage-vscode-sidecar --agent ./deep_crash.py:graph --message "hi" --traceback
  error: KeyError: 'missing_key'
  Traceback (most recent call last):
    ...
    File ".../deep_crash.py", line 5, in respond
      return helper({})
    File ".../deep_crash.py", line 3, in helper
      return x["missing_key"]
  KeyError: 'missing_key'
  ```

### Fixed
- **`--message` / `--repl` text mode no longer leaks a raw JSON `error` frame to stdout on "no agent spec"
  or mutually-exclusive-flag misuse (gh #84, finishes gh #78).** gh #78 routed the agent-*load*-failure
  `fail()` to stderr in text mode, but two sibling `fail()` sites the same front doors reach **first** were
  missed: a `--message`/`--repl` invocation with no agent configured (the most common first-run mistake)
  and `--repl --message` / `--demo --agent` misuse still printed `{"type":"error",...}` to **stdout**, so a
  captured `reply=$(langstage-vscode-sidecar --message hi)` got a JSON blob as if it were the reply. The
  text-vs-`--json` routing now lives in the shared `fail()` helper, so **every** front-door failure writes
  `error: <msg>` to **stderr** with stdout empty; `--json` still emits the JSON frame; and the raw stdio
  loop the extension drives (no `--message`/`--repl`) is unchanged — still the stdout NDJSON `error` frame
  that consumer wants.
- **README memory note corrected: a checkpointer-less graph *does* remember within one process (gh #85).**
  The README claimed in three places that a graph compiled **without** a checkpointer is stateless across
  turns and that `--repl` catches "the missing-checkpointer mistake." That is backwards in the shipped
  runtime: core's `build_agent` auto-attaches an `InMemorySaver` to any graph that lacks one (the AG-UI
  adapter needs threaded state, and it avoids a hard "No checkpointer set" crash), so within **one** sidecar
  process (the extension's per-conversation process since gh #54, and `--repl`) a checkpointer-less graph
  carries memory across turns keyed by `session_id`/`thread_id`. The note now says so: compiling your own
  checkpointer chooses *which* one is used, not *whether* one turn remembers the next in-process; the real
  distinction is **in-process vs. cross-process** — the auto-attached (in-memory) saver is lost when the
  process ends, and durable cross-process memory still needs a **persistent** checkpointer (`SqliteSaver`,
  `PostgresSaver`, …). A regression test pins the checkpointer-less-remembers-in-one-process behavior.

## [0.5.23] - 2026-07-31

### Fixed
- **`--demo=tools` now actually emits the advertised `extraction` frame (gh #77).** The README,
  `--help`, and the 0.5.21 CHANGELOG all promise the rich-frame demo exercises an `extraction` frame,
  but the sidecar drove `iter_event_frames(...)` with the default `extractors=()`, so `extraction` was
  **unreachable** — only `tool_start` / `tool_end` / `reasoning` / `interrupt` ever appeared, one short
  of the five advertised. `extraction` is emitted only when a `ToolExtractor` is wired into the turn;
  for the demo graph that is `langstage_core.demo.tools.demo_extractors()` (the same source the demo
  graph itself uses). The fix threads an `extractors` argument through `run()` → `_run_turn_agui` →
  `stream_events_sync` → `agui_events` → `iter_event_frames`, and the `--demo=tools` path now passes
  `demo_extractors()`. Every other path (a real adopter's `--agent`) keeps `()`, so their turns are
  unchanged. The verbatim documented command now shows the frame:
  ```console
  $ langstage-vscode-sidecar --demo=tools --message "please use a tool" --json \
      | python -c "import sys,json,collections as c;print(dict(c.Counter(json.loads(l)['type'] for l in sys.stdin if l.strip())))"
  {'ready': 1, 'ack': 1, 'tool_start': 1, 'tool_end': 1, 'extraction': 1, 'content': 22, 'complete': 1, 'turn_end': 1}
  ```
- **`--message` / `--repl` text mode no longer leaks a raw JSON `error` frame to stdout on agent-load
  failure (gh #78).** These are the human/CLI front doors: text mode keeps stdout the clean reply
  channel and puts diagnostics on stderr, and `--json` is the switch for raw frames. Both contracts were
  honored when an agent loaded and then errored at *runtime*, but a *load* failure (typo'd path, import
  error) went through the raw-protocol `fail()` helper and printed `{"type":"error",...}` to **stdout**
  in every mode — so `reply=$(langstage-vscode-sidecar --agent ./typo.py:graph --message hi)` captured a
  JSON error blob as if it were the reply. A load failure in text mode now writes `error: <msg>` to
  **stderr** (identical in shape to the runtime-error path) with stdout empty; `--json` still emits the
  JSON error frame; and the raw stdio loop the extension drives is unchanged (still the stdout NDJSON
  frame that consumer wants).
- **`--selfcheck` drives its preflight turn from the workspace, not the launch cwd (gh #79).** Every
  runtime path (`run()` / `--message` / `--repl`) does `os.chdir(workspace_root())` after resolving the
  spec (ADR 0006 / gh #30), so a bring-your-own agent's raw relative file I/O lands in the workspace.
  `--selfcheck` called `apply_workspace(...)` (which only *publishes* the workspace to env) but skipped
  the `os.chdir`, so it drove its one validation turn from the launch cwd — a cwd-sensitive agent was
  preflighted in the wrong directory, and a green selfcheck gave false confidence about where the
  runtime's file behavior actually lands (the "selfcheck ≠ runtime → false green" class already fixed
  for the agui path in gh #28). `_selfcheck` now `os.chdir(workspace_root())` after resolving the spec,
  before driving the turn, making its in-code "same as the real run path" comment true.
- **A valid-JSON but non-object command line no longer crashes the whole command loop (gh #80).** A
  line that is syntactically valid JSON yet not an object — a bare string, number, array, `null`, or
  boolean — parsed past the `json.loads` guard and then hit `cmd.get("type")` on a non-dict, raising an
  uncaught `AttributeError` that unwound out of `run()` → `main()` and killed the process (exit 1),
  tearing down every session and its in-process checkpointer. This was strictly worse than every sibling
  malformed-input case (invalid JSON, unknown command type, empty content, empty `decisions`), all of
  which emit an `error` frame and continue. The loop now validates that the parsed command is a JSON
  object before dispatch and emits `{"type":"error","error":"command must be a JSON object"}` and
  `continue`s, keeping the process, its sessions, and their checkpointers alive.

## [0.5.22] - 2026-07-26

### Fixed
- **A finished, non-token-streamed `AIMessage` with 2+ `text` blocks no longer silently drops every
  block but the first (gh #75).** When an agent returned a completed `AIMessage` whose `content` was a
  list of `text` blocks (e.g. `[{"type":"text","text":"First half. "},{"type":"text","text":"Second
  half."}]`), the sidecar emitted only the **first** block as a `content` frame and dropped the rest —
  wrong-but-plausible output with a clean exit 0, so nothing flagged the loss. The root cause was in
  `langstage-core`: ag-ui's `resolve_message_content` flattens list content to the first text block,
  and core's snapshot walk (the path that renders a finished message that never token-streamed) relied
  on it. **The fix ships in `langstage-core` 1.0.30**, whose snapshot walk re-reads the original
  LangChain messages from the graph checkpoint and uses `message.text` (all text blocks joined) on both
  wires. This release inherits that fix and **raises the `langstage-core` floor to `>=1.0.30`** so a
  fresh `pip install langstage-vscode` always pulls the corrected core. No sidecar code logic changed;
  a keyless regression test was added asserting a finished multi-text-block `AIMessage` emits **both**
  blocks.
  ```console
  # before (core 1.0.28): second block dropped
  $ langstage-vscode-sidecar --agent ./blocks_repro.py:graph --message hi
  First half of the answer.
  # after (core 1.0.30): both blocks render
  $ langstage-vscode-sidecar --agent ./blocks_repro.py:graph --message hi
  First half of the answer. Second half of the answer.
  ```

## [0.5.21] - 2026-07-25

### Added
- **`--demo` now takes a `{echo,tools}` choice, so a keyless adopter can exercise the extension's
  *headline* rendering — tool calls, reasoning, and HITL interrupts — in one command, no agent and no
  API key (gh #73).** The sidecar's `--demo` was a bare `store_true` that only ever served the echo
  stub, which emits nothing but `content` frames. But the README's **Usage** section promises the
  extension renders "the agent's **content, tool calls, reasoning, and todo** updates", and the
  protocol advertises `tool_start` / `tool_end` / `reasoning` / `extraction` / `interrupt` frames —
  none of which anything keyless could produce. So the one command a brand-new adopter runs to "see
  it work" (`--demo`) exercised the *least* interesting path, and seeing the frames the extension
  actually exists to render meant writing a custom agent **and** supplying an API key. Meanwhile the
  family sibling already solved this: `langstage-agui --demo=tools` serves the rich-frame demo. Now
  the two keyless surfaces match, flag-for-flag:
  ```console
  $ langstage-vscode-sidecar --demo=tools --message "please use a tool" --json \
      | python -c "import sys,json,collections as c;print(dict(c.Counter(json.loads(l)['type'] for l in sys.stdin if l.strip())))"
  {'ready': 1, 'ack': 1, 'tool_start': 1, 'tool_end': 1, 'content': 22, 'complete': 1, 'turn_end': 1}
  $ langstage-vscode-sidecar --demo=tools --message "think about it"  # streams `reasoning` frames
  $ langstage-vscode-sidecar --demo=tools --message "ask me first"    # HITL `interrupt`, exits 2
  ```
  This is **pure CLI wiring** — the rich demo graph (`langstage_core.demo.tools:graph`) already ships
  in the base `langstage-core[agui]` dependency and already drove these frames through the sidecar via
  `--agent langstage_core.demo.tools:graph`; this just gives it the keyless front door its sibling
  already has. `--demo` became `nargs="?", const="echo", choices=["echo","tools"]` over a
  `DEMO_SPECS = {"echo": "…demo.stub:graph", "tools": "…demo.tools:graph"}` map that mirrors
  `langstage_core/agui/__main__.py`, so muscle memory transfers across the family and `--demo=<bad>`
  is a clean argparse choices error. **Bare `--demo` is byte-for-byte unchanged** — it still resolves
  "echo" (the const), serves the same echo stub, and every existing `--demo` invocation and test
  behaves identically. The choice composes with the existing verbs for free: `--demo=tools --selfcheck`
  validates the rich graph keyless, `--demo=tools --repl` answers an interrupt inline, and
  `--demo=tools --agent …` still errors as mutually exclusive.

## [0.5.20] - 2026-07-25

### Added
- **`--show-config --json`: the diagnostic verb the extension most needs to read now has a
  machine-readable form — and `--json` here no longer silently does nothing (gh #71).**
  `--show-config` is the sidecar's "why isn't my agent loading?" verb — it reports the **resolved**
  `agent_spec`/`workspace_root`, *which layer* each value came from (default < `langstage.toml` <
  env < CLI override), and *which* `langstage.toml` (if any) was read. That is exactly what the VS
  Code extension needs to surface when a chat turn fails ("agent_spec = `foo.py:graph`, resolved
  from langstage.toml at `/path`"), and exactly what a CI preflight wants to assert on. But it was
  the **only** diagnostic verb in the sidecar with no machine-readable form: every sibling already
  honored `--json` (`--selfcheck --json` -> `{"type": "selfcheck", ...}`; `--message`/`--repl
  --json` -> raw `event_to_dict` frames), so a programmatic consumer was forced to screen-scrape
  column-aligned text whose layout is not a stable contract. **Worse, `--show-config --json` was
  silently accepted and IGNORED** — it printed the plain text with exit 0, so a caller who
  reasonably expected JSON got text and no error. Now `--show-config --json` emits **one JSON
  object** — the resolved values with full provenance — and exits 0:
  ```json
  {"type": "show_config",
   "config": {"agent_spec": {"value": null, "source": "default", "env": "LANGSTAGE_AGENT_SPEC", "legacy_env": "DEEPAGENT_AGENT_SPEC", "toml": "agent.spec"},
              "workspace_root": {"value": ".", "source": "default", "env": "LANGSTAGE_WORKSPACE_ROOT", "legacy_env": "DEEPAGENT_WORKSPACE_ROOT", "toml": "workspace.root"}},
   "toml": {"found": false, "path": null}}
  ```
  The `config`/`toml` payload comes straight from `HostConfig.config_dict(omit_keys=...)` (new in
  langstage-core 1.0.27 — the machine-readable twin of `describe()`), using the **same**
  `omit_keys=[host, port, debug, title]` the human text uses (gh #14), so the JSON and the text
  agree on which keys show and the `source` labels are the resolver's own, not a re-derivation that
  could drift. The `"type": "show_config"` discriminator follows the sibling `--selfcheck --json`
  envelope so a client can switch on it. **`--show-config` WITHOUT `--json` is byte-for-byte
  unchanged** (the aligned human report); the JSON goes through the same cp1252-safe writer as the
  text form (it is already ASCII via `ensure_ascii`), and a `WindowsPath` workspace/toml value is
  stringified. Requires **langstage-core >= 1.0.27** (the dependency floor is bumped for
  `config_dict()`).

## [Extension 0.3.1] - 2026-07-23

_VS Code extension only (`extension/package.json` 0.3.0 -> 0.3.1). No sidecar / PyPI
release — the Python `langstage-vscode` package is unchanged at 0.5.19._

### Fixed
- **"Stop" in the chat now cancels the turn cooperatively instead of killing the sidecar, so
  conversational memory survives a cancel (gh #69).** This is the extension (client) half of gh #67,
  whose sidecar half shipped in 0.5.19 above. The extension's `runTurn()`
  (`extension/src/extension.ts`) still handled `onCancellationRequested` by calling
  `disposeSidecar()` — killing the long-lived process and wiping its in-process `MemorySaver` — under
  a comment that became **factually false** once 0.5.19 landed (_"The stdio protocol has no per-turn
  cancel command…"_). So hitting the chat "stop" button mid-turn silently erased the whole
  conversation's memory, the exact harm gh #67 set out to fix. Now `onCancellationRequested` writes
  the cooperative `{"type":"cancel","session_id":"vscode"}` command to the live sidecar over the same
  stdin JSON-lines writer used for `message`/`decision`, and lets the resulting `cancelled` ->
  `turn_end` frames end the turn through the normal frame loop **without tearing the process down** —
  so the session, its `thread_id`, and its checkpointer stay alive and the next turn reuses the same
  warm process (same `session_id` -> same LangGraph `thread_id`) with memory intact. `disposeSidecar()`
  is now reserved for genuine teardown (extension deactivate, config change, a new conversation, and a
  sidecar crash), not a per-turn cancel; if the sidecar's stdin is already gone when a cancel fires,
  it falls back to a clean teardown so the turn still ends. The now-false comment is replaced with an
  accurate one, and the `cancelled` frame is documented as an intentionally silent terminal frame in
  the dispatcher (not mistaken for an error or unknown frame).

## [0.5.19] - 2026-07-23

### Added
- **A cooperative per-turn `cancel` command: stop an in-flight turn WITHOUT tearing down the
  session and its in-process checkpointer (gh #67).** The stdio protocol had exactly three
  client->sidecar commands — `message`, `decision`, `shutdown` — and **no way to abort a running
  turn**. So the only way the extension could honor a "stop" in the chat UI was to **kill the whole
  sidecar process** (`disposeSidecar()`), which throws away the long-lived session and its
  in-process `MemorySaver` — cancelling one slow turn silently reset the entire conversation's
  memory (the very thing gh #54 keeps one process alive to preserve), and paid a full interpreter +
  agent reload on the next turn. The extension's own code said as much in a comment. Now a fourth
  command aborts just the current turn:

  ```jsonc
  {"type": "cancel", "session_id": "s1"}
  ```

  - **It stops the streaming turn cooperatively.** The raw stdio loop is single-threaded and, while
    pumping a turn's frames, never reads stdin — so on that path a background reader now surfaces a
    `cancel` mid-turn. Between frames the turn checks for it and, when it arrives, closes the AG-UI
    stream; the generator's existing `finally: aclose()` cancels the pending ag-ui run task (the
    same early-stop that already ran on process teardown, gh #40), leaving the graph's
    session/thread and checkpointer **untouched**.
  - **It emits a distinct terminal frame.** A cancelled turn is `cancelled -> turn_end`, with **no**
    `complete` — mirroring the "there is no `complete` on a non-success terminal turn" contract, so a
    client never confuses a cancel with a clean turn or an error.
  - **The session survives, so the next turn keeps memory.** The process is not torn down; a
    subsequent `message` on the same `session_id` resumes with prior context intact (verified
    end-to-end: warm up a turn, cancel a long streaming turn, then a third turn still remembers the
    first).
  - **A `cancel` with nothing in flight is refused cleanly** — an `error` frame
    (`no turn in progress for session '…'`), consistent with how the `decision`/`message` guards
    reject un-actionable commands (cf. gh #33/#65), rather than acking or crashing (it used to be an
    `unknown command type: 'cancel'` error). This ships the sidecar half; the extension can now send
    `cancel` from `onCancellationRequested` instead of `disposeSidecar()`, so "stop" stops the turn
    without erasing the conversation.

### Fixed
- **A well-formed `decision` sent with no pending interrupt no longer drives a spurious turn on the
  raw stdio path (gh #65) — the non-empty sibling of gh #33.** gh #33 made a `decision` with an
  empty `decisions: []` error instead of ack + drive a turn, but it only closed the *shape* half:
  the guard checked that `decisions` is a non-empty list and stopped there. A perfectly well-formed
  `decisions: [{"type": "approve"}]` arriving on a thread that was **never interrupted** still
  slipped through and was ack'd + driven — a spurious empty-input turn that, depending on the agent,
  either reported a false `complete` (the client is told the decision was applied when nothing was
  resumed) or leaked a raw internal error (e.g. `IndexError` from a node reading `messages[-1]`).
  That is exactly the "there's no interrupt to resume, so it must error" invariant the gh #33 code
  comment *states* but did not enforce for the non-empty case. The raw `run()` loop now tracks
  pending-interrupt state **per `session_id`/thread**, off the frames it emits — the raw-protocol
  analogue of `_ReplSink.pending_interrupt` (gh #63): a turn that ends on an `interrupt` leaves that
  session PENDING, and the next turn on it (a resume that completes, or a fresh message) clears it.
  A `decision` for a session with nothing pending now emits `error`
  (`no interrupt pending for session '…'`) and drives no turn — no ack, no content, no false
  `complete`. The `#63` `--repl` decision layer already guarded this; the raw path now matches. The
  extension is unaffected (it only sends a `decision` in response to an interrupt), but a client
  hand-driving the documented protocol reaches it directly.
- **Docs: the interrupt->decision `--json` trace in the README and CHANGELOG now shows the two
  `complete` frames the runtime actually emits (gh #66).** The shipped trace read
  `ready -> ack message -> interrupt -> turn_end -> ack decision -> content -> turn_end` and claimed
  it was "identical to the hand-written raw-protocol transcript" — but the runtime emits a `complete`
  after **both** the `interrupt` turn and the resumed `content` turn, so the real sequence is
  `ready -> ack message -> interrupt -> complete -> turn_end -> ack decision -> content -> complete -> turn_end`
  (regenerated by running the round-trip against a real HITL agent on this branch, gh #61 lesson).
  The gh #58 docs had it right with `complete`; the gh #63 rewrite dropped it. Both traces are
  corrected, and the `## Sidecar protocol` note now spells out that an **interrupt** turn emits
  `complete` too (paused != produced-a-reply — detect the pause via the `interrupt` frame, not the
  absence of `complete`), alongside the new `cancelled` terminal shape.

## [0.5.18] - 2026-07-19

### Added
- **`--repl` can now ANSWER a human-in-the-loop interrupt, completing the `interrupt` ->
  `decision` round-trip from the CLI (gh #63).** This is the deferred **part 2** of gh #58 and
  it **supersedes the "intentionally still future work" note in 0.5.16 below** — that note was
  accurate when it shipped and is no longer true. 0.5.16 made the pause *visible* (a stderr
  notice, and exit `2` for one-shot `--message`), but you still could not *answer* it: the next
  `--repl` line started a **fresh `message` turn**, which — for the common approval agent — just
  re-interrupts, so an `approve` line looked accepted while the pending interrupt was never
  resumed. Completing the round-trip meant dropping to hand-written NDJSON over the raw stdio
  protocol with one process kept alive and matching `session_id`s: exactly the friction
  `--message`/`--repl` exist to remove, and the last sidecar capability with no CLI verification
  path. Now a turn that ends on an `interrupt` puts the session in **decision mode**, and the
  next line becomes a `{"type": "decision", ...}` command on the **same** `session_id` (hence the
  same LangGraph `thread_id`), so it lands on *that* thread's pending interrupt and the resumed
  reply streams through the same sink:

  ```console
  $ printf 'do it\napprove\n:quit\n' | langstage-vscode-sidecar --agent ./hitl.py:graph --repl
  interrupt: agent paused awaiting a decision
    action: confirm   allowed: reject | edit | respond | approve
    answer it here: `:decision <verb>` (or a bare `<verb>`) using a verb above
    payloads: reject [<text>] | edit <json> | respond <text>
  resumed with: {'decisions': [{'type': 'approve'}]}
  ```

  The design calls, all aimed at the failure mode that would be worse than the old honest
  limitation — silently treating a message as a decision, or a decision as a message:

  - **While an interrupt is pending, every line is an answer attempt** (`:quit` excepted, so
    there is always a way out). A line that isn't a valid decision is **refused on stderr and
    re-prompted with the interrupt left pending** — never silently downgraded to a `message`
    (the bug) and never swallowed. The note names what you typed, why it was refused, and the
    verbs this interrupt actually allows, so the next line still answers it.
  - **`:decision <verb> [payload]`** is the explicit form, in the same `:`-prefixed command
    namespace as `:quit`, and it is what the notice tells you to type. A **bare `<verb>`** also
    works, but *only* while an interrupt is pending — the one state where it is unambiguous;
    outside decision mode `approve` is ordinary chat text and still drives a normal turn, and a
    stray `:decision` is refused with "no interrupt is pending" rather than chatted at the agent.
  - **The accepted verbs come from the interrupt frame itself** (`allowed_decisions`), never a
    hard-coded list: an interrupt that advertises only `reject | approve` (the `allow_ignore` +
    `allow_accept` shape) refuses `edit` and never offers it in the notice. Payload grammar
    follows the canonical langchain HITL decisions — `approve`, `reject [<text>]`,
    `respond <text>`, `edit <json>` — where free text becomes `message` and a JSON object is
    merged in, so the full typed shapes (`edit {"edited_action": {...}}`) are reachable.
  - **`--json` composes unchanged and is the machine-readable proof.** The answer line now emits
    `ack decision` (not the old `ack message` + a second `interrupt`), so the trace reads
    `ready -> ack message -> interrupt -> complete -> turn_end -> ack decision -> content -> complete -> turn_end` —
    identical to the hand-written raw-protocol transcript. (Both turns emit `complete`: an
    interrupt turn is `interrupt -> complete -> turn_end`, paused but still `complete`. An earlier
    revision of this line dropped the two `complete` frames; corrected in 0.5.19, gh #66.) Refusals
    stay on stderr, so the NDJSON stream carries no frame for a rejected line.
  - **The interrupt notice now tells you what to type.** In `--repl` it prints the inline answer
    syntax; one-shot `--message` keeps the old "resume by sending a `decision` command" line,
    since that process exits at `turn_end` and genuinely cannot answer. Still ASCII-only, same
    cp1252 rule. At a TTY the prompt also changes to `decision> ` while a decision is pending.

### Changed
- **`--repl` exit codes are now a three-way signal, matching `--message` (gh #63).** `0` on a
  clean session — **including a turn that interrupted and WAS answered** — `1` if the agent could
  not start at all (e.g. a non-runnable spec), and **`2` if the session ends (EOF/`:quit`) with an
  interrupt still pending**, i.e. never answered. Under 0.5.16 `--repl` always exited `0` on an
  interrupt because it had no way to answer one, so the pause was purely informational; now that
  answering is a first-class REPL action, walking away from a pending interrupt is a real outcome
  and gets the same "paused awaiting a decision" code `--message` has carried since 0.5.16. This
  makes the whole round-trip scriptable in one line:
  `printf 'do it\napprove\n' | ... --repl; echo $?` -> `0` proves it completed, `2` proves it did not.

## [0.5.17] - 2026-07-18

### Fixed
- **The PyPI project page is no longer blank — the README ships with the package (gh #60).**
  `[project]` in `pyproject.toml` had no `readme` key, so hatchling never set a long
  description or `Description-Content-Type`, and <https://pypi.org/project/langstage-vscode/>
  rendered nothing: no install command, no Quickstart, no sidecar-protocol table. An adopter's
  natural first stop carried none of the 12 KB README sitting in the repo, making this the one
  LangStage stage whose docs never reached PyPI. Adding `readme = "README.md"` restores parity
  with every sibling stage. A packaging test now asserts the key is present and points at real
  content, so the omission cannot silently return.

  This also removes the trap described in #61: because PyPI carried no README, adopters were
  pushed to the repo `HEAD` README, which documented behavior newer than the latest *installable*
  release. With 0.5.17 published, the rendered PyPI docs and the shipped code match again.

## [0.5.16] - 2026-07-16

### Fixed
- **The CLI turn-drivers are now interrupt-aware: `--message` and `--repl` no longer render a
  turn that ends on a HITL `interrupt(...)` as a silent blank exit-0 (gh #58).** The family
  grew a verification flag for every question a user asks before wiring up chat — `--show-config`
  (what's resolved?), `--selfcheck` (is it healthy?), `--message` (what does it say once?),
  `--repl` (does it remember?) — but the **one documented sidecar capability with no CLI
  verification path** was the human-in-the-loop `interrupt` → `decision` round-trip, and it was
  precisely the one that broke worst: when an agent hit a LangGraph `interrupt(...)`, both
  `--message` and `--repl` printed **nothing** to stdout and stderr and exited **0** —
  indistinguishable from an empty reply or a silent no-op, even though the runtime *did* pause
  (the raw `interrupt` frame was there all along on the `--json` stream). Now an interrupt turn
  is **surfaced**: in human mode a concise notice goes to **stderr** (keeping stdout the clean
  reply channel, exactly like the `error` path) naming the pending action and the decisions the
  frame advertises — e.g. `interrupt: agent paused awaiting a decision` / `action: confirm
  allowed: reject | edit | respond | approve`; in `--json` mode the raw `interrupt` frame streams
  on stdout as before, so a consumer keys on `type == "interrupt"`. One-shot **`--message` also
  gains a distinct exit code: `2` when the turn ends on an interrupt** (vs `0` on a clean reply
  and `1` on an `error` frame), so the pause is scriptable/CI-gateable instead of a silent
  exit-0. The notice is ASCII-only so it survives a cp1252 console unmangled (the same rule the
  `--help` and `_write_safe` guards enforce), and both drivers reuse the shared streaming sink so
  the two can't drift. `--repl` surfaces the interrupt the same way but, like a per-turn `error`
  in a live session, keeps the interactive session alive (clean EOF/`:quit` still exits `0`).
  This makes the last unverifiable sidecar capability verifiable in ten seconds:
  `langstage-vscode-sidecar --agent ./hitl.py:graph --message "do it"; echo $?` now prints the
  pending action and exits `2`. **Note:** *answering* an interrupt inline in `--repl` (mapping
  the next input line to a `decision` on the live session — the issue's separate part 2) is
  intentionally still future work; today the next line starts a fresh turn. Drive the `decision`
  command over the raw stdio protocol to complete the round-trip.
  > **Superseded in 0.5.18 (gh #63):** the deferral above no longer holds. `--repl` answers an
  > interrupt inline via `:decision <verb>` (or a bare verb), and `--repl` exits `2` — not `0` —
  > when a session ends with an interrupt still unanswered. See the 0.5.18 entry.

## [0.5.15] - 2026-07-15

### Added
- **An interactive `--repl` mode: the multi-turn companion to one-shot `--message`, so you
  can verify conversational memory straight from the CLI (gh #56).** The two turn-driving
  flags were both strictly single-turn — `--selfcheck` drives one fixed internal ping, and
  `--message` drives exactly one turn against a fresh `session_id: "once"` and exits — so the
  one thing the README's longest note warns is subtle to get right (does turn 2 remember
  turn 1?) had **no supported way to validate short of hand-writing the NDJSON protocol** and
  keeping one process alive with matching `session_id`s. `langstage-vscode-sidecar --repl`
  (or `--agent ./my.py:graph --repl`) now reads one prompt per input line, drives a turn, and
  prints the reply, looping over **one long-lived session** (a single fixed `session_id` →
  one LangGraph `thread_id` in one persistent `run()` loop) until EOF (Ctrl-D) or a `:quit`
  line. Because the whole session shares one thread — the exact per-conversation shape the VS
  Code extension uses (gh #54) — a checkpointer-backed agent **remembers prior turns**, making
  the checkpointer footgun observable in ten seconds ("tell it your name, ask on the next
  line"): against a `MemorySaver`-backed graph, `--repl` reports a rising message count across
  turns where a fresh-process-per-call `--message` stays flat. It is a thin front-end over the
  existing machinery — each input line becomes a `message` command and EOF/`:quit` becomes
  `shutdown`, fed lazily to the same `run()` loop; the reply is rendered by a `_ReplSink` that
  reuses one-shot `--message`'s live `content` streaming, `error`-to-stderr routing, and
  cp1252-safe `_write_safe` writes, adding only a per-turn `turn_end` boundary. No new protocol
  and no new rendering. `--json` composes with it (raw `event_to_dict` frames instead of
  assembled text), same as `--message`; the `> ` prompt is drawn to stderr only at a real TTY
  so stdout stays the clean reply channel and piped/scripted input isn't polluted. Blank input
  lines re-prompt instead of driving an empty-content turn; `--repl` and `--message` are
  mutually exclusive. Exit is `0` on a clean EOF/`:quit` termination (a per-turn `error` is
  surfaced to stderr but doesn't fail the interactive session) and non-zero only when the agent
  can't start a turn at all (e.g. a non-runnable spec), mirroring `--message`. This closes the
  loop on the family's config/agent story: `--show-config` (what's resolved?), `--selfcheck`
  (is it healthy?), `--message` (what does it say once?), and now `--repl` (does it *remember*?).

## [0.5.14] - 2026-07-14

### Fixed
- **The VS Code extension now keeps one sidecar process alive per conversation, so the
  documented multi-turn "conversational memory" actually holds (gh #54).** The extension
  spawned a **brand-new sidecar process for every `@langstage` message and killed it after
  one turn** (`extension/src/extension.ts`: `spawn(...)` per message, `proc.kill()` in the
  `finally`). An **in-process** checkpointer — `MemorySaver`, the one the README's memory
  note points at with `graph.compile(checkpointer=...)`, and the one virtually every
  LangGraph/`deepagents` example uses — lives inside that process, so it was wiped between
  turns: the agent had amnesia on turn 2 even though it was compiled with a checkpointer and
  the extension sent the same `session_id: 'vscode'` every time. The extension now spawns the
  sidecar on the first message of a conversation and **reuses that same long-lived process**
  (same `session_id` → same LangGraph `thread_id`) for every following turn, so an in-process
  `MemorySaver` persists across turns in chat. The process is restarted on a config change
  (`langstage.pythonPath` / `langstage.agentSpec`) and when a new conversation begins (so a
  fresh chat starts with a clean thread), and is torn down on deactivate. As a bonus this also
  removes the per-turn cold start (interpreter boot + agent import + AG-UI build) the old
  spawn-per-message path paid on every message. A turn cancellation kills the process (the
  stdio protocol has no per-turn cancel command) and the next turn respawns a fresh one.
  Tests lock the underlying sidecar contract: a checkpointer-backed agent driven through one
  persistent `run()` loop remembers prior turns (turn 2 sees turn 1's history), while a fresh
  checkpointer per turn — the old spawn-per-message shape — forgets. The README memory note is
  updated to describe the extension's long-lived process instead of implying an in-process
  checkpointer "just works" in chat.

## [0.5.13] - 2026-07-12

### Changed
- **One-shot `--message` now streams its output frame-by-frame instead of buffering the
  whole turn (gh #50).** `_run_once` used to run the entire `run()` loop into an in-memory
  `StringIO`, drain the whole turn, and only then print the assembled reply (or, with
  `--json`, replay all the buffered frames) — so on a slow or token-streaming agent the
  terminal looked frozen for the full turn, then dumped everything at once, and
  `--message ... --json | jq` saw nothing until the end. It now writes to a small streaming
  sink handed to `run()` in place of the buffer: human mode types each `content` frame's text
  out live (no trailing newline until the turn ends), and `--json` forwards each
  `event_to_dict` frame the instant it's emitted (error frames included) — a genuine
  streaming NDJSON source. The flag's contract is unchanged: stdout stays the clean reply
  channel, `error` frames go to stderr in human mode, and the exit code is still `0` on a
  clean turn / non-zero on an `error` frame. The cp1252-safe reply handling from gh #51 is
  preserved (every write still routes through `_write_safe`).

## [0.5.12] - 2026-07-12

### Fixed
- **One-shot `--message` no longer crashes on a cp1252 stdout when the agent's reply
  contains a non-Latin-1 character (gh #51).** The `--message` human-mode path printed the
  assembled reply with a bare `print(reply)`, so on a cp1252 (strict) stdout — a Western-
  Windows console, and the pipe the VS Code extension spawns the sidecar on — any reply with
  a character outside cp1252 (a ✅/CJK/emoji an LLM emits routinely) died with an uncaught
  `UnicodeEncodeError` and a full traceback, losing the reply and exiting `1`. This is the
  same bug class already fixed for `--show-config` in gh #42, whose guard was never applied to
  the newer `--message` path (added in 0.5.11). Both raw-text stdout paths — plus the
  `--message` error-frame writes to stderr, which `PYTHONIOENCODING=cp1252` makes strict too —
  now route through one shared `_write_safe` helper that degrades unrepresentable characters
  to backslash escapes instead of crashing (full fidelity is preserved on a UTF-8 stream), so
  the two guards can't drift again.

## [0.5.11] - 2026-07-10

### Added
- **A one-shot `--message` / `--prompt` flag: drive a single turn and print the reply,
  without hand-crafting NDJSON (gh #48).** `--selfcheck` validates the runtime with a fixed
  internal ping and prints only an `OK:`/`FAIL:` verdict; the only way to see your agent's
  actual answer to a prompt of your choosing was to drive the stdio protocol by hand
  (`printf '{"type":"message",...}' '{"type":"shutdown"}' | python -m langstage_vscode ...`).
  `langstage-vscode-sidecar --agent ./my.py:graph --message "summarize the repo"` now loads
  the agent, drives one turn, prints the **assembled reply**, and exits `0` (clean) /
  non-zero (on an error frame) — no `shutdown` handshake. Pair with `--json` to emit the raw
  `event_to_dict` frames instead, for scripting. Honors the same config chain and
  `--workspace` as a normal run; internally it's the same `run()` loop `--selfcheck` uses.

## [0.5.10] - 2026-07-09

### Fixed
- **A spec that loads a non-runnable object crashed the sidecar with no `error` frame
  (gh #46).** When `--agent <spec>` loaded successfully but resolved to something that
  isn't a runnable `CompiledGraph` (a factory function, an uncompiled `StateGraph`, a bare
  value), the sidecar emitted `{"type": "ready"}` and then died with an uncaught
  `AttributeError` from deep inside `ag-ui` — never emitting the documented
  `{"type": "error", ...}` frame the extension keys off. The runtime path now applies the
  same runnable-graph guard `--selfcheck` already uses, before building the agent, and
  surfaces the identical actionable message (`... not a runnable graph (no `.stream`).
  Point the spec at the compiled graph attribute, e.g. `module:graph`.`). The check is
  factored into one helper shared by both paths so they can't drift, and the agent-build
  `except` was broadened so any build failure becomes an `error` frame instead of a crash.

## [0.5.9] - 2026-07-08

### Fixed
- **The interrupt card now names the real action instead of "an action" (gh #44).** The
  VS Code extension rendered the HITL approval card from `action_requests[0].tool`, but the
  sidecar emits the standard `HumanInterrupt` action request as `{"action": <tool>, "args":
  {...}}` (key `action`, never `tool`) — so the card always fell back to *"The agent wants
  to run **an action**"* and could never show e.g. `delete_file`. The extension now reads
  `.action` (falling back to `.tool`, then a generic label). The masking sidecar test that
  drove a fictional `{"tool": ...}` shape was switched to the real `HumanInterrupt` shape.

### Fixed
- **`--show-config` no longer crashes on a cp1252 stdout when a resolved value has a
  non-Latin-1 character (gh #42).** The VS Code extension spawns the sidecar over a cp1252
  pipe (and a Western-Windows console is cp1252 too), both with the `strict` error handler
  — so a resolved value containing a CJK/Cyrillic character (an agent spec, or a project
  path under a non-Latin-1 folder) made the bare `print(cfg.describe(...))` die with a raw
  `UnicodeEncodeError` and emit nothing. The protocol path was already ASCII-safe; the
  `--show-config` text path now degrades unrepresentable characters to escapes instead of
  crashing (full fidelity is preserved on a UTF-8 stdout).

### Fixed
- **The standard HumanInterrupt shape no longer crashes an interrupt turn, and no
  asyncio warning leaks to stderr (gh #40).** Driving the sidecar with the list of
  `HumanInterrupt` dicts that deepagents / langchain HITL actually emit
  (`[{"action_request": {...}, "config": {...}}, ...]`) used to yield
  `error: 'list' object has no attribute 'get'` instead of an interrupt frame. The root
  cause was in core's `on_interrupt` handler — fixed in **langstage-core 1.0.10** (now the
  minimum pin), which normalizes the HumanInterrupt list, our own keyed dict, and a plain
  dict. The sidecar now surfaces a real `interrupt` frame with `action_requests`
  populated and resumes.
- **(Defect 2, this repo)** `stream_events_sync` closed its event loop without draining
  the async generator, so an exception escaping mid-stream (or a consumer stopping early)
  left a pending task alive and asyncio logged *"Task was destroyed but it is pending!"*
  to stderr — bad for a stdio sidecar. It now `aclose()`s the generator and
  `shutdown_asyncgens()` before closing the loop.

## [0.5.6] - 2026-07-05

### Fixed
- **`--agui` no longer hard-crashes the sidecar (gh #38).** The 0.5.0 CHANGELOG
  promised the removed `--agui` flag would be *accepted-and-ignored for one release*
  so existing launch configs don't break — but the shim was never implemented, so
  passing `--agui` made `argparse` reject it (`unrecognized arguments`) and the
  sidecar exited **2 without ever emitting `ready`**. It is now accepted and silently
  ignored (hidden from `--help`), honoring the documented promise. The
  `LANGSTAGE_VSCODE_AGUI` env half already behaved.

## [0.5.5] - 2026-07-04

### Fixed
- **The sidecar now operates the agent from the workspace as its cwd (ADR 0006).**
  After resolving the agent spec, it `chdir`s into the resolved workspace, so a
  bring-your-own agent's raw relative file writes (`Path("out.txt").write_text(…)`)
  land in the workspace instead of the launch dir — matching the cli. The spec is
  resolved first, so a relative `-a ./x.py:graph` still resolves against the
  invocation cwd.

## [0.5.4] - 2026-07-04

### Fixed
- **The sidecar accepts `-a` as a short alias for `--agent` (dogfood).** The cli uses
  `-a`, so `python -m langstage_vscode -a my_agent.py:graph` used to fail with
  "unrecognized arguments: -a" — muscle memory from the cli examples broke on vscode.
  Both `-a` and `--agent` now work.

## [0.5.3] - 2026-07-04

### Fixed
- **A `decision` command with an empty `decisions: []` is now rejected with an
  `error` frame (gh #33).** The sidecar used to `ack` it and drive a full, spurious
  agent turn — with no interrupt to resume — instead of the promised `error` frame,
  inconsistent with the `message` path that rejects empty content. It now errors
  (`decision requires a non-empty 'decisions' list`) like the docs advertise.

## [0.5.2] - 2026-07-03

### Changed
- **Workspace root is now handed to the agent through the shared
  `core.apply_workspace()` (ADR 0005).** Replaces the two manual
  `os.environ["LANGSTAGE_WORKSPACE_ROOT"] = ...` blocks (the real run path and
  `--selfcheck`) with the one source of truth. Same behavior — the resolved
  workspace still reaches the agent via the canonical + legacy env vars (the gh #19
  fix is preserved) — plus it's now recorded as the active workspace for
  `core.workspace_root()` and the dir is ensured. No `chdir` (the sidecar loads a
  possibly-relative spec right after, which must resolve against the invocation
  cwd). Requires `langstage-core>=1.0.7`.

## [0.5.1] - 2026-07-03

### Fixed
- **README no longer claims `--demo` needs the `[demo]` extra (gh #30).** Since
  0.5.0 the base deps pull `langstage-core[agui]`, which brings `langgraph`, so
  the keyless echo stub runs on a bare `pip install langstage-vscode` — verified
  clean-room. Dropped the stale "needs the `[demo]` extra / base ships only the
  sidecar" notes from both README install blocks, and marked the `[demo]` extra
  a redundant no-op alias in `pyproject.toml` (kept so existing install commands
  still resolve). Also fixed a stale `langgraph_stream_parser.demo.stub` mention
  in that extra's comment (the module is `langstage_core.demo.stub`).

## [0.5.0] - 2026-07-02

### Changed
- **AG-UI is now the sidecar's only streaming path (ADR 0003).** The built-in
  `StreamParser` path is gone; every turn streams through `langstage-core`'s
  in-process AG-UI adapter, emitting the exact same `event_to_dict`-shaped frames
  the TS extension already renders — so the wire and the extension are unchanged.
  The `--agui` flag and `LANGSTAGE_VSCODE_AGUI` env are removed (they toggled a
  path that no longer exists); both are accepted-and-ignored for one release so
  existing launch configs don't break.
- **Repointed to `langstage-core` 1.0** (the rename of `langgraph-stream-parser`;
  ADR 0003). The AG-UI runtime (`ag-ui-langgraph[fastapi]` + uvicorn, via core's
  `[agui]` extra) moved into **base dependencies**: since AG-UI is the only path,
  a bare `pip install langstage-vscode` must be able to run a turn. The `[agui]`
  extra is now a redundant no-op alias, kept so existing install commands resolve.

### Removed
- `StreamParser`/`event_to_dict` imports, the `_run_turn` parser turn function,
  and the `--agui`/env branching in `run()` and `main()`. The command/event loop,
  frame vocabulary, `--demo`, `--selfcheck`, and `--show-config` are unchanged.

## [0.4.10] - 2026-07-01

### Changed
- **Internal dedupe (ADR 0002):** the `--agui` path's AG-UI→`event_to_dict`
  mapping now delegates to the core's `langgraph_stream_parser.agui.iter_event_frames`
  (0.6.16), shared with the web `SessionAdapter`, instead of carrying its own copy.
  Behavior is unchanged (same frames; tests still pass) — the mapping just has a
  single source of truth so rendering fixes land once. Core floor → `>=0.6.16`.

## [0.4.9] - 2026-07-01

### Added
- **Experimental `--agui` sidecar path (ADR 0002).** The sidecar can stream
  through the official in-process `ag-ui-langgraph` adapter instead of the
  built-in event parser, opt-in via `--agui` or `LANGSTAGE_VSCODE_AGUI=1`. It
  emits the **same `event_to_dict` JSON frames** (`content`/`tool_start`/
  `tool_end`/`interrupt`/`complete`/`error`), so the TS extension's dispatcher is
  **unchanged**. Text, tool calls/results, and interrupts (display + resume via
  the adapter's `forwarded_props.command.resume`) all reach frame parity with the
  default path. Requires the `agui` extra: `pip install "langstage-vscode[agui]"`.
  The default path is untouched. Third surface of the family's AG-UI migration
  (after `langstage-cli` and `langstage-jupyter`).

## [0.4.8] - 2026-06-29

### Added
- **`--selfcheck` (alias `--smoke`): preflight the spawned interpreter + agent
  spec before the first chat message.** Loads the configured agent (or the demo
  stub) and asserts it's a runnable graph — failing with a precise message that
  names the spec and what it actually loaded, instead of a cryptic first-message
  `'...' object has no attribute 'stream'` — then drives one real turn and exits
  0/non-zero. `--json` emits a machine-readable verdict for the extension to
  consume. (Found by the dogfood routine, gh #21.)

## [0.4.7] - 2026-06-28

### Fixed
- **The `--workspace` override never reached the agent.** The sidecar handed the
  workspace to the agent via `os.environ.setdefault`, a no-op when
  `LANGSTAGE_WORKSPACE_ROOT` was already exported — so `--workspace` was silently
  dropped (the agent read the stale env value) even though `--show-config`
  reported the override as winning. It now assigns the resolved value
  unconditionally. (Found by the dogfood routine, gh #19.)

## [0.4.6] - 2026-06-27

### Fixed
- **The legacy `deepagent_vscode` alias dropped the old package's public API.**
  The rename promised "existing imports keep working," but the alias re-exported
  only the `sidecar` submodule — so `from deepagent_vscode import main, run` and
  `deepagent_vscode.__version__` (all in the old package's `__all__`) raised
  `ImportError`/`AttributeError`. The alias now re-exports `main`, `run`, and
  `__version__` from `langstage_vscode` (with `__version__` deriving from
  installed metadata, per #9), so old programmatic consumers keep working through
  the transition window. (Found by the dogfood routine, gh #17.)

## [0.4.5] - 2026-06-25

### Fixed
- **`--show-config` advertised inert server/UI keys on the stdio sidecar.** It
  listed `host`, `port`, `debug`, and `title` (inherited from the shared
  `HostConfig`) with full `LANGSTAGE_*` / TOML source attribution — but this
  surface is a pure stdio sidecar that never opens a socket or renders a UI, so
  those four do nothing. `--show-config` now shows only the keys the sidecar
  honors (`agent_spec`, `workspace_root`), via core's new
  `describe(omit_keys=…)` (bumps the core floor to `>=0.6.11`). (Found by the
  dogfood routine, gh #14.)

## [0.4.4] - 2026-06-22

### Fixed
- **`--demo` was needlessly heavy and errored misleadingly on a base install.**
  The `[demo]` extra pulled the entire `deepagents` ML stack (~30 packages incl.
  `anthropic`/`google-genai`) just to obtain `langgraph` — but the demo agent is
  the keyless echo stub, which needs only `langgraph`. `[demo]` now pulls core's
  lightweight `langgraph-stream-parser[stub]` extra instead (verified: a clean
  `pip install "langstage-vscode[demo]"` installs `langgraph` with **no**
  `deepagents`, and the stub agent loads). And the base core floor is now
  `>=0.6.10`, so a base-install `--demo` (without the extra) gets core's honest
  "install the [stub] extra" error instead of the old false "every deep-agent
  surface already installs them" message. (Found by the dogfood routine.)

## [0.4.3] - 2026-06-21

### Fixed
- **`tool_end` reported `name="unknown"`** even though `tool_start` (same id)
  carried the tool name. Fixed upstream in `langgraph-stream-parser` 0.6.7; bumped
  the core pin to `>=0.6.7,<0.7` (base + `[agui]`) to deliver it.
- **`--help` em-dash mojibaked on a default Windows (cp1252) console.** Replaced
  the non-ASCII em-dash in the `--demo` help with ASCII so `--help` renders cleanly.

### Added
- **`--version`** flag on the sidecar (`langstage-vscode-sidecar --version`),
  mirroring `langstage-agui` — it previously errored with `unrecognized arguments`.

## [0.4.2] - 2026-06-20

### Fixed
- **Custom agents that return a finished `AIMessage` rendered an empty chat turn
  (gh #-dogfood).** The sidecar runs dual `stream_mode=["updates","messages"]`,
  where content used to come only from token streaming — so a `CompiledGraph`
  whose node returns a prebuilt `AIMessage` (rule-based / router / retrieval, or
  any non-token-streaming LLM call) produced no content frame. Modernized the
  `langgraph-stream-parser` pin from the stale `<0.5` to `>=0.6.4,<0.7`, which
  emits such content as a fallback. Verified end to end over NDJSON.

### Docs
- The protocol-section keyless `--demo` example now notes it needs the `[demo]`
  extra (`pip install "langstage-vscode[demo]"`); a base install ships only the
  sidecar, and `--demo`'s stub agent needs langgraph.

## [0.4.1] - 2026-06-19

### Fixed
- `langstage_vscode.__version__` was a hard-coded `"0.1.0"` and had drifted (the
  package was at 0.4.0). Since it's an exported public attribute (`__all__`), any
  consumer trusting it got the wrong answer. It now derives from the installed
  distribution metadata (`importlib.metadata.version`), so it always matches
  `pyproject.toml` and can't drift again. (gh #9)

### Docs
- Document that `session_id` ↔ `thread_id` multi-turn memory only works when the
  agent was compiled with a checkpointer; a plain `create_react_agent` is
  stateless across turns. (gh #9, adopter observation)

## [0.4.0] - 2026-06-14

Adopt AG-UI: widen the langgraph-stream-parser ceiling to <0.5 and add an [agui] extra so this surface's agent can be served over AG-UI via langstage-agui. Additive; no runtime changes.

## [0.3.0] - 2026-06-12

**deepagent-vscode is now `langstage-vscode`** — the VS Code stage of the LangStage family ("every stage for your LangGraph agent").

### Changed

- Distribution `deepagent-vscode` → **`langstage-vscode`**; module `deepagent_vscode` → **`langstage_vscode`**. A deprecated alias package keeps `import deepagent_vscode` and `python -m deepagent_vscode` working (with a `DeprecationWarning`); the `deepagent-vscode-sidecar` command remains as an alias of `langstage-vscode-sidecar`.
- Extension: chat participant is **`@langstage`** (`langstage.agent`); settings move to `langstage.agentSpec` / `langstage.pythonPath` — the old `deepagent.*` settings are still read as deprecated fallbacks.
- Canonical config vocabulary via langgraph-stream-parser 0.3: `LANGSTAGE_*` env vars, project `langstage.toml`, global `~/.langstage/config.toml`; full legacy vocabulary still resolves.
- Parser pinned `>=0.3,<0.4`.


## [0.2.0] - 2026-06-10

First PyPI release of the sidecar (`pip install deepagent-vscode`).

### Added

- **Family-standard config chain** — the sidecar resolves through the shared `HostConfig`: defaults < `deepagents.toml` (global + project) < `DEEPAGENT_*` env < CLI flags. A project `deepagents.toml` with `[agent] spec = "..."` now just works.
- **`--demo`** — run with the shared keyless echo agent (`langgraph_stream_parser.demo.stub:graph`); no API key needed.
- **`--show-config`** — print each resolved value with its source and the env var / TOML key that sets it.
- **Extension**: an empty `deepagent.agentSpec` setting no longer hard-errors — the extension spawns the sidecar without `--agent` (cwd anchored at the workspace) and lets the config chain resolve.
- README: *One agent, every surface* family table.

### Changed

- `langgraph-stream-parser` pinned `>=0.2.2,<0.3`.

## [0.1.0] - 2026-06-04

Initial version (GitHub only): stdio sidecar bridging LangGraph agents to the `@deepagent` VS Code chat participant, speaking the `langgraph-stream-parser` `event.to_dict()` wire vocabulary.
