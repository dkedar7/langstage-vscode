/**
 * The approval card (build plan M3): what the agent wants to do, and one button per verb
 * in the interrupt's `allowed_decisions`.
 *
 * Ported from langstage/frontend `src/components/InterruptDialog.tsx` (langstage @
 * 681c81e): the action list with its arguments, Approve / Reject, and Edit with a JSON
 * editor prefilled with the action's arguments. Changed for the panel: it is an inline
 * card in the transcript rather than a modal, Reject takes an optional reason, Respond
 * answers in words, a custom verb gets a generic button, and a decision the sidecar
 * refuses (`error → turn_end`, no `ack`) keeps the card live with the error shown.
 * Re-themed with `--vscode-*` variables. An interrupt about several actions (parallel tool
 * calls) takes an answer for each, from the verbs that action allows (gh #186).
 */
import { useEffect, useRef, useState } from 'react';
import { summarizeActions } from '../../src/hitl';
import type { BuildResult } from '../../src/hitl';
import type { Frame } from '../../src/shared/panelProtocol';
import {
  actionFrames,
  cardVerbs,
  customDecisions,
  describeAnswer,
  editDecisions,
  simpleDecisions,
} from '../state/decisions';
import type { InterruptItem, Pending } from '../state/reducer';
import { Spinner, StatusMark } from './icons';

type Form = { kind: 'reject' | 'respond'; text: string } | { kind: 'edit'; text: string };
type Decision = Record<string, unknown>;

/** The buttons, and the form some of them open, that answer one action. */
function ActionAnswer({
  frame,
  id,
  sending,
  onDecide,
}: {
  /** The interrupt, narrowed to this action (`actionFrames`). */
  frame: Frame;
  /** The form field's element id. */
  id: string;
  sending: boolean;
  onDecide: (decision: Decision) => void;
}) {
  const [form, setForm] = useState<Form | undefined>();
  const [invalid, setInvalid] = useState<string | undefined>();
  const action = summarizeActions(frame)[0];
  // What Edit opens: the arguments, or the values of a request that has none.
  const editable = action.args ?? action.details;
  const verbs = cardVerbs(frame).filter((v) => v.canon !== 'edit' || editable !== undefined);
  const formBox = useRef<HTMLDivElement>(null);
  const formKind = form?.kind;
  // Opening a form makes the card taller: bring its buttons into view too.
  useEffect(() => {
    if (formKind) formBox.current?.scrollIntoView({ block: 'nearest' });
  }, [formKind]);

  const submit = (r: BuildResult) => {
    if (!r.ok) {
      setInvalid(r.reason.replace(/`\/(\w+)`/g, '$1'));
      return;
    }
    setInvalid(undefined);
    setForm(undefined);
    onDecide(r.decisions[0]);
  };

  return (
    <>
      {form && (
        <div className="ls-interrupt-form" ref={formBox}>
          <label className="ls-section-label" htmlFor={id}>
            {form.kind === 'edit'
              ? `Arguments for ${action.name} (JSON)`
              : form.kind === 'reject'
                ? 'Reason (optional)'
                : 'Your response'}
          </label>
          <textarea
            id={id}
            className={form.kind === 'edit' ? 'ls-json' : undefined}
            rows={form.kind === 'edit' ? 6 : 2}
            value={form.text}
            autoFocus
            spellCheck={false}
            onChange={(e) => {
              setInvalid(undefined);
              setForm({ ...form, text: e.target.value });
            }}
          />
          <div className="ls-interrupt-buttons">
            <button
              type="button"
              className="ls-btn"
              disabled={sending || (form.kind === 'respond' && !form.text.trim())}
              onClick={() =>
                submit(
                  form.kind === 'edit'
                    ? editDecisions(frame, 0, form.text)
                    : simpleDecisions(frame, form.kind, form.text),
                )
              }
            >
              {form.kind === 'reject' ? 'Reject' : form.kind === 'respond' ? 'Send response' : 'Approve with edits'}
            </button>
            <button type="button" className="ls-btn-secondary" onClick={() => (setForm(undefined), setInvalid(undefined))}>
              Cancel
            </button>
          </div>
        </div>
      )}

      {!form && (
        <div className="ls-interrupt-buttons">
          {verbs.map(({ verb, canon }) => {
            switch (canon) {
              case 'approve':
                return (
                  <button key={verb} type="button" className="ls-btn" disabled={sending}
                    onClick={() => submit(simpleDecisions(frame, 'approve'))}>
                    Approve
                  </button>
                );
              case 'edit':
                return (
                  <button key={verb} type="button" className="ls-btn-secondary" disabled={sending}
                    onClick={() =>
                      setForm({ kind: 'edit', text: JSON.stringify(editable, null, 2) })
                    }>
                    Edit…
                  </button>
                );
              case 'respond':
                return (
                  <button key={verb} type="button" className="ls-btn-secondary" disabled={sending}
                    onClick={() => setForm({ kind: 'respond', text: '' })}>
                    Respond…
                  </button>
                );
              case 'reject':
                return (
                  <button key={verb} type="button" className="ls-btn-secondary" disabled={sending}
                    onClick={() => setForm({ kind: 'reject', text: '' })}>
                    Reject…
                  </button>
                );
              default:
                return (
                  <button key={verb} type="button" className="ls-btn-secondary" disabled={sending}
                    onClick={() => submit(customDecisions(frame, verb))}>
                    {verb}
                  </button>
                );
            }
          })}
          {verbs.length === 0 && (
            <span className="ls-muted">The request lists no allowed decisions, so it can't be answered here.</span>
          )}
        </div>
      )}
      {invalid && <div className="ls-error-text" role="alert">{invalid}</div>}
    </>
  );
}

