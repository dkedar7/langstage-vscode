// The panel reducer's approval (M3) and conversation (M4) behavior: `npm test`.
import { test } from 'node:test';
import * as assert from 'node:assert/strict';
import type { Frame, HostToWebview, LogEntry } from '../../src/shared/panelProtocol';
import {
  InterruptItem,
  PanelState,
  initialState,
  interruptExpired,
  pendingCards,
  pendingInterrupt,
  reduce,
} from '../state/reducer';

const C = 'c1';

function restored(transcript: LogEntry[] = []): PanelState {
  return reduce(initialState, {
    v: 1,
    type: 'restore',
    conversations: [{ id: C, title: 't' }],
    activeId: C,
    transcripts: { [C]: transcript },
    turns: {},
    status: { phase: 'ready' },
  });
}

// What `--demo=tools` sends for "ask me" (recorded from the real sidecar).
const ASK: Frame = {
  type: 'interrupt',
  action_requests: [{ action: 'ask_user', args: { question: 'What should I call you?' } }],
  review_configs: [],
  allowed_decisions: ['respond', 'approve'],
};

const frameMsg = (frame: Frame): HostToWebview => ({ v: 1, type: 'frame', conversationId: C, frame });

function paused(): PanelState {
  let s = restored();
  s = reduce(s, { v: 1, type: 'user', conversationId: C, text: 'ask me', at: 1 });
  for (const f of [{ type: 'ack', ref: 'message' }, ASK, { type: 'complete', outcome: 'interrupted' }, { type: 'turn_end' }]) {
    s = reduce(s, frameMsg(f));
  }
  return s;
}

test('an interrupt makes the conversation pending, on that card', () => {
  const conv = paused().conversations[C];
  const card = conv.items.find((i) => i.kind === 'interrupt');
  assert.ok(card && conv.pending);
  assert.equal(conv.pending.key, card.key);
});

test('an accepted decision (ack) clears the pending interrupt and records the answer on its card', () => {
  let s = paused();
  s = reduce(s, { v: 1, type: 'decision', conversationId: C, decisions: [{ type: 'approve' }], at: 2 });
  assert.deepEqual(s.conversations[C].pending?.sent, [{ type: 'approve' }]);
  s = reduce(s, frameMsg({ type: 'ack', ref: 'decision' }));
  s = reduce(s, frameMsg({ type: 'content', content: 'Resumed.', message_id: 'm2' }));
  const conv = s.conversations[C];
  assert.equal(conv.pending, undefined);
  const item = conv.items.find((i) => i.kind === 'interrupt');
  assert.ok(item && item.kind === 'interrupt');
  assert.deepEqual(item.answer, [{ type: 'approve' }]);
  assert.equal(conv.items[conv.items.length - 1].kind, 'assistant');
});

test('a refused decision (error → turn_end, no ack) keeps the card live and shows why', () => {
  let s = paused();
  s = reduce(s, { v: 1, type: 'decision', conversationId: C, decisions: [{ type: 'reject' }], at: 2 });
  s = reduce(s, frameMsg({ type: 'error', error: "decision 'reject' is not allowed by the pending interrupt" }));
  s = reduce(s, frameMsg({ type: 'turn_end' }));
  let conv = s.conversations[C];
  assert.ok(conv.pending, 'still pending');
  assert.match(conv.pending.error ?? '', /not allowed/);
  assert.equal(conv.pending.sent, undefined);
  assert.ok(!conv.items.some((i) => i.kind === 'error'), 'shown on the card, not as a transcript error');
  // A valid answer afterwards clears the error and resolves it.
  s = reduce(s, { v: 1, type: 'decision', conversationId: C, decisions: [{ type: 'accept' }], at: 3 });
  assert.equal(s.conversations[C].pending?.error, undefined);
  s = reduce(s, frameMsg({ type: 'ack', ref: 'decision' }));
  conv = s.conversations[C];
  assert.equal(conv.pending, undefined);
});

test('a message refused while paused (gh #134) leaves the interrupt pending', () => {
  let s = paused();
  s = reduce(s, { v: 1, type: 'user', conversationId: C, text: 'hello', at: 2 });
  s = reduce(s, frameMsg({ type: 'error', error: "session 's1' is paused on a pending interrupt" }));
  s = reduce(s, frameMsg({ type: 'turn_end' }));
  assert.match(s.conversations[C].pending?.error ?? '', /paused/);
});

