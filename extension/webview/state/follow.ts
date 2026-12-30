/**
 * Whether to keep following after a scroll event (gh #210).
 *
 * The panel's own scroll to the end arrives as a scroll event later, and if more
 * content rendered in between, the gap below the view is already 40px or more.
 * Reading that gap alone took the panel's own downward scroll for the reader
 * scrolling up, and following stopped for good. Only a scroll that moved UP stops
 * following; reaching the bottom (by any means) starts it again.
 *
 * `previousTop` must be where the panel last put or saw the view, see {@link followEnd}.
 */
export function nextStick(
  following: boolean,
  previousTop: number,
  el: { scrollTop: number; scrollHeight: number; clientHeight: number }
): boolean {
  const gap = el.scrollHeight - el.scrollTop - el.clientHeight;
  if (gap < 40) return true;
  if (el.scrollTop < previousTop - 1) return false;
  return following;
}

/**
 * Scroll to the end and return where that left the view, for `previousTop` (gh #219).
 *
 * When content shrinks (the "Working…" line goes away) the browser moves the view up by
 * itself, and that move arrives as a scroll event too. Recording the position after every
 * render means only a move the reader made since then can count as scrolling up. It goes
 * to the true bottom: `scrollIntoView` on an end marker rested 2-3px short of it, so the
 * next call moved up.
 */
export function followEnd(el: { scrollTop: number; scrollHeight: number }): number {
  el.scrollTop = el.scrollHeight;
  return el.scrollTop; // clamped by the browser
}
