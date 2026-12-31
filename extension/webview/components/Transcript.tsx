/** The conversation: messages, reasoning, tool cards, interrupts and errors, in order. */
import { useEffect, useRef, useState } from 'react';
import type { Decisions } from '../../src/shared/panelProtocol';
import {
  interruptExpired,
  interruptId,
  pendingCards,
  pendingInterrupt,
  type ConversationView,
} from '../state/reducer';
import { ErrorBlock } from './ErrorBlock';
import { InterruptCard } from './InterruptCard';
import { AssistantMessage, UserMessage } from './Message';
import { ReasoningBlock } from './ReasoningBlock';
import { ToolCard } from './ToolCard';
import { Spinner } from './icons';
import { followEnd, nextStick } from '../state/follow';

/** Label only the first reply block of a turn (tool cards and reasoning may precede it). */
function firstReplyOfTurn(conv: ConversationView, index: number): boolean {
  for (let j = index - 1; j >= 0; j--) {
    const kind = conv.items[j].kind;
    if (kind === 'user') return true;
    if (kind === 'assistant') return false;
  }
  return true;
}

/** No action of the card answered yet (one array, so the card sees no change). */
const NONE: [] = [];

export function Transcript({
  conv,
  memoryDurable,
  onDecide,
}: {
  conv: ConversationView;
  /** The agent's checkpointer is durable, so a restart didn't lose its memory (gh #152). */
  memoryDurable: boolean;
  onDecide: (decisions: Decisions) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const lastTop = useRef(0);
  const sent = conv.items.filter(
    (item) => item.kind === 'user' || (item.kind === 'interrupt' && item.answer),
  ).length;

  // Sending a message or answering an approval means the reader wants to see what comes
  // next: follow again. The last answer can be given well above the end (gh #219).
  useEffect(() => {
    stick.current = true;
  }, [sent]);

  // Follow the stream while the reader is at the bottom; stop if they scroll up.
  useEffect(() => {
    if (stick.current && box.current) lastTop.current = followEnd(box.current);
  });

  // Several approvals pending together (parallel branches) are answered together:
  // hold each card's answer until the last one is chosen.
  const live = pendingInterrupt(conv, memoryDurable);
  const cards = live ? pendingCards(live) : [];
  const [drafts, setDrafts] = useState<Record<string, Array<Record<string, unknown>>>>({});
  const [answers, setAnswers] = useState<Record<string, Array<Record<string, unknown> | undefined>>>({});
  const draftKey = (key: number) => `${conv.id}:${key}`;
  const choose = (key: number, decisions: Array<Record<string, unknown>>) => {
    if (cards.length < 2) return onDecide(decisions);
    const next = { ...drafts, [draftKey(key)]: decisions };
    if (cards.some((c) => !next[draftKey(c.key)])) return setDrafts(next);
    // Dropped once sent, so a refused answer leaves every card to be answered again.
    setDrafts({});
    onDecide(Object.fromEntries(cards.map((c) => [interruptId(c.frame) ?? '', next[draftKey(c.key)]])));
  };

  const last = conv.items[conv.items.length - 1];
  const waiting = conv.turn !== 'idle' && (!last || last.kind === 'user');

  return (
    <div
      className="ls-transcript"
      ref={box}
      onScroll={() => {
        const el = box.current;
        if (el) stick.current = nextStick(stick.current, lastTop.current, el);
        if (el) lastTop.current = el.scrollTop;
      }}
    >
      {conv.items.length === 0 && (
        <div className="ls-empty">
          <div className="ls-empty-title">LangStage</div>
          <div className="ls-muted">
            Chat with your LangGraph agent. It runs in a local sidecar process, next to your code.
          </div>
        </div>
      )}
      {conv.items.map((item, i) => {
        switch (item.kind) {
          case 'user':
            return <UserMessage key={item.key} text={item.text} />;
          case 'assistant':
            return (
              <AssistantMessage
                key={item.key}
                text={item.text}
                streaming={item.streaming}
                showLabel={firstReplyOfTurn(conv, i)}
              />
            );
          case 'reasoning':
            return <ReasoningBlock key={item.key} text={item.text} streaming={item.streaming} />;
          case 'tool':
            return <ToolCard key={item.key} tool={item} />;
          case 'interrupt': {
            const at = cards.findIndex((c) => c.key === item.key);
            return (
              <InterruptCard
                key={item.key}
                item={item}
                expired={interruptExpired(conv, item, memoryDurable)}
                pending={at >= 0 ? live : undefined}
                busy={conv.turn !== 'idle'}
                position={at >= 0 && cards.length > 1 ? `${at + 1} of ${cards.length}` : undefined}
                draft={at >= 0 ? drafts[draftKey(item.key)] : undefined}
                answers={answers[draftKey(item.key)] ?? NONE}
                onAnswers={(next) => setAnswers((all) => ({ ...all, [draftKey(item.key)]: next }))}
                onDecide={(decisions) => choose(item.key, decisions)}
                onChange={() => setDrafts(({ [draftKey(item.key)]: _, ...rest }) => rest)}
              />
            );
          }
          case 'memoryReset':
            // A durable checkpointer (SqliteSaver, PostgresSaver, ...) still has the
            // conversation after the restart, so there is nothing to warn about.
            if (memoryDurable) return null;
            return (
              <div key={item.key} className="ls-memory-reset" role="note">
                <strong>The agent may not remember the conversation above.</strong> Its process
                restarted, and with an in-memory checkpointer its memory went with it.
                Configure a durable checkpointer to keep memory across restarts.
              </div>
            );
          case 'error':
            return <ErrorBlock key={item.key} error={item.error} traceback={item.traceback} host={item.host} />;
          case 'notice':
            return (
              <div key={item.key} className="ls-notice">
                {item.text}
              </div>
            );
        }
      })}
      {(waiting || (conv.turn === 'running' && conv.progress)) && (
        <div className="ls-notice" role="status">
          <Spinner />{' '}
          {conv.turn === 'queued' ? 'Queued…' : <span className="ls-progress">{conv.progress ?? 'Working…'}</span>}
        </div>
      )}
    </div>
  );
}
