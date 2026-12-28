/**
 * The panel's view model: a pure `(state, message) → state` reducer over the host's
 * messages (shared/panelProtocol.ts), with sidecar frames folded in by `reduceFrame`.
 *
 * Ported from the frame dispatch in langstage/frontend `src/hooks/useAgentStream.ts`
 * (langstage @ 0387426), minus its transport and localStorage: the same frame
 * vocabulary (content / reasoning / tool_start / tool_end / extraction / interrupt /
 * complete / cancelled / error) drives the same message and tool-call model. Unknown
 * frame types and keys are ignored. No DOM or React imports, so it runs under
 * `node --test`.
 */
import type {
  ConversationInfo,
  Decisions,
  Frame,
  HostToWebview,
  LogEntry,
  PanelStatus,
} from '../../src/shared/panelProtocol';

export interface TodoItem {
  content: string;
  status: 'pending' | 'in_progress' | 'completed';
}

export type ToolStatus = 'running' | 'success' | 'error' | 'cancelled';

export interface ToolItem {
  kind: 'tool';
  key: number;
  id: string;
  name: string;
  args: unknown;
  /**
   * `cancelled`: its turn ended (Stop, or the turn ended some other way) before a
   * `tool_end` came; `error` also covers a turn that failed while it ran (gh #166).
   */
  status: ToolStatus;
  result?: string;
  errorMessage?: string | null;
  durationMs?: number | null;
  extraction?: { type: string; data: unknown };
}

export type Item =
  | { kind: 'user'; key: number; text: string; at?: number }
  | { kind: 'assistant'; key: number; messageId?: string; text: string; streaming: boolean }
  | { kind: 'reasoning'; key: number; text: string; streaming: boolean }
  | ToolItem
  | InterruptItem
  | { kind: 'error'; key: number; error: string; traceback?: string; host: boolean }
  | { kind: 'notice'; key: number; text: string }
  /** The sidecar serving this conversation was replaced: its memory stops here. */
  | { kind: 'memoryReset'; key: number };

export interface InterruptItem {
  kind: 'interrupt';
  key: number;
  frame: Frame;
  /** How it was answered, once the sidecar accepted the decision (`ack`). */
  answer?: Array<Record<string, unknown>>;
  /** The agent restarted before it was answered: it can no longer be. */
  expired?: boolean;
}

/** One request a conversation is paused on: the `key` of its interrupt item, and its frame. */
export interface PendingCard {
  key: number;
  frame: Frame;
}

/** What a conversation is paused on (M3): one interrupt, plus any raised with it. */
export interface Pending extends PendingCard {
  /**
   * The other approvals of the same pause, when parallel branches each wait for one.
   * They are answered together, by `interrupt_id`. See {@link pendingCards}.
   */
  more?: PendingCard[];
  /** The decision on its way to the sidecar, until `ack` (accepted) or `error` (refused). */
  sent?: Decisions;
  /** The sidecar refused the last answer (`error → turn_end`, no `ack`); still pending. */
  error?: string;
  /**
   * The sidecar restarted since it was asked (gh #211). With a durable checkpointer the
   * saved thread is still paused on it, so it stays answerable; otherwise it died with
   * the old process. See {@link pendingInterrupt}.
   */
  restarted?: boolean;
}

export type TurnPhase = 'idle' | 'queued' | 'running';

export interface ConversationView {
  id: string;
  title: string;
  items: Item[];
  /** The live checklist from the latest `todos` extraction, updated in place. */
  todos: TodoItem[] | null;
  turn: TurnPhase;
  /** Set by an `interrupt` frame; cleared once the sidecar accepts a command (`ack`). */
  pending?: Pending;
  /** What the running agent last said it is doing (a `progress` frame's `text`). */
  progress?: string;
  nextKey: number;
}

export interface PanelState {
  conversations: Record<string, ConversationView>;
  order: string[];
  activeId: string | undefined;
  status: PanelStatus;
  /** Transcripts survive a window reload (workspace storage). */
  persistent: boolean;
}

export const initialState: PanelState = {
  conversations: {},
  order: [],
  activeId: undefined,
  status: { phase: 'idle' },
  persistent: false,
};

export function emptyConversation(info: ConversationInfo): ConversationView {
  return { id: info.id, title: info.title, items: [], todos: null, turn: 'idle', nextKey: 1 };
}

