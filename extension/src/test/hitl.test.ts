// Unit tests for the chat panel's HITL logic (no VS Code needed): `npm test`.
import { test } from 'node:test';
import * as assert from 'node:assert/strict';
import {
  buildAnswer,
  buildDecisions,
  buttonQuery,
  buttonTitle,
  canonicalVerb,
  isDecisionCommand,
  pendingFromFrame,
  pendingFromFrames,
  pendingFromMetadata,
  summarizeActions,
} from '../hitl';

const middlewareFrame = {
  type: 'interrupt',
  action_requests: [{ name: 'delete_file', args: { path: 'x.txt' }, description: 'Delete x.txt?' }],
  allowed_decisions: ['reject', 'respond', 'approve'],
};

test('pending interrupt comes from the frame and survives result metadata', () => {
  const pending = pendingFromFrame(middlewareFrame);
  assert.deepEqual(pending, { allowed: ['reject', 'respond', 'approve'], actionCount: 1 });
  // ChatResult metadata is JSON round-tripped by VS Code.
  assert.deepEqual(pendingFromMetadata(JSON.parse(JSON.stringify(pending))), pending);
  assert.equal(pendingFromMetadata(undefined), undefined);
  assert.equal(pendingFromMetadata({ allowed: 'approve' }), undefined);
});

test('slash commands map to decisions in the frame spelling', () => {
  const pending = pendingFromFrame(middlewareFrame);
  assert.deepEqual(buildDecisions('approve', '', pending), { ok: true, decisions: [{ type: 'approve' }] });
  assert.deepEqual(buildDecisions('reject', '', pending), { ok: true, decisions: [{ type: 'reject' }] });
  assert.deepEqual(buildDecisions('reject', ' not now ', pending), {
    ok: true,
    decisions: [{ type: 'reject', message: 'not now' }],
  });
  assert.deepEqual(buildDecisions('respond', 'use y.txt', pending), {
    ok: true,
    decisions: [{ type: 'respond', message: 'use y.txt' }],
  });
});

test('legacy aliases are sent as the frame advertises them', () => {
  const legacy = { allowed: ['accept', 'ignore', 'response'], actionCount: 1 };
  assert.deepEqual(buildDecisions('approve', '', legacy), { ok: true, decisions: [{ type: 'accept' }] });
  assert.deepEqual(buildDecisions('respond', 'hi', legacy), {
    ok: true,
    decisions: [{ type: 'response', message: 'hi' }],
  });
  assert.equal(canonicalVerb('IGNORE'), 'reject');
  assert.equal(canonicalVerb('custom'), undefined);
});

test('a verb the interrupt does not allow, or a missing payload, is refused locally', () => {
  const approveOnly = { allowed: ['approve'], actionCount: 1 };
  const r = buildDecisions('reject', '', approveOnly);
  assert.equal(r.ok, false);
  assert.match((r as { reason: string }).reason, /allows: approve/);
  assert.equal(buildDecisions('approve', 'junk', approveOnly).ok, false);
  const any = { allowed: ['respond', 'edit'], actionCount: 1 };
  assert.equal(buildDecisions('respond', '  ', any).ok, false);
  assert.equal(buildDecisions('edit', '', any).ok, false);
  assert.equal(buildDecisions('edit', 'not json', any).ok, false);
  assert.equal(buildDecisions('edit', '[1]', any).ok, false);
});

test('edit merges a JSON object; the verb wins the type key', () => {
  const pending = { allowed: ['edit'], actionCount: 1 };
  const edited = { edited_action: { name: 'delete_file', args: { path: 'y.txt' } }, type: 'x' };
  assert.deepEqual(buildDecisions('edit', JSON.stringify(edited), pending), {
    ok: true,
    decisions: [{ edited_action: edited.edited_action, type: 'edit' }],
  });
});

test('one decision per requested action', () => {
  const frame = { action_requests: [{ name: 'a' }, { name: 'b' }], allowed_decisions: ['approve'] };
  const r = buildDecisions('approve', '', pendingFromFrame(frame));
  assert.deepEqual(r, { ok: true, decisions: [{ type: 'approve' }, { type: 'approve' }] });
});

test('action summaries read all three wire shapes', () => {
  assert.deepEqual(summarizeActions(middlewareFrame), [
    { name: 'delete_file', description: 'Delete x.txt?', args: { path: 'x.txt' } },
  ]);
  assert.deepEqual(summarizeActions({ action_requests: [{ action: 'ask_user', args: { q: 1 } }] }), [
    { name: 'ask_user', description: undefined, args: { q: 1 } },
  ]);
  assert.deepEqual(
    summarizeActions({ action_requests: [{ action_request: { action: 'confirm' }, description: 'Sure?' }] }),
    [{ name: 'confirm', description: 'Sure?', args: undefined }],
  );
  assert.deepEqual(summarizeActions({}), [{ name: 'an action', unnamed: true }]);
});

