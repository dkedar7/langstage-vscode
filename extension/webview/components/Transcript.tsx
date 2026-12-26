/** The conversation: messages, reasoning, tool cards, interrupts and errors, in order. */
import { useEffect, useRef } from 'react';
import { interruptExpired, pendingInterrupt, type ConversationView } from '../state/reducer';
import { ErrorBlock } from './ErrorBlock';
import { InterruptCard } from './InterruptCard';
import { AssistantMessage, UserMessage } from './Message';
import { ReasoningBlock } from './ReasoningBlock';
import { ToolCard } from './ToolCard';
import { Spinner } from './icons';
import { nextStick } from '../state/follow';

/** Label only the first reply block of a turn (tool cards and reasoning may precede it). */
function firstReplyOfTurn(conv: ConversationView, index: number): boolean {
  for (let j = index - 1; j >= 0; j--) {
    const kind = conv.items[j].kind;
    if (kind === 'user') return true;
    if (kind === 'assistant') return false;
  }
  return true;
}

export function Transcript({
  conv,
  memoryDurable,
  onDecide,
}: {
  conv: ConversationView;
  /** The agent's checkpointer is durable, so a restart didn't lose its memory (gh #152). */
  memoryDurable: boolean;
  onDecide: (decisions: Array<Record<string, unknown>>) => void;
}) {
  const end = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const lastTop = useRef(0);
  const sent = conv.items.filter((item) => item.kind === 'user').length;

  // Sending a message means the reader wants to see the reply: follow again.
  useEffect(() => {
    stick.current = true;
  }, [sent]);

  // Follow the stream while the reader is at the bottom; stop if they scroll up.
  useEffect(() => {
    if (stick.current) end.current?.scrollIntoView({ block: 'end' });
  });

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
            const live = pendingInterrupt(conv, memoryDurable);
            return (
              <InterruptCard
                key={item.key}
                item={item}
                expired={interruptExpired(conv, item, memoryDurable)}
                pending={live?.key === item.key ? live : undefined}
                busy={conv.turn !== 'idle'}
                onDecide={onDecide}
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
      {waiting && (
        <div className="ls-notice">
          <Spinner /> {conv.turn === 'queued' ? 'Queued…' : 'Working…'}
        </div>
      )}
      <div ref={end} />
    </div>
  );
}