/** The reducer the webview runs over every host message. */
export function reduce(state: PanelState, msg: HostToWebview): PanelState {
  switch (msg.type) {
    case 'restore': {
      const conversations: Record<string, ConversationView> = {};
      for (const info of msg.conversations) {
        let conv = emptyConversation(info);
        for (const entry of msg.transcripts[info.id] ?? []) conv = reduceLogEntry(conv, entry);
        const turn = msg.turns[info.id];
        conv = turn ? { ...conv, turn } : endTurn(conv);
        conversations[info.id] = conv;
      }
      // Newest first, for the conversation list.
      const order = msg.conversations
        .map((c, i) => ({ id: c.id, at: c.updatedAt ?? 0, i }))
        .sort((a, b) => b.at - a.at || b.i - a.i)
        .map((c) => c.id);
      return {
        conversations,
        order,
        activeId: msg.activeId,
        status: msg.status,
        persistent: msg.persistent ?? false,
      };
    }
    case 'status':
      return { ...state, status: msg.status };
    case 'user':
      return update(state, msg.conversationId, (c) =>
        reduceLogEntry(msg.title ? { ...c, title: msg.title } : c, { kind: 'user', text: msg.text, at: msg.at }),
      );
    case 'decision':
      return update(state, msg.conversationId, (c) =>
        reduceLogEntry(c, { kind: 'decision', decisions: msg.decisions, at: msg.at }),
      );
    case 'frame':
      return update(state, msg.conversationId, (c) => reduceFrame(c, msg.frame));
    case 'turn/queued':
      return update(state, msg.conversationId, (c) => ({ ...c, turn: 'queued' }));
    case 'turn/started':
      return update(state, msg.conversationId, (c) => ({ ...c, turn: 'running' }));
    case 'turn/ended':
      return update(state, msg.conversationId, (c) => unsend(endTurn({ ...c, turn: 'idle' })));
    default:
      return state;
  }
}

function update(
  state: PanelState,
  id: string,
  fn: (c: ConversationView) => ConversationView,
): PanelState {
  const conv = state.conversations[id];
  if (!conv) return state;
  const next = fn(conv);
  return next === conv ? state : { ...state, conversations: { ...state.conversations, [id]: next } };
}

export function reduceLogEntry(conv: ConversationView, entry: LogEntry): ConversationView {
  if (entry.kind === 'user') {
    return push(conv, { kind: 'user', key: 0, text: entry.text, at: entry.at });
  }
  if (entry.kind === 'decision') {
    // Shown on the card once accepted; until then the card says it is being sent.
    return conv.pending
      ? { ...conv, pending: { ...conv.pending, sent: entry.decisions, error: undefined } }
      : conv;
  }
  return reduceFrame(conv, entry.frame);
}

function push(conv: ConversationView, item: Item): ConversationView {
  // Anything new closes the streaming block before it.
  const { items } = settle(conv);
  return { ...conv, items: [...items, { ...item, key: conv.nextKey } as Item], nextKey: conv.nextKey + 1 };
}

function replaceLast(conv: ConversationView, item: Item): ConversationView {
  const items = conv.items.slice(0, -1);
  items.push(item);
  return { ...conv, items };
}

/** Close every streaming block (a turn ended, completed or was cancelled). */
function settle(conv: ConversationView): ConversationView {
  if (!conv.items.some((it) => (it.kind === 'assistant' || it.kind === 'reasoning') && it.streaming)) {
    return conv;
  }
  return {
    ...conv,
    items: conv.items.map((it) =>
      (it.kind === 'assistant' || it.kind === 'reasoning') && it.streaming ? { ...it, streaming: false } : it,
    ),
  };
}

/**
 * gh #166: a turn is over, so no tool card may still claim to be running. A call that
 * never got its `tool_end` (Stop during a slow tool, a tool that raised, a sidecar
 * that died) takes `status` instead. Except while the conversation is paused on an
 * interrupt: the call it paused in is still waiting, and the resumed turn re-announces
 * it (same id) and completes it.
 */
function closeTools(conv: ConversationView, status: 'cancelled' | 'error', error?: string): ConversationView {
  if (conv.pending || !conv.items.some((it) => it.kind === 'tool' && it.status === 'running')) return conv;
  return {
    ...conv,
    items: conv.items.map((it) =>
      it.kind === 'tool' && it.status === 'running'
        ? { ...it, status, errorMessage: it.errorMessage ?? (status === 'error' ? error ?? null : null) }
        : it,
    ),
  };
}