test('a request that names no action still shows all it says (gh #221)', () => {
  const one = (request: unknown) => summarizeActions({ action_requests: [request] })[0];
  assert.deepEqual(one('Delete /srv/data?'), { name: 'an action', unnamed: true, description: 'Delete /srv/data?' });
  assert.deepEqual(one({ question: 'Refund this order?', amount: 129.5 }), {
    name: 'an action', unnamed: true, description: 'Refund this order?', args: undefined, details: { amount: 129.5 },
  });
  assert.deepEqual(one({ message: 'Ship it?', files: ['a', 'b'] }).details, { files: ['a', 'b'] });
  assert.deepEqual(one({ total: 3 }).details, { total: 3 });
  // A named action doesn't hide the rest of its payload either.
  assert.deepEqual(one({ action: 'refund', order: 'A-17', amount: 129.5 }), {
    name: 'refund', description: undefined, args: undefined, details: { order: 'A-17', amount: 129.5 },
  });
});

test('only the value used as the name is left out of the details', () => {
  const one = (request: unknown) => summarizeActions({ action_requests: [request] })[0];
  const named = one({ action: 'delete_customer', name: 'Acme Corp' });
  assert.equal(named.name, 'delete_customer');
  assert.deepEqual(named.details, { name: 'Acme Corp' });
  assert.deepEqual(one({ question: 'Delete this record?', id: 4711 }).details, { id: 4711 });
  assert.deepEqual(one({ question: 'Open a ticket?', type: 'P1 outage' }).details, { type: 'P1 outage' });
  assert.deepEqual(one({ tool: 'send', args: { to: 'a' } }), { name: 'send', description: undefined, args: { to: 'a' } });
  assert.equal(one({ name: 'ask_user', action: 'ask_user' }).details, undefined);
  assert.equal(one({ name: 'send', args: {}, id: 'call_1', type: 'tool_call' }).details, undefined);
});

test("the middleware's default description doesn't repeat the arguments", () => {
  const args = { path: 'a.txt' };
  const [a] = summarizeActions({
    action_requests: [{ name: 'write', args, description: "Tool execution requires approval\n\nTool: write\nArgs: {'path': 'a.txt'}" }],
  });
  assert.deepEqual(a, { name: 'write', description: 'Tool execution requires approval', args });
});

test('buttons submit approve/reject and prefill respond/edit', () => {
  assert.deepEqual(buttonQuery('approve'), { query: '@langstage /approve', isPartialQuery: false });
  assert.deepEqual(buttonQuery('accept'), { query: '@langstage /approve', isPartialQuery: false });
  assert.deepEqual(buttonQuery('respond'), { query: '@langstage /respond ', isPartialQuery: true });
  assert.equal(buttonQuery('custom'), undefined);
  assert.equal(buttonTitle('respond'), 'Respond…');
  assert.ok(isDecisionCommand('edit'));
  assert.ok(!isDecisionCommand(undefined));
  assert.ok(!isDecisionCommand('accept'));
});

test('several approvals pending together get the same answer, each by its id', () => {
  const ask = (id: string, allowed: string[], n = 1) => ({
    type: 'interrupt',
    interrupt_id: id,
    action_requests: Array.from({ length: n }, () => ({ name: id, args: {} })),
    allowed_decisions: allowed,
  });
  const frames = [ask('a', ['approve', 'edit', 'reject']), ask('b', ['accept', 'edit'], 2)];
  // One frame, or none: as before.
  assert.deepEqual(pendingFromFrames([frames[0]]), pendingFromFrame(frames[0]));
  assert.equal(pendingFromFrames([]), undefined);

  const built = pendingFromFrames(frames);
  assert.ok(built);
  // Only what both allow, and never edit: one set of arguments can't fit both.
  assert.deepEqual(built.allowed, ['approve']);
  const pending = pendingFromMetadata(JSON.parse(JSON.stringify(built)));
  assert.deepEqual(pending, built);
  assert.deepEqual(buildAnswer('approve', '', built), {
    ok: true,
    decisions: { a: [{ type: 'approve' }], b: [{ type: 'accept' }, { type: 'accept' }] },
  });
  assert.equal(buildAnswer('reject', '', built).ok, false);
  assert.deepEqual(buildAnswer('approve', '', pendingFromFrame(frames[0])), {
    ok: true,
    decisions: [{ type: 'approve' }],
  });
});
