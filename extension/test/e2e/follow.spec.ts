// gh #210: the panel keeps the conversation's end on screen, so an approval card
// never lands below the view while the box says "Answer the request above".
import { expect, test } from '@playwright/test';
import { Relay } from '../harness/relay';

for (const rep of [1, 2, 3])
  test(`the approval card ends up on screen (#${rep})`, async ({ page }) => {
    test.setTimeout(180_000);
    const r = new Relay(page, { agent: 'demo' });
    await r.open();
    await expect(page.getByRole('status').filter({ hasText: 'Ready' })).toBeVisible();
    await page.getByLabel('Message').focus();
    for (const m of ['use a tool', 'use a tool', 'use a tool', 'use a tool', 'use a tool', 'ask me first']) {
      const n = r.frames('turn_end').length;
      await page.keyboard.type(m);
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
