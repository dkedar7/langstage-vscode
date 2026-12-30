// gh #210: the panel keeps the conversation's end on screen, so an approval card
// never lands below the view while the box says "Answer the request above".
import { expect, test } from '@playwright/test';
import { FIXTURE_AGENT, Relay } from '../harness/relay';

// A retry would hide the timing-dependent failures these tests are for (gh #219).
test.describe.configure({ retries: 0 });

for (const rep of [1, 2, 3])
  test(`the approval card ends up on screen (#${rep})`, async ({ page }) => {
    test.setTimeout(180_000);
    const r = new Relay(page, { agent: 'demo' });
    await r.open();
    await expect(page.getByRole('status').filter({ hasText: 'Ready' })).toBeVisible({ timeout: 90_000 });
    await page.getByLabel('Message').focus();
    for (const m of ['use a tool', 'use a tool', 'use a tool', 'use a tool', 'use a tool', 'ask me first']) {
      const n = r.frames('turn_end').length;
      await page.keyboard.type(m);
      // Enter does nothing until the panel has shown the last turn's end.
      await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeEnabled();
      await page.keyboard.press('Enter');
      await expect.poll(() => r.frames('turn_end').length).toBeGreaterThan(n);
      await page.waitForTimeout(300);
    }
    await expect(page.getByRole('button', { name: 'Approve' })).toBeInViewport();
    const gap = await page
      .locator('.ls-transcript')
      .evaluate((e) => e.scrollHeight - e.scrollTop - e.clientHeight);
    r.close();
    expect(gap).toBeLessThan(40);
  });

// gh #219: the last answer can be given well above the end of a tall card.
test('answering from higher up follows what comes next', async ({ page }) => {
  const r = new Relay(page, { agent: FIXTURE_AGENT });
  await r.open();
  await expect(page.getByRole('status').filter({ hasText: 'Ready' })).toBeVisible({ timeout: 90_000 });
  await page.getByLabel('Message').fill('tall actions');
  await page.getByLabel('Message').press('Enter');
  const c = page.getByRole('group', { name: 'Approval request' }).last();
  for (const name of ['sixth', 'fifth', 'fourth', 'third', 'second'])
    await c.getByRole('group', { name: new RegExp(name) }).getByRole('button', { name: 'Approve' }).click();
  const first = c.getByRole('group', { name: /first/ }).getByRole('button', { name: 'Approve' });
  await page.locator('.ls-transcript').hover();
  await page.mouse.wheel(0, -5000);
  await expect.poll(() => page.locator('.ls-transcript').evaluate((e) => e.scrollTop)).toBe(0);
  await first.scrollIntoViewIfNeeded();
  await first.click();
  await expect(page.locator('.ls-msg-assistant').last()).toContainText('All six done.');
  await expect(page.getByText('All six done.')).toBeInViewport({ timeout: 5_000 });
  r.close();
});
