// The LangStage panel end to end, with no Copilot and no API key (build plan M5): the
// real webview bundle in Chromium, the real host logic, the real sidecar. Most tests run
// the keyless `--demo=tools` agent; reject / edit / Stop use test/fixtures/hitl_agent.py
// (the demo's interrupt allows only respond + approve, and its turns are too quick to
// stop).
import { expect, test, type Page } from '@playwright/test';
import { FIXTURE_AGENT, Relay } from '../harness/relay';

let relay: Relay | undefined;

test.afterEach(() => {
  relay?.close();
  relay = undefined;
});

async function openPanel(page: Page, agent: string, storeDir?: string): Promise<Relay> {
  relay = new Relay(page, { agent, storeDir });
  await relay.open();
  await expect(page.getByRole('status').filter({ hasText: 'Ready' })).toBeVisible({ timeout: 90_000 });
  return relay;
}

async function send(page: Page, text: string) {
  await page.getByLabel('Message').fill(text);
  await page.getByLabel('Message').press('Enter');
}

const card = (page: Page) => page.getByRole('group', { name: 'Approval request' }).last();
const lastReply = (page: Page) => page.locator('.ls-msg-assistant').last();
const idle = (page: Page) => expect(page.getByRole('button', { name: 'Send', exact: true })).toBeVisible();

test('streams a reply and pairs the tool card', async ({ page }) => {
  const r = await openPanel(page, 'demo');
  await expect(page.getByRole('status')).toContainText('demo agent (--demo=tools)');
  await send(page, 'please use a tool');
  const tool = page.locator('.ls-tool');
  await expect(tool.locator('.ls-tool-name')).toHaveText('demo_lookup');
  await expect(tool.getByLabel('succeeded')).toBeVisible();
  await expect(lastReply(page)).toContainText('The demo tool returned');
  await idle(page);
  // It streamed: many content frames reached the webview, joined into one block.
  expect(r.frames('content').length).toBeGreaterThan(5);
  await expect(page.locator('.ls-msg-assistant')).toHaveCount(1);
  // The card opens to its arguments, result and extraction.
  await tool.locator('.ls-tool-head').click();
  await expect(tool).toContainText('"query": "please use a tool"');
  await expect(tool).toContainText('Extracted · demo_fact');
});

test('gh #201/#202: every turn gets its own tool card, and cards keep their height once the transcript scrolls', async ({ page }) => {
  await openPanel(page, 'demo');
  // The demo gives every call the id demo_lookup_1, so each turn reuses the last turn's id.
  for (let i = 1; i <= 6; i++) {
    await send(page, `use a tool, turn ${i}`);
    await expect(page.locator('.ls-msg-assistant')).toHaveCount(i);
    await idle(page);
  }
  const tools = page.locator('.ls-tool');
  await expect(tools).toHaveCount(6);
  const overflows = await page
    .locator('.ls-transcript')
    .evaluate((e) => e.scrollHeight > e.clientHeight);
  expect(overflows, 'the transcript scrolls').toBe(true);
  const heights = await tools.evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().height)));
  for (const h of heights) expect(h, `card heights ${heights}`).toBeGreaterThan(20);
  // The first turn's card still shows the first turn's result.
  await tools.first().locator('.ls-tool-head').click();
  await expect(tools.first()).toContainText('turn 1');
  await expect(tools.first()).not.toContainText('turn 6');
});

test('reasoning streams into its own collapsed block', async ({ page }) => {
  await openPanel(page, 'demo');
  await send(page, 'think about it');
  await expect(lastReply(page)).toContainText('Done reasoning');
  const reasoning = page.locator('.ls-reasoning');
  await expect(reasoning).toHaveCount(1);
  await expect(reasoning.locator('.ls-reasoning-body')).toHaveCount(0);
  await reasoning.locator('.ls-reasoning-head').click();
  await expect(reasoning.locator('.ls-reasoning-body')).toContainText('step by step');
});

test('approval card: the allowed verbs only; Approve resumes the agent', async ({ page }) => {
  await openPanel(page, 'demo');
  await send(page, 'ask me');
  const c = card(page);
  await expect(c).toContainText('The agent is waiting for your decision');
  await expect(c).toContainText('ask_user');
  await expect(c).toContainText('What should I call you?');
  // --demo=tools allows respond + approve: no Reject or Edit button.
  await expect(c.getByRole('button')).toHaveText(['Approve', 'Respond…']);
  // While paused, the composer says so and won't send.
  await expect(page.getByText('Answer the request above to continue.')).toBeVisible();
  await page.getByLabel('Message').fill('hello?');
  await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeDisabled();

  await c.getByRole('button', { name: 'Approve' }).click();
  await expect(c).toContainText('Approved');
  await expect(lastReply(page)).toContainText('Resumed. Your decision was');
  await expect(c.getByRole('button')).toHaveCount(0);
  await expect(page.getByText('Answer the request above to continue.')).toHaveCount(0);
});

