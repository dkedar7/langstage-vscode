// gh #210: the transcript keeps following unless the reader scrolled up: `npm test`.
import { test } from 'node:test';
import * as assert from 'node:assert/strict';
import { followEnd, nextStick } from '../state/follow';

const view = (scrollTop: number, scrollHeight: number) => ({ scrollTop, scrollHeight, clientHeight: 500 });

test("the panel's own late scroll event doesn't stop following", () => {
  // It scrolled down from 1000 to 1100, but 200px more rendered before the event.
  assert.equal(nextStick(true, 1000, view(1100, 1800)), true);
});

test('scrolling up stops following; reaching the bottom starts it again', () => {
  assert.equal(nextStick(true, 1100, view(700, 1600)), false);
  assert.equal(nextStick(false, 700, view(900, 1600)), false); // down, not yet at the end
  assert.equal(nextStick(false, 900, view(1080, 1600)), true); // within 40px of the end
});

test("the browser's own move up when content shrinks doesn't stop following (gh #219)", () => {
  // At the end of 878px of content; 2px go away, and the browser moves the view up.
  const el = {
    scrollHeight: 878,
    clientHeight: 500,
    top: 0,
    get scrollTop() {
      return this.top;
    },
    set scrollTop(v: number) {
      this.top = Math.min(v, this.scrollHeight - this.clientHeight);
    },
  };
  assert.equal(followEnd(el), 378);
  el.scrollHeight = 876;
  const last = followEnd(el);
  assert.equal(last, 376);
  el.scrollHeight = 1079; // more renders before the scroll event is handled
  assert.equal(nextStick(true, last, el), true);
});