/** The turn ended: close the streaming blocks and any tool call left open. */
function endTurn(conv: ConversationView): ConversationView {
  return { ...closeTools(settle(conv), 'cancelled'), progress: undefined };
}

const asString = (x: unknown): string | undefined => (typeof x === 'string' ? x : undefined);

/** Frames that make the last progress update old news. */
const ENDS_PROGRESS = new Set([
  'content', 'tool_end', 'interrupt', 'error', 'cancelled', 'complete', 'turn_end', 'memory_reset',
]);

/** Fold one sidecar frame into a conversation. Unknown frames leave it unchanged. */
export function reduceFrame(view: ConversationView, frame: Frame): ConversationView {
  const conv = view.progress && ENDS_PROGRESS.has(frame.type) ? { ...view, progress: undefined } : view;
  switch (frame.type) {
    case 'progress': {
      const text = asString(frame.text)?.trim();
      return text ? { ...conv, progress: text } : conv;
    }
    case 'content': {
      const text = asString(frame.content) ?? '';
      if (!text) return conv;
      const messageId = asString(frame.message_id);
      const last = conv.items[conv.items.length - 1];
      // gh #108: a new `message_id` is a new assistant message (e.g. a planner node,
      // then an answer node), so it starts its own block instead of gluing on. Chunks
      // of one message share an id; a frame without one never adds a break.
      if (
        last?.kind === 'assistant' &&
        last.streaming &&
        (messageId === undefined || last.messageId === undefined || last.messageId === messageId)
      ) {
        return replaceLast(conv, { ...last, text: last.text + text, messageId: last.messageId ?? messageId });
      }
      return push(conv, { kind: 'assistant', key: 0, messageId, text, streaming: true });
    }
    case 'reasoning': {
      const text = asString(frame.content) ?? '';
      if (!text) return conv;
      const last = conv.items[conv.items.length - 1];
      if (last?.kind === 'reasoning' && last.streaming) {
        return replaceLast(conv, { ...last, text: last.text + text });
      }
      return push(conv, { kind: 'reasoning', key: 0, text, streaming: true });
    }
    case 'tool_start': {
      // After an approval, the resumed turn re-announces the call it paused in, with
      // the same id. Keep the one card so its tool_end completes it; a second card
      // used to take the result and leave the first one spinning. Take the call as it is
      // announced now: approving with edits runs new arguments, and can rename the tool
      // (gh #213).
      // Only this turn's cards count (gh #202): a later turn may reuse an earlier id
      // (the demo's `demo_lookup_1`, an agent with fixed ids) and still needs its own card.
      const known = asString(frame.id);
      const from = turnStart(conv.items);
      const idx = findLastIndex(
        conv.items,
        (it, i) => i >= from && it.kind === 'tool' && known !== undefined && it.id === known,
      );
      if (idx >= 0) {
        const items = conv.items.slice();
        const card = items[idx] as ToolItem;
        items[idx] = { ...card, name: asString(frame.name) ?? card.name, args: frame.args ?? card.args };
        return { ...conv, items };
      }
      const id = known ?? `tool-${conv.nextKey}`;
      return push(conv, {
        kind: 'tool',
        key: 0,
        id,
        name: asString(frame.name) ?? 'tool',
        args: frame.args ?? {},
        status: 'running',
      });
    }
    case 'tool_end': {
      const id = asString(frame.id);
      const done = {
        status: frame.status === 'error' ? ('error' as const) : ('success' as const),
        result: frame.result === undefined || frame.result === null ? undefined : stringify(frame.result),
        errorMessage: asString(frame.error_message) ?? null,
        durationMs: typeof frame.duration_ms === 'number' ? frame.duration_ms : null,
      };
      const from = turnStart(conv.items);
      const idx = findLastIndex(conv.items, (it, i) => i >= from && it.kind === 'tool' && it.id === id);
      if (idx < 0) {
        // A tool_end with no tool_start (e.g. a snapshot-path tool): still show it.
        return push(conv, {
          kind: 'tool',
          key: 0,
          id: id ?? `tool-${conv.nextKey}`,
          name: asString(frame.name) ?? 'tool',
          args: {},
          ...done,
        });
      }
      const items = conv.items.slice();
      items[idx] = { ...(items[idx] as ToolItem), ...done };
      return { ...conv, items };
    }
    case 'extraction': {
      const type = asString(frame.extracted_type) ?? 'data';
      let next = conv;
      if (type === 'todos') next = { ...next, todos: normalizeTodos(frame.data) };
      // Attach to the call it came from: by id when the frame has one, else the latest
      // call of that tool (core emits extraction right after that call's tool_end).
      const id = asString(frame.id);
      const toolName = asString(frame.tool_name);
      const from = turnStart(next.items);
      const idx = findLastIndex(
        next.items,
        (it, i) => i >= from && it.kind === 'tool' && (id !== undefined ? it.id === id : it.name === toolName),
      );
      if (idx >= 0) {
        const items = next.items.slice();
        items[idx] = { ...(items[idx] as ToolItem), extraction: { type, data: frame.data } };
        next = { ...next, items };
      }
      return next;
    }
    case 'ack': {
      // The sidecar accepted a command, so nothing is pending any more: a decision
      // resumed the agent (record it on its card).
      const p = conv.pending;
      if (!p) return conv;
      const { sent } = p;
      const cards = new Map(pendingCards(p).map((c) => [c.key, c]));
      const items = sent
        ? conv.items.map((it) => {
            const card = it.kind === 'interrupt' ? cards.get(it.key) : undefined;
            const answer = card && (Array.isArray(sent) ? sent : sent[interruptId(card.frame) ?? '']);
            return answer ? { ...(it as InterruptItem), answer } : it;
          })
        : conv.items;
      return { ...conv, items, pending: undefined };
    }
    case 'interrupt': {
      // A request asked again replaces one left over from before a restart.
      let base = conv.pending?.restarted ? expire(conv) : conv;
      // gh #211: the message this turn carried was not delivered (core's
      // `message_dropped`): the thread was already paused on this request.
      if (frame.message_dropped === true) {
        base = push(base, {
          kind: 'notice',
          key: 0,
          text: 'Your message was not delivered: the agent is still waiting for your decision on the request below. Answer it, then send your message again.',
        });
      }
      const next = push(base, { kind: 'interrupt', key: 0, frame });
      const card: PendingCard = { key: base.nextKey, frame };
      // Another branch paused too: both wait, and are answered together. The same
      // request asked again (or one with no id, from an older core) replaces the last.
      const p = base.pending;
      const id = interruptId(frame);
      const ids = p ? pendingCards(p).map((c) => interruptId(c.frame)) : [];
      if (p && id !== undefined && !ids.includes(undefined) && !ids.includes(id)) {
        return { ...next, pending: { ...p, more: [...(p.more ?? []), card] } };
      }
      return { ...next, pending: card };
    }
    case 'memory_reset': {
      // The sidecar was replaced. An unanswered interrupt stays pending, marked as from
      // before the restart: a durable checkpointer still has it (gh #211), an in-memory
      // one lost it (pendingInterrupt() decides, from the status).
      const p = conv.pending;
      const pending = p ? { ...p, sent: undefined, error: undefined, restarted: true } : undefined;
      // A call that was waiting on it will never finish in this form either.
      const closed = closeTools({ ...conv, pending: undefined }, 'cancelled');
      return push({ ...closed, pending }, { kind: 'memoryReset', key: 0 });
    }
    case 'error':
      // The sidecar refused what answered the pending interrupt (gh #117 / #134):
      // `error → turn_end` with no `ack`. The interrupt stays pending, so the card
      // stays live and shows why.
      // A request from before a restart that the new sidecar doesn't know about (it
      // couldn't read the saved thread): it can't be answered, so let a message through.
      if (conv.pending?.restarted && /^no interrupt pending/.test(asString(frame.error) ?? '')) {
        return expire(conv);
      }
      if (conv.pending && frame.source !== 'panel') {
        return {
          ...conv,
          pending: { ...conv.pending, sent: undefined, error: refusalText(conv.pending, frame) },
        };
      }
      // The turn failed: a call still open failed with it.
      return push(closeTools(unsend(conv), 'error', asString(frame.error)), {
        kind: 'error',
        key: 0,
        error: asString(frame.error) ?? 'unknown error',
        traceback: asString(frame.traceback),
        host: frame.source === 'panel',
      });
    case 'cancelled':
      return push(unsend(closeTools(settle(conv), 'cancelled')), { kind: 'notice', key: 0, text: 'Stopped.' });
    case 'complete':
      return settle(conv);
    case 'turn_end':
      return unsend(endTurn(conv));
    default:
      // ack, ready, usage and anything newer: nothing to render.
      return conv;
  }
}

