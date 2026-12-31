import { expect, test, type Page } from '@playwright/test';
import { FIXTURE_AGENT, Relay } from '../harness/relay';

async function start(page: Page, agent: string): Promise<Relay> {
  const r = new Relay(page, { agent });
  await r.open();
  await expect(page.getByRole('status').filter({ hasText: 'Ready' })).toBeVisible({ timeout: 90_000 });
  return r;
}
async function send(page: Page, text: string): Promise<void> {
  await page.getByLabel('Message').fill(text);
  // Enter does nothing until the panel has shown the last turn's end.
  await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeEnabled();
  await page.getByLabel('Message').press('Enter');
}
const card = (page: Page) => page.getByRole('group', { name: 'Approval request' }).last();

test("a graph's own question is on its card (gh #221)", async ({ page }) => {
  const r = await start(page, FIXTURE_AGENT);
  await send(page, 'plain question');
  await expect(card(page)).toContainText('Send the refund?');
  await expect(card(page)).toContainText('40 EUR');
  await expect(card(page)).not.toContainText('an action');
  await card(page).getByRole('button', { name: 'Approve' }).click();
  await expect(page.locator('.ls-msg-assistant').last()).toContainText('Sent.');
  r.close();
});

test('answers survive a look at another conversation', async ({ page }) => {
  const r = await start(page, FIXTURE_AGENT);
  await send(page, 'two actions');
  await card(page).getByRole('group', { name: /delete_file/ }).getByRole('button', { name: 'Approve' }).click();
  await expect(card(page)).toContainText('1 of 2 answered');
  await page.getByRole('button', { name: 'New conversation' }).first().click();
  await expect(card(page)).toHaveCount(0);
  await page.getByRole('button', { name: 'Conversations', exact: true }).click();
  await page.getByRole('button', { name: 'two actions', exact: true }).click();
  await expect(card(page)).toContainText('1 of 2 answered');
  r.close();
});

test('opening Respond brings its button into view', async ({ page }) => {
  await page.setViewportSize({ width: 420, height: 600 });
  const r = await start(page, 'demo');
  for (const text of ['use a tool', 'use a tool', 'ask me first']) {
    const n = r.frames('turn_end').length;
    await send(page, text);
    await expect.poll(() => r.frames('turn_end').length).toBeGreaterThan(n);
  }
  await card(page).getByRole('button', { name: 'Respond…' }).click();
  await expect(page.getByRole('button', { name: 'Send response' })).toBeInViewport({ ratio: 1 });
  r.close();
});