export function InterruptCard({
  item,
  pending,
  expired = false,
  busy,
  position,
  draft,
  answers,
  onAnswers,
  onDecide,
  onChange,
}: {
  item: InterruptItem;
  /** It can no longer be answered (the agent restarted and lost it). */
  expired?: boolean;
  /** Set when this card is the conversation's pending interrupt. */
  pending: Pending | undefined;
  /** A turn is queued or running in this conversation. */
  busy: boolean;
  /** "1 of 2" when several requests wait together, else undefined. */
  position?: string;
  /** The answer chosen for this card, held until the others have one too. */
  draft?: Array<Record<string, unknown>>;
  /**
   * Answers chosen so far, one per action; they go together once every action has one.
   * Kept by the transcript, so they are still there after a look at another conversation.
   */
  answers: Array<Decision | undefined>;
  onAnswers: (answers: Array<Decision | undefined>) => void;
  /** Take the chosen answer back. */
  onChange?: () => void;
  onDecide: (decisions: Array<Record<string, unknown>>) => void;
}) {
  const frame = item.frame;
  const actions = summarizeActions(frame);
  const frames = actionFrames(frame);
  const several = frames.length > 1;
  const waiting = !!pending;
  const live = waiting && !draft;
  const sending = waiting && (!!pending.sent || busy);
  const chosen = answers.filter(Boolean).length;

  const decide = (index: number, decision: Decision) => {
    const next = frames.map((_, i) => (i === index ? decision : answers[i]));
    if (next.some((d) => !d)) return onAnswers(next);
    // Dropped once given, so a refused or changed answer starts again from every action.
    onAnswers([]);
    onDecide(next as Decision[]);
  };
  /** One verb for every action, when they all allow it. */
  const forAll = (command: 'approve' | 'reject') => {
    const each = frames.map((f) => simpleDecisions(f, command));
    return each.every((r) => r.ok) ? each.flatMap((r) => (r.ok ? r.decisions : [])) : undefined;
  };
  const approveAll = several ? forAll('approve') : undefined;
  const rejectAll = several ? forAll('reject') : undefined;

  return (
    <div
      className={`ls-interrupt${waiting ? ' ls-interrupt-live' : ''}`}
      role="group"
      aria-label={position ? `Approval request ${position}` : 'Approval request'}
    >
      <div className="ls-interrupt-title">
        {waiting ? 'The agent is waiting for your decision' : 'The agent asked for a decision'}
        {position && <span className="ls-muted"> ({position})</span>}
      </div>
      {actions.map((a, i) => (
        <div
          key={i}
          className="ls-interrupt-action"
          {...(several && { role: 'group', 'aria-label': `Action ${i + 1} of ${actions.length}: ${a.name}` })}
        >
          {!(a.unnamed && (a.description || a.details)) && (
            <div className="ls-interrupt-action-head">
              <code className="ls-tool-name">{a.name}</code>
            </div>
          )}
          {a.description && <div className="ls-pre">{a.description}</div>}
          {a.args !== undefined && <pre className="ls-block">{JSON.stringify(a.args, null, 2)}</pre>}
          {a.details && <pre className="ls-block">{JSON.stringify(a.details, null, 2)}</pre>}
          {several && live && !answers[i] && (
            <ActionAnswer
              frame={frames[i]}
              id={`ls-form-${item.key}-${i}`}
              sending={sending}
              onDecide={(d) => decide(i, d)}
            />
          )}
          {several && live && answers[i] && (
            <div className="ls-interrupt-answer">
              <StatusMark status="success" /> {describeAnswer([answers[i]])}
              <button
                type="button"
                className="ls-link"
                onClick={() => onAnswers(frames.map((_, j) => (j === i ? undefined : answers[j])))}
              >
                Change
              </button>
            </div>
          )}
        </div>
      ))}

      {!several && live && (
        <ActionAnswer
          frame={frame}
          id={`ls-form-${item.key}`}
          sending={sending}
          onDecide={(d) => decide(0, d)}
        />
      )}
      {several && live && !sending && chosen > 0 && (
        <div className="ls-muted">
          {chosen} of {frames.length} answered. They are sent together after the last one.
        </div>
      )}
      {several && live && chosen === 0 && (approveAll || rejectAll) && (
        <div className="ls-interrupt-buttons">
          {approveAll && (
            <button type="button" className="ls-btn-secondary" disabled={sending} onClick={() => onDecide(approveAll)}>
              Approve all
            </button>
          )}
          {rejectAll && (
            <button type="button" className="ls-btn-secondary" disabled={sending} onClick={() => onDecide(rejectAll)}>
              Reject all
            </button>
          )}
        </div>
      )}

      {waiting && draft && !sending && (
        <div className="ls-interrupt-answer">
          <StatusMark status="success" /> {describeAnswer(draft, frame)}. It is sent once every request
          has an answer.
          <button type="button" className="ls-link" onClick={onChange}>
            Change
          </button>
        </div>
      )}
      {waiting && sending && (
        <div className="ls-notice">
          <Spinner /> Sending your decision…
        </div>
      )}
      {live && pending.error && !sending && (
        <div className="ls-interrupt-refused" role="alert">
          <strong>The agent refused this answer.</strong> The request is still pending.
          <div className="ls-pre ls-status-error">{pending.error}</div>
        </div>
      )}
      {item.answer && (
        <div className="ls-interrupt-answer">
          <StatusMark status="success" /> {describeAnswer(item.answer, frame)}
        </div>
      )}
      {expired && (
        <div className="ls-muted">
          No longer pending: the agent restarted, so this request can't be answered. Send a new
          message to carry on.
        </div>
      )}
    </div>
  );
}
