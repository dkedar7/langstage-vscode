# Changelog

Changes to the LangStage VS Code extension. The Python sidecar (`langstage-vscode` on
PyPI) is released separately; its changes, and this history in full, are in the
[repository CHANGELOG](https://github.com/dkedar7/langstage-vscode/blob/main/CHANGELOG.md).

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

## [0.6.14] - 2026-12-28

### Added
- **Answer each action on its own** (gh #186). When one approval asks about several actions
  (parallel tool calls), the panel gives each its own buttons, so you can approve one and
  reject another. Each action offers only what it allows; before, the card showed the verbs
  of all of them together, and some were refused. The answers go together after the last one
  and can be changed until then. **Approve all** and **Reject all** still answer in one click.
  `@langstage` gives every action the same answer.

## [0.6.13] - 2026-12-28

Needs sidecar 0.5.55 (`pip install -U langstage-vscode`) for both of these.

### Fixed
- **Two approvals pending at once can be answered.** When parallel branches each paused for
  an approval, only the last card was live, and its answer was refused. Each card now takes
  its own answer, and they are sent together after the last one; you can change an answer
  until then. `@langstage` gives them all the same answer.

### Added
- **Progress updates.** What your agent reports with LangGraph's `get_stream_writer()` or
  `dispatch_custom_event` shows while it works, in place of "Working…".

## [0.6.12] - 2026-12-27

### Fixed
- **A call approved with edits shows the arguments that ran** (gh #213). The tool card kept
  the original arguments, in its header and under ARGUMENTS, next to the edited call's
  result and a green check, also after a reload. It now takes the call as the resumed
  turn announces it: the edited arguments, and the tool's name if that was edited too.

## [0.6.11] - 2026-12-26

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

## [0.6.10] - 2026-12-25

### Docs
- **The README's agent example runs as written, and says where the API key comes from**
  (gh #208). The only example was `create_deep_agent(...)`, which needs a package the
  install doesn't include and fails on the literal `...`. Both READMEs now show a keyless
  graph that runs on the base install, a real-model one with its `pip install` line, and
  that the editor's environment (not your terminal's) reaches the agent: call
  `load_dotenv()` in the agent file or start the editor from a shell that has the key.

## [0.6.9] - 2026-12-24

Needs no new sidecar.

### Fixed
- **Tool cards keep their height once the conversation scrolls** (gh #201). When the
  transcript grew taller than the panel, every tool card collapsed to a 2px line (only its
  borders), and an opened card stayed that way.
- **A later turn that reuses a tool call id gets its own card** (gh #202). The keyless demo
  names every call `demo_lookup_1`, so the second "use a tool" showed no card and wrote its
  result into the first turn's card, beside the first turn's arguments. Tool cards are now
  matched within the current turn only (as the web UI does since langstage 0.13.69); a call
  resumed after an approval still completes its own card.

## [0.6.8] - 2026-12-16

Needs no new sidecar.

### Fixed
- **`langstage.agentSpec` takes the same variables as `langstage.pythonPath`** (gh #199).
  `"${workspaceFolder}/backend/agent.py:graph"` was passed to the sidecar literally and
  failed as `Agent file not found: <ws>/${workspaceFolder}/...`, so a team couldn't commit
  both settings the same way. `${workspaceFolder}`, `${workspaceFolder:<name>}` (an agent
  in another folder of a multi-root workspace), `${userHome}`, `${env:<NAME>}` and a
  leading `~` now expand; the `:attr` part is kept. An unknown variable or folder name is
  refused by name before anything starts.

## [0.6.7] - 2026-11-15

Needs no new sidecar.

### Added
- **`langstage.pythonPath` can be committed for a team.** It now accepts
  `${workspaceFolder}`, `${workspaceFolder:<name>}`, `${userHome}`, `${env:<NAME>}` and a
  leading `~`, and a relative path is resolved against the workspace folder on every OS.
  A venv's folder stands for its interpreter, so `"${workspaceFolder}/.venv"` works on
  Windows, macOS and Linux alike. An absolute path or a bare command (`python3`) behaves
  as before.
- **The workspace's venv is found on its own.** With `langstage.pythonPath` unset, the
  extension uses the workspace folder's `.venv` (then `venv`) when it has an interpreter,
  and only then `python` on `PATH`. Before, an unset setting always meant the `python` on
  VS Code's own `PATH`, which is rarely the project's.
- **The status line says which Python runs your agent**, and why: `.venv (auto-detected)`,
  `langstage.pythonPath`, or `python on PATH`. Hover for the full path.

### Changed
- An unknown `${...}` in `langstage.pythonPath` is refused by name, and an interpreter
  that doesn't exist is reported as "Python interpreter not found", with the path and
  where it came from. Both used to end as `spawn ... ENOENT`.
- `LANGSTAGE_PYTHON` in the editor's environment is read when the setting is empty,
  before the workspace venv.

## [0.6.6] - 2026-10-19

Needs no new sidecar.

### Fixed
- The old `deepagent.pythonPath` setting works again, as documented. The default for
  `langstage.pythonPath` (`python`) always won over it, so the sidecar ran under the
  `python` on PATH instead of the interpreter you'd set.

## [0.6.5] - 2026-10-14

Needs no new sidecar.

### Fixed
- A tool card no longer spins forever when its turn ends first. After Stop it shows
  "Stopped before it finished."; after a failed turn it fails with the turn's error.
  Reloading the window shows the same.
- A `[workspace] root` in `langstage.toml`, or a `LANGSTAGE_WORKSPACE_ROOT` in VS Code's
  environment, is now honored. The workspace folder is the default, as with
  `--selfcheck` and `--message`.

## [0.6.4] - 2026-10-11

### Fixed
- An approved tool call no longer leaves a spinning card behind: the resumed call is
  shown on the card it started on, and its result completes it.
- Use it with langstage-vscode 0.5.37 or later (`pip install -U langstage-vscode`): an
  approved turn no longer repeats what it said before the pause, and long tasks no
  longer stop after 25 steps.

## [0.6.3] - 2026-10-11

Needs no new sidecar.

### Fixed
- **The store page has a README** (gh #160). The extension package shipped no README or
  CHANGELOG, so its Marketplace, Open VSX and Extensions-view Details pages were blank,
  and nothing there said the extension needs the Python sidecar. The Details page now
  covers the two-part install (`pip install langstage-vscode`, then
  `langstage.pythonPath`), **Try the demo**, `langstage.agentSpec`, the settings and
  commands, with links to the docs.
- **A missing sidecar names the fix** (gh #160). When `langstage.pythonPath`'s interpreter
  doesn't have langstage-vscode, the panel used to show
  `sidecar exited before it was ready: ... No module named langstage_vscode`. It now says
  that the langstage-vscode package isn't installed in that interpreter, gives the
  `<python> -m pip install langstage-vscode` command for it, and adds a
  **Copy install command** button. `@langstage` shows the same message.

## [0.6.2] - 2026-09-30

Expects langstage-vscode 0.5.35 or newer, and warns about an older one.

### Added
- **The extension checks which sidecar it started** (gh #89), from the version, protocol
  and capabilities in the sidecar's `ready` frame:
  - A sidecar with a newer protocol than the extension supports is refused, with a message
    to update the extension.
  - A sidecar older than 0.5.35, or one that doesn't report its version, still runs, but a
    warning names the interpreter and its version and offers a **Copy command** button for
    `<python> -m pip install -U langstage-vscode`. It shows once per interpreter.
  - **Stop** sends `cancel` only to a sidecar that supports it. Otherwise it ends the turn
    in the extension and stops that sidecar process.

## [0.6.1] - 2026-09-30

### Changed
- **The "may not remember" note shows only when memory was lost** (gh #152). After a
  reload or a sidecar restart, the panel marks a restored conversation with *"The agent may
  not remember the conversation above"*. With a durable checkpointer (`SqliteSaver`,
  `PostgresSaver`, ...) the agent still has the conversation, so the note is no longer
  shown (needs sidecar 0.5.34 or later).

## [0.6.0] - 2026-09-26

The LangStage panel answers approvals, keeps several conversations and remembers them
across a window reload.

### Added
- **Approval cards.** A human-in-the-loop interrupt shows each requested action with its
  arguments, and one button per decision it allows: **Approve**, **Reject** with an
  optional reason, **Respond** with text, **Edit** with a JSON editor (checked before
  sending), and a button for any custom verb. If the sidecar refuses an answer, the card
  stays live and shows why. While a conversation is paused, the message box asks you to
  answer the request first.
- **Conversations.** The conversation list in the panel's header creates, switches,
  renames and deletes conversations. Each has its own session, so the agent's memory is
  never shared between them. A message sent while another conversation is streaming is
  queued and runs next.
- **Saved transcripts.** Conversations are saved per workspace, on this machine, and
  restored after a reload. When the agent process was replaced, the transcript says the
  agent may not remember it.

### Changed
- **New conversation** keeps the previous conversations.

## [0.5.0] - 2026-09-26

### Added
- **The LangStage panel (preview).** The extension's own chat view in the activity bar,
  which works with or without Copilot, in VS Code, Cursor, VSCodium, Windsurf and
  code-server
  ([ADR 0001](https://github.com/dkedar7/langstage-vscode/blob/main/docs/adr/0001-standalone-panel.md)).
  - Streamed markdown replies, tool-call cards, collapsed reasoning, and a live **Tasks**
    checklist.
  - **Stop** cancels the turn and keeps the conversation's memory.
  - A status line for the sidecar (starting, ready, failed with its startup error, or
    stopped), with **Open settings** and **Try the demo** when no agent is configured.
  - Links in agent output open only after you confirm them, and raw HTML is never
    rendered.
  - Commands: **Open the LangStage panel**, **New conversation**, **Restart the agent**.

### Changed
- The `@langstage` chat participant is registered only where the editor has a chat view,
  so the extension activates in Cursor, VSCodium and code-server.
- The extension is disabled in untrusted (Restricted Mode) workspaces, since running the
  agent executes workspace code.

## [0.4.0] - 2026-09-25

### Added
- **Answer an interrupt from the chat.** `@langstage` shows each requested action and a
  button per allowed decision (**Approve**, **Reject**, **Respond…**, **Edit…**), backed
  by the `/approve`, `/reject`, `/respond` and `/edit` commands.
- An installable `.vsix`, built by `npm run package` and by CI.

## [0.3.1] - 2026-07-23

### Fixed
- **Stop keeps the conversation's memory** (gh #69). Stop in the chat used to kill the
  sidecar, which erased the conversation's memory. It now cancels just the turn.

Earlier versions are in the
[repository CHANGELOG](https://github.com/dkedar7/langstage-vscode/blob/main/CHANGELOG.md).