test('approval card: Respond answers in words', async ({ page }) => {
  await openPanel(page, 'demo');
  await send(page, 'ask me');
  const c = card(page);
  await c.getByRole('button', { name: 'Respond…' }).click();
  await c.getByLabel('Your response').fill('Call me Kedar');
  await c.getByRole('button', { name: 'Send response' }).click();
  await expect(c).toContainText('Responded: Call me Kedar');
  await expect(lastReply(page)).toContainText('Call me Kedar');
});

test('a refused decision keeps the card live and shows the sidecar error', async ({ page }) => {
  const r = await openPanel(page, 'demo');
  await send(page, 'ask me');
  const c = card(page);
  await expect(c.getByRole('button', { name: 'Approve' })).toBeVisible();
  // A decision the interrupt doesn't allow (the UI never offers it; a stale card or
  // another client could): the sidecar refuses it and the interrupt stays pending.
  r.toHost({ type: 'decide', conversationId: r.activeId(), decisions: [{ type: 'reject' }] });
  await expect(c).toContainText('The agent refused this answer');
  await expect(c).toContainText("decision 'reject' is not allowed");
  await c.getByRole('button', { name: 'Approve' }).click();
  await expect(lastReply(page)).toContainText('Resumed. Your decision was');
  await expect(c).not.toContainText('refused');
});

test('approval card: Reject with a reason', async ({ page }) => {
  await openPanel(page, FIXTURE_AGENT);
  await send(page, 'write a file');
  const c = card(page);
  await expect(c.getByRole('button')).toHaveText(['Approve', 'Edit…', 'Respond…', 'Reject…']);
  await c.getByRole('button', { name: 'Reject…' }).click();
  await c.getByLabel('Reason (optional)').fill('not in this folder');
  await c.getByRole('button', { name: 'Reject', exact: true }).click();
  await expect(c).toContainText('Rejected: not in this folder');
  await expect(lastReply(page)).toContainText('"message": "not in this folder", "type": "reject"');
});

test('approval card: Edit the arguments as JSON', async ({ page }) => {
  await openPanel(page, FIXTURE_AGENT);
  await send(page, 'write a file');
  const c = card(page);
  await c.getByRole('button', { name: 'Edit…' }).click();
  const editor = c.getByLabel('Arguments for write_file (JSON)');
  await expect(editor).toHaveValue(/"path": "notes.txt"/);
  await editor.fill('{"path": "edited.txt",');
  await c.getByRole('button', { name: 'Approve with edits' }).click();
  await expect(c.getByRole('alert')).toContainText('not valid JSON');
  await editor.fill('{"path": "edited.txt", "content": "changed"}');
  await c.getByRole('button', { name: 'Approve with edits' }).click();
  await expect(c).toContainText('Approved with edited arguments');
  await expect(lastReply(page)).toContainText('"args": {"content": "changed", "path": "edited.txt"}');
  await expect(lastReply(page)).toContainText('"type": "edit"');
});

test('each action of one approval gets its own answer (gh #186)', async ({ page }) => {
  await openPanel(page, FIXTURE_AGENT);
  await send(page, 'two actions');
  const c = card(page);
  const del = c.getByRole('group', { name: /delete_file/ });
  const note = c.getByRole('group', { name: /send_note/ });
  // Each action offers its own verbs, not the union of both.
  await expect(del.getByRole('button')).toHaveText(['Approve', 'Reject…']);
  await expect(note.getByRole('button')).toHaveText(['Approve', 'Edit…', 'Reject…']);
  await expect(c.getByRole('button', { name: 'Approve all' })).toBeVisible();

  await del.getByRole('button', { name: 'Approve' }).click();
  await expect(c).toContainText('1 of 2 answered. They are sent together after the last one.');
  await expect(c.getByRole('button', { name: 'Approve all' })).toHaveCount(0);
  await del.getByRole('button', { name: 'Change' }).click();
  await del.getByRole('button', { name: 'Reject…' }).click();
  await del.getByRole('textbox').fill('keep it');
  await del.getByRole('button', { name: 'Reject', exact: true }).click();
  await note.getByRole('button', { name: 'Edit…' }).click();
  await note.getByRole('textbox').fill('{"text": "hello"}');
  await note.getByRole('button', { name: 'Approve with edits' }).click();

  await expect(lastReply(page)).toContainText(
    '[{"message": "keep it", "type": "reject"}, {"edited_action": {"args": {"text": "hello"}, "name": "send_note"}, "type": "edit"}]',
  );
  await expect(c).toContainText('delete_file: Rejected: keep it · send_note: Approved with edited arguments');
});

