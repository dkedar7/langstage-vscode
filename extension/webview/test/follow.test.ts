// gh #210: the transcript keeps following unless the reader scrolled up: `npm test`.
import { test } from 'node:test';
import * as assert from 'node:assert/strict';
import { nextStick } from '../state/follow';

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
