/**
 * Whether to keep following after a scroll event (gh #210).
 *
 * The panel's own scroll to the end arrives as a scroll event later, and if more
 * content rendered in between, the gap below the view is already 40px or more.
 * Reading that gap alone took the panel's own downward scroll for the reader
 * scrolling up, and following stopped for good. Only a scroll that moved UP stops
 * following; reaching the bottom (by any means) starts it again.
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