test('Approve all answers every action at once (gh #186)', async ({ page }) => {
  await openPanel(page, FIXTURE_AGENT);
  await send(page, 'two actions');
  await card(page).getByRole('button', { name: 'Approve all' }).click();
  await expect(lastReply(page)).toContainText('[{"type": "approve"}, {"type": "approve"}]');
  await expect(card(page)).toContainText('Approved');
});

test('two approvals of parallel branches each get their own answer', async ({ page }) => {
  await openPanel(page, FIXTURE_AGENT);
  await send(page, 'two approvals');
  const cards = page.getByRole('group', { name: /^Approval request/ });
  await expect(cards).toHaveCount(2);
  await idle(page);
  const email = cards.filter({ hasText: 'send_email' });
  const note = cards.filter({ hasText: 'post_note' });
  await email.getByRole('button', { name: 'Approve' }).click();
  await expect(email).toContainText('It is sent once every request has an answer.');
  // Nothing went out yet, and the answer can still be changed.
  await email.getByRole('button', { name: 'Change' }).click();
  await email.getByRole('button', { name: 'Approve' }).click();
  await note.getByRole('button', { name: 'Reject…' }).click();
  await note.getByRole('button', { name: 'Reject', exact: true }).click();
  await expect(page.locator('.ls-transcript')).toContainText('send_email: approve');
  await expect(page.locator('.ls-transcript')).toContainText('post_note: reject');
  await expect(email).toContainText('Approved');
  await expect(note).toContainText('Rejected');
});

test("the agent's progress updates show while it works, and go when it replies", async ({ page }) => {
  await openPanel(page, FIXTURE_AGENT);
  await send(page, 'report progress');
  const progress = page.locator('.ls-progress');
  await expect(progress).toHaveText(/checked [2-5]\/6 packages/);
  await expect(lastReply(page)).toContainText('All packages checked.');
  await expect(progress).toHaveCount(0);
});

test('a call approved with edits shows what ran, also after a reload (gh #213)', async ({ page }) => {
  const r = await openPanel(page, FIXTURE_AGENT);
  await send(page, 'delete a file');
  const c = card(page);
  await c.getByRole('button', { name: 'Edit…' }).click();
  await c.getByRole('textbox').fill('{"path": "old.log"}');
  await c.getByRole('button', { name: 'Approve with edits' }).click();
  await expect(lastReply(page)).toContainText('Done deleting.');
  const tool = page.locator('.ls-tool', { hasText: 'delete_file' }).filter({ has: page.locator('.ls-tool-head') });
  await expect(tool).toHaveCount(1);
  await expect(tool).toContainText('old.log');
  await expect(tool).not.toContainText('prod.db');
  await r.reload();
  await expect(tool).toContainText('old.log');
  await expect(tool).not.toContainText('prod.db');
});

test('Stop cancels mid-turn and the conversation carries on', async ({ page }) => {
  const r = await openPanel(page, FIXTURE_AGENT);
  await send(page, 'count slowly');
  await expect(lastReply(page)).toContainText('3');
  await page.getByRole('button', { name: 'Stop' }).click();
  await expect(page.locator('.ls-notice', { hasText: 'Stopped.' })).toBeVisible();
  await idle(page);
  expect(r.frames('cancelled').length).toBe(1);
  await expect(lastReply(page)).not.toContainText('60');
  await send(page, 'still there?');
  await expect(lastReply(page)).toContainText('You said: still there?');
});