/** The pending request can no longer be answered: mark its card and stop waiting on it. */
function expire(conv: ConversationView): ConversationView {
  const p = conv.pending;
  if (!p) return conv;
  const keys = new Set(pendingCards(p).map((c) => c.key));
  const items = conv.items.map((it) =>
    it.kind === 'interrupt' && keys.has(it.key) ? { ...it, expired: true } : it,
  );
  return { ...conv, items, pending: undefined };
}

/** A turn ended without the sidecar accepting the decision in flight: it wasn't sent. */
function unsend(conv: ConversationView): ConversationView {
  return conv.pending?.sent ? { ...conv, pending: { ...conv.pending, sent: undefined } } : conv;
}

/** Todos from a `todos` extraction: a list, or `{todos: [...]}`; items may use `task`/`done`. */
export function normalizeTodos(data: unknown): TodoItem[] {
  const raw: unknown[] = Array.isArray(data)
    ? data
    : data && typeof data === 'object' && Array.isArray((data as { todos?: unknown }).todos)
      ? ((data as { todos: unknown[] }).todos)
      : [];
  return raw.map((item) => {
    if (item && typeof item === 'object') {
      const o = item as Record<string, unknown>;
      const status =
        o.status === 'completed' || o.status === 'in_progress' || o.status === 'pending'
          ? o.status
          : o.done === true
            ? 'completed'
            : 'pending';
      return { content: asString(o.content) ?? asString(o.task) ?? '', status };
    }
    return { content: String(item), status: 'pending' as const };
  });
}