test('a decision stopped before it reached the sidecar is no longer "sending"', () => {
  let s = paused();
  s = reduce(s, { v: 1, type: 'decision', conversationId: C, decisions: [{ type: 'approve' }], at: 2 });
  s = reduce(s, frameMsg({ type: 'cancelled', source: 'panel' }));
  s = reduce(s, { v: 1, type: 'turn/ended', conversationId: C });
  assert.ok(s.conversations[C].pending);
  assert.equal(s.conversations[C].pending?.sent, undefined);
});

test('a host-side error while pending is a transcript error, not a refusal', () => {
  let s = paused();
  s = reduce(s, frameMsg({ type: 'error', error: 'sidecar exited mid-turn', source: 'panel' }));
  const conv = s.conversations[C];
  assert.equal(conv.items[conv.items.length - 1].kind, 'error');
  assert.equal(conv.pending?.error, undefined);
});

test('memory_reset expires the pending interrupt (in-memory checkpointer) and marks where memory stops', () => {
  let s = paused();
  s = reduce(s, frameMsg({ type: 'memory_reset', source: 'panel' }));
  const conv = s.conversations[C];
  assert.equal(pendingInterrupt(conv, false), undefined);
  const card = conv.items.find((i) => i.kind === 'interrupt');
  assert.ok(card && card.kind === 'interrupt' && interruptExpired(conv, card, false));
  assert.equal(conv.items[conv.items.length - 1].kind, 'memoryReset');
});

test('gh #211: with a durable checkpointer the request stays answerable after a restart', () => {
  let s = paused();
  s = reduce(s, frameMsg({ type: 'memory_reset', source: 'panel' }));
  let conv = s.conversations[C];
  const card = conv.items.find((i) => i.kind === 'interrupt');
  assert.ok(card && card.kind === 'interrupt');
  assert.equal(pendingInterrupt(conv, true)?.key, card.key);
  assert.equal(interruptExpired(conv, card, true), false);

  s = reduce(s, { v: 1, type: 'decision', conversationId: C, decisions: [{ type: 'approve' }], at: 2 });
  s = reduce(s, frameMsg({ type: 'ack', ref: 'decision' }));
  conv = s.conversations[C];
  assert.equal(conv.pending, undefined);
  const answered = conv.items.find((i) => i.kind === 'interrupt');
  assert.ok(answered && answered.kind === 'interrupt');
  assert.deepEqual(answered.answer, [{ type: 'approve' }]);
});

test("gh #211: a restarted request the new sidecar can't find expires, so a message can go", () => {
  let s = paused();
  s = reduce(s, frameMsg({ type: 'memory_reset', source: 'panel' }));
  s = reduce(s, { v: 1, type: 'decision', conversationId: C, decisions: [{ type: 'approve' }], at: 2 });
  s = reduce(s, frameMsg({ type: 'error', error: "no interrupt pending for session 'vscode-1'" }));
  s = reduce(s, frameMsg({ type: 'turn_end' }));
  const conv = s.conversations[C];
  assert.equal(pendingInterrupt(conv, true), undefined);
  const card = conv.items.find((i) => i.kind === 'interrupt');
  assert.ok(card && card.kind === 'interrupt' && card.expired);
});

test("gh #211: core's message_dropped says the message was not delivered", () => {
  let s = restored();
  s = reduce(s, { v: 1, type: 'user', conversationId: C, text: 'do not write a report', at: 1 });
  for (const f of [{ type: 'ack', ref: 'message' }, { ...ASK, message_dropped: true }, { type: 'turn_end' }]) {
    s = reduce(s, frameMsg(f));
  }
  const conv = s.conversations[C];
  const notice = conv.items.find((i) => i.kind === 'notice');
  assert.ok(notice && notice.kind === 'notice');
  assert.match(notice.text, /not delivered/);
  assert.ok(conv.pending, 'the request is live');
});

test('restore replays decisions: the answered card and the pending one come back the same', () => {
  const log: LogEntry[] = [
    { kind: 'user', text: 'ask me' },
    { kind: 'frame', frame: { type: 'ack', ref: 'message' } },
    { kind: 'frame', frame: ASK },
    { kind: 'frame', frame: { type: 'turn_end' } },
    { kind: 'decision', decisions: [{ type: 'respond', message: 'Kedar' }] },
    { kind: 'frame', frame: { type: 'ack', ref: 'decision' } },
    { kind: 'frame', frame: { type: 'content', content: 'Resumed.' } },
    { kind: 'frame', frame: { type: 'turn_end' } },
    { kind: 'user', text: 'ask me again' },
    { kind: 'frame', frame: { type: 'ack', ref: 'message' } },
    { kind: 'frame', frame: ASK },
    { kind: 'frame', frame: { type: 'turn_end' } },
  ];
  const conv = restored(log).conversations[C];
  const cards = conv.items.filter((i) => i.kind === 'interrupt');
  assert.equal(cards.length, 2);
  assert.ok(cards[0].kind === 'interrupt');
  assert.deepEqual(cards[0].answer, [{ type: 'respond', message: 'Kedar' }]);
  assert.equal(conv.pending?.key, cards[1].key);
});