test('a second conversation queues behind a running turn; Stop in one leaves the other', async ({ page }) => {
  await openPanel(page, FIXTURE_AGENT);
  await send(page, 'count slowly');
  await expect(lastReply(page)).toContainText('2');
  await page.getByRole('button', { name: 'New conversation' }).click();
  await expect(page.locator('.ls-msg')).toHaveCount(0);
  await send(page, 'hello from B');
  await expect(page.getByText('Queued behind another turn…')).toBeVisible();

  // The list shows both: B queued, A running.
  await page.getByRole('button', { name: 'Conversations' }).click();
  const list = page.getByRole('list', { name: 'Conversation list' });
  await expect(list.getByRole('listitem')).toHaveCount(2);
  await expect(list.getByRole('listitem').first()).toContainText('hello from B');
  await expect(list.getByRole('listitem').first()).toContainText('queued');
  // Back to A and stop it: B then runs.
  await list.getByRole('button', { name: 'count slowly', exact: true }).click();
  await expect(page.locator('.ls-msg-user .ls-msg-body')).toHaveText(['count slowly']);
  await page.getByRole('button', { name: 'Stop' }).click();
  await expect(page.locator('.ls-notice', { hasText: 'Stopped.' })).toBeVisible();
  await page.getByRole('button', { name: 'Conversations' }).click();
  await list.getByRole('button', { name: 'hello from B', exact: true }).click();
  await expect(lastReply(page)).toContainText('You said: hello from B');
});

test('conversations: rename and delete', async ({ page }) => {
  await openPanel(page, 'demo');
  // Wait for the reply, not just the Send button: Send is also visible in the moment
  // after a send, before the host's `turn/queued` arrives. The New conversation click
  // then raced the first turn, and 'second chat' was typed into the first (busy)
  // conversation, which ignores Enter.
  await send(page, 'first chat');
  await expect(lastReply(page)).toContainText('You said: first chat');
  await idle(page);
  await page.getByRole('button', { name: 'New conversation' }).click();
  // The host answers with a `restore` that makes the new conversation active.
  await expect(page.getByRole('button', { name: 'Conversations', exact: true })).toContainText('New conversation');
  await send(page, 'second chat');
  await expect(lastReply(page)).toContainText('You said: second chat');
  await idle(page);
  await page.getByRole('button', { name: 'Conversations', exact: true }).click();
  const list = page.getByRole('list', { name: 'Conversation list' });
  await list.getByRole('button', { name: 'Rename first chat' }).click();
  await list.getByLabel('Conversation title').fill('Renamed');
  await list.getByLabel('Conversation title').press('Enter');
  await expect(list.getByRole('button', { name: 'Renamed', exact: true })).toBeVisible();
  await list.getByRole('button', { name: 'Delete second chat' }).click();
  await list.getByRole('button', { name: 'Delete', exact: true }).click();
  await expect(list.getByRole('listitem')).toHaveCount(1);
  await expect(page.locator('.ls-msg-user')).toContainText('first chat');
});

test('restore after a reload: the transcript comes back, flagged as not in agent memory', async ({ page }) => {
  const r = await openPanel(page, 'demo');
  await send(page, 'please use a tool');
  await expect(lastReply(page)).toContainText('The demo tool returned');
  await idle(page);
  await r.reload();
  await expect(page.getByRole('button', { name: 'Conversations' })).toContainText('please use a tool');
  await expect(page.locator('.ls-msg-user')).toContainText('please use a tool');
  await expect(page.locator('.ls-tool-name')).toHaveText('demo_lookup');
  await expect(lastReply(page)).toContainText('The demo tool returned');
  await expect(page.getByRole('note')).toContainText('The agent may not remember the conversation above');
  await expect(page.getByRole('status').filter({ hasText: 'Ready' })).toBeVisible({ timeout: 60_000 });
  // gh #152: the new sidecar's `ready` names its checkpointer. The demo runs on the
  // in-memory one core attaches, so the note stays after it is known.
  const status = [...r.posted].reverse().find((m) => m.type === 'status') as
    | { status: Record<string, unknown> }
    | undefined;
  expect(status?.status.checkpointer).toEqual({ kind: 'InMemorySaver', durable: false });
  await expect(page.getByRole('note')).toContainText('The agent may not remember the conversation above');
  // What the host posts for an agent with a durable checkpointer (e.g. SqliteSaver): the
  // note goes, since that agent still has the conversation.
  await page.evaluate((m) => window.postMessage(m, '*'), {
    v: 1,
    type: 'status',
    status: { ...status?.status, checkpointer: { kind: 'SqliteSaver', durable: true } },
  });
  await expect(page.getByRole('note')).toHaveCount(0);
  await expect(page.locator('.ls-msg-user')).toContainText('please use a tool');
  // The restored conversation keeps working.
  await send(page, 'think about it');
  await expect(lastReply(page)).toContainText('Done reasoning');
});

