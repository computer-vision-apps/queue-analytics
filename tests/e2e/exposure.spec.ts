import { expect, test } from '@playwright/test';
import { z } from 'zod';
import { observedEventSchema } from '../../src/api/schemas';
import { openSection } from './helpers';

test('[MEM-02] [MEM-05] [DWL-01] observes a stationary queue through exposure drift', async ({ page }) => {
  await page.goto('/');
  await openSection(page, 'Queue setup');
  await page.getByLabel('Queue name').fill('Exposure drift QA');
  await page.getByLabel('Synthetic clip').selectOption('development_exposure');
  await page.getByRole('combobox', { name: 'Detector', exact: true }).selectOption('exposure_frozen');
  await page.getByRole('button', { name: 'Save queue' }).click();
  await expect(page.getByRole('heading', { name: 'Monitor', level: 1 })).toBeVisible();
  await page.getByLabel('Playback speed').selectOption('4');
  await page.getByRole('button', { name: 'Start counting' }).click();
  await expect(page.getByText('Clip complete', { exact: true })).toBeVisible({ timeout: 20_000 });

  const metrics = page.locator('dl.metric-grid');
  for (const [name, value] of [
    ['Estimated joins', '2'],
    ['Estimated reached till', '1'],
    ['Estimated side exits', '0'],
    ['Estimated lost tracks', '1'],
    ['Completed track samples', '1'],
  ] as const) {
    const metric = metrics.locator('.metric').filter({ has: page.getByText(name, { exact: true }) });
    await expect(metric.locator('dd')).toHaveText(value);
  }

  const run = new URL(page.url()).searchParams.get('run');
  if (!run) throw new Error('Expected a completed run in the URL');
  const response = await page.request.get(`/api/v1/queue-runs/${run}/events`);
  await expect(response).toBeOK();
  const { items } = z.object({ items: z.array(observedEventSchema) }).parse(await response.json());
  expect(items.map((event) => event.outcome)).toEqual([
    'ENTERED_QUEUE', 'ENTERED_QUEUE', 'LOST', 'REACHED_SERVICE',
  ]);
  expect(items.slice(0, 3).map((event) => event.dwellSeconds)).toEqual([null, null, null]);
  expect(items[3]?.dwellSeconds).toBeGreaterThan(0);

  await openSection(page, 'History');
  const history = page.getByRole('table');
  for (const second of [7, 8, 9, 10, 11, 12]) {
    const time = `0:${String(second).padStart(2, '0')}`;
    const row = history.getByRole('row').filter({ has: page.getByRole('cell', { name: time, exact: true }) });
    await expect(row.getByRole('cell').nth(1)).toHaveText('2');
  }
});