/**
 * The interrupt the conversation is paused on, if any. One asked before the sidecar
 * restarted is still pending only with a durable checkpointer (gh #211): the saved
 * thread is paused on it and the new sidecar answers it.
 */
export function pendingInterrupt(
  conv: ConversationView | undefined,
  durable = false,
): Pending | undefined {
  const p = conv?.pending;
  if (p?.restarted && !durable) return undefined;
  return p;
}

/** Every request the conversation waits on, in the order they were asked. */
export function pendingCards(p: Pending): PendingCard[] {
  return [{ key: p.key, frame: p.frame }, ...(p.more ?? [])];
}

/** The id an answer to `frame` is keyed by when several approvals are pending. */
export function interruptId(frame: Frame): string | undefined {
  return asString(frame.interrupt_id);
}

/** Why the sidecar refused an answer. One too old to take several says only that it
 * wants a list, so name the fix. */
function refusalText(p: Pending, frame: Frame): string {
  const error = asString(frame.error) ?? 'refused';
  return p.sent && !Array.isArray(p.sent) && error.includes("non-empty 'decisions' list")
    ? 'The installed langstage-vscode Python package is too old to answer several requests ' +
        'at once. Update it (pip install -U langstage-vscode), then restart the agent.'
    : error;
}

/** Whether an interrupt card's request can no longer be answered. */
export function interruptExpired(conv: ConversationView, item: InterruptItem, durable: boolean): boolean {
  if (item.expired) return true;
  const p = conv.pending;
  return !!p && pendingCards(p).some((c) => c.key === item.key) && !!p.restarted && !durable;
}

/**
 * Whether the agent keeps its memory across a sidecar restart (gh #152): only when the
 * sidecar's `ready` frame reported a durable checkpointer. Unknown (the sidecar is not
 * ready yet, or is older than 0.5.34 and doesn't report it) counts as not durable, so a
 * `memoryReset` item keeps its "may not remember" note.
 */
export function memoryIsDurable(status: PanelStatus): boolean {
  return status.checkpointer?.durable === true;
}

function stringify(x: unknown): string {
  return typeof x === 'string' ? x : JSON.stringify(x, null, 2);
}

function findLastIndex<T>(arr: T[], pred: (x: T, i: number) => boolean): number {
  for (let i = arr.length - 1; i >= 0; i--) if (pred(arr[i], i)) return i;
  return -1;
}

/** Index of the first item of the current turn: the one after the last user message
 * (gh #202). An approval adds no user item, so a resumed call still finds its card. */
function turnStart(items: Item[]): number {
  return findLastIndex(items, (it) => it.kind === 'user') + 1;
}