test('a pending interrupt does not survive a reload: its card expires', async ({ page }) => {
  const r = await openPanel(page, 'demo');
  await send(page, 'ask me');
  await expect(card(page).getByRole('button', { name: 'Approve' })).toBeVisible();
  await r.reload();
  await expect(card(page)).toContainText('No longer pending');
  await expect(card(page).getByRole('button')).toHaveCount(0);
  await expect(page.getByText('Answer the request above to continue.')).toHaveCount(0);
});

test('no agent configured: the status offers the demo', async ({ page }) => {
  relay = new Relay(page, { agent: 'none' });
  await relay.open();
  await expect(page.getByRole('alert')).toContainText('No agent configured');
  await page.getByRole('button', { name: 'Try the demo' }).click();
  await expect(page.getByRole('status')).toContainText('Ready · demo agent');
});

test('a bad agent spec shows the startup error verbatim', async ({ page }) => {
  relay = new Relay(page, { agent: 'does_not_exist.py:graph' });
  await relay.open();
  await expect(page.getByRole('alert')).toContainText('The agent failed to start');
  await expect(page.getByRole('alert')).toContainText('does_not_exist.py');
});

// gh #178: which Python runs the sidecar. The setting takes ${workspaceFolder} and friends,
// an unset one finds the workspace's venv, and the status line says which was chosen.
test('gh #178: with nothing set, the workspace .venv runs the agent and the status says so', async ({ page }) => {
  relay = new Relay(page, { agent: 'demo', workspaceVenv: true });
  await relay.open();
  const ready = page.getByRole('status').filter({ hasText: 'Ready' });
  await expect(ready).toBeVisible({ timeout: 90_000 });
  await expect(ready).toContainText('Python: .venv (auto-detected)');
  const status = [...relay.posted].reverse().find((m) => m.type === 'status') as
    | { status: { python?: { path: string; how?: string } } }
    | undefined;
  expect(status?.status.python).toEqual({ path: relay.venvPython, how: '.venv (auto-detected)' });
  expect(relay.venvPython?.startsWith(relay.workspace)).toBe(true);
  // The tooltip carries the full path.
  await expect(ready).toHaveAttribute('title', new RegExp('Python: .*\\.venv.*\\(\\.venv \\(auto-detected\\)\\)'));
  // That interpreter really serves turns.
  await send(page, 'please use a tool');
  await expect(lastReply(page)).toContainText('The demo tool returned');
});

test('gh #178: ${workspaceFolder}/.venv in langstage.pythonPath is the venv interpreter on any OS', async ({ page }) => {
  relay = new Relay(page, { agent: 'demo', workspaceVenv: true, pythonPath: '${workspaceFolder}/.venv' });
  await relay.open();
  const ready = page.getByRole('status').filter({ hasText: 'Ready' });
  await expect(ready).toBeVisible({ timeout: 90_000 });
  await expect(ready).toContainText('Python: langstage.pythonPath');
  const status = [...relay.posted].reverse().find((m) => m.type === 'status') as
    | { status: { python?: { path: string; how?: string } } }
    | undefined;
  expect(status?.status.python).toEqual({ path: relay.venvPython, how: 'langstage.pythonPath' });
});

test('gh #178: an unknown variable is refused by name, and nothing is started', async ({ page }) => {
  relay = new Relay(page, { agent: 'demo', pythonPath: '${workspaceRoot}/.venv/bin/python' });
  await relay.open();
  const alert = page.getByRole('alert');
  await expect(alert).toContainText('The agent failed to start');
  await expect(alert).toContainText("langstage.pythonPath uses ${workspaceRoot}, which isn't supported here");
  await expect(alert).toContainText('${workspaceFolder}');
  expect(relay.frames()).toEqual([]);
});

test('gh #178: a missing interpreter says which one and where it came from', async ({ page }) => {
  relay = new Relay(page, { agent: 'demo', pythonPath: '${workspaceFolder}/no-such-venv/python' });
  await relay.open();
  const alert = page.getByRole('alert');
  await expect(alert).toContainText('Python interpreter not found:');
  await expect(alert).toContainText('no-such-venv');
  await expect(alert).toContainText('(from langstage.pythonPath)');
  await expect(alert).toContainText('leave it empty to use the workspace');
  await expect(alert.getByRole('button', { name: 'Open settings' })).toBeVisible();
});