test('restore orders conversations newest first and carries persistence and turn state', () => {
  const s = reduce(initialState, {
    v: 1,
    type: 'restore',
    conversations: [
      { id: 'a', title: 'A', updatedAt: 1 },
      { id: 'b', title: 'B', updatedAt: 3 },
      { id: 'c', title: 'C', updatedAt: 2 },
    ],
    activeId: 'a',
    transcripts: {},
    turns: { c: 'queued' },
    status: { phase: 'ready' },
    persistent: true,
  });
  assert.deepEqual(s.order, ['b', 'c', 'a']);
  assert.equal(s.persistent, true);
  assert.equal(s.conversations.c.turn, 'queued');
});

// ── several approvals pending together (parallel branches) ──────────────────────

const asks = (name: string, id: string): Frame => ({
  type: 'interrupt',
  interrupt_id: id,
  action_requests: [{ name, args: {} }],
  allowed_decisions: ['approve', 'reject'],
});

function pausedTwice(): PanelState {
  let s = restored();
  for (const f of [{ type: 'ack', ref: 'message' }, asks('send_email', 'i1'), asks('delete_file', 'i2'), { type: 'turn_end' }]) {
    s = reduce(s, frameMsg(f));
  }
  return s;
}

const cardsOf = (s: PanelState) =>
  s.conversations[C].items.filter((i): i is InterruptItem => i.kind === 'interrupt');

test('two approvals of one turn are both pending', () => {
  const s = pausedTwice();
  const p = pendingInterrupt(s.conversations[C]);
  assert.ok(p);
  assert.deepEqual(pendingCards(p).map((c) => c.frame.interrupt_id), ['i1', 'i2']);
  assert.deepEqual(pendingCards(p).map((c) => c.key), cardsOf(s).map((c) => c.key));
});

test('an accepted answer goes to the card it is for', () => {
  let s = pausedTwice();
  const decisions = { i1: [{ type: 'approve' }], i2: [{ type: 'reject', message: 'no' }] };
  s = reduce(s, { v: 1, type: 'decision', conversationId: C, decisions, at: 2 });
  s = reduce(s, frameMsg({ type: 'ack', ref: 'decision' }));
  assert.equal(s.conversations[C].pending, undefined);
  assert.deepEqual(cardsOf(s).map((c) => c.answer), [decisions.i1, decisions.i2]);
});

test('a restart expires both, or neither with a durable checkpointer', () => {
  const s = reduce(pausedTwice(), frameMsg({ type: 'memory_reset', source: 'panel' }));
  const conv = s.conversations[C];
  assert.deepEqual(cardsOf(s).map((c) => interruptExpired(conv, c, false)), [true, true]);
  assert.deepEqual(cardsOf(s).map((c) => interruptExpired(conv, c, true)), [false, false]);
});

test('the same request asked again, or one with no id, replaces the pending one', () => {
  let s = reduce(paused(), frameMsg(ASK));
  assert.equal(s.conversations[C].pending?.more, undefined);
  s = reduce(pausedTwice(), frameMsg(asks('send_email', 'i1')));
  assert.equal(pendingCards(s.conversations[C].pending!).length, 1);
});

test('a sidecar too old to take several answers says to update it', () => {
  let s = pausedTwice();
  s = reduce(s, { v: 1, type: 'decision', conversationId: C, decisions: { i1: [{ type: 'approve' }], i2: [{ type: 'approve' }] }, at: 2 });
  s = reduce(s, frameMsg({ type: 'error', error: "decision requires a non-empty 'decisions' list" }));
  assert.match(s.conversations[C].pending?.error ?? '', /pip install -U langstage-vscode/);
});

test('a progress update shows until something newer happens, and is never replayed', () => {
  let s = reduce(restored(), frameMsg({ type: 'progress', name: 'custom', data: {}, text: 'checked 3/30' }));
  assert.equal(s.conversations[C].progress, 'checked 3/30');
  s = reduce(s, frameMsg({ type: 'tool_start', id: 't', name: 'x', args: {} }));
  assert.equal(s.conversations[C].progress, 'checked 3/30');
  s = reduce(s, frameMsg({ type: 'content', content: 'done' }));
  assert.equal(s.conversations[C].progress, undefined);
});
