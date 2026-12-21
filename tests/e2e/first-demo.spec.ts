import { readFile } from 'node:fs/promises';
import { expect, test } from '@playwright/test';
import { queueSchema } from '../../src/api/schemas';
import { DEFAULT_SHAPE } from '../../src/features/geometry';
import { expectNoHorizontalScroll, openSection } from './helpers';

test('a fresh workspace runs Orderly checkout from video and exports its observed counts', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.setViewportSize({ width: 320, height: 900 });
  await page.goto('/');
  const demo = page.getByRole('button', { name: 'Try demo', exact: true });
  await expect(demo).toHaveCount(1);
  await expect(demo).toBeEnabled();
  await expectNoHorizontalScroll(page);
  await demo.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByText('Clip complete', { exact: true })).toBeVisible({ timeout: 30_000 });

  const metric = (name: string) => page.locator('.metric').filter({ has: page.getByText(name, { exact: true }) })
    .locator('dd');
  await expect(metric('Estimated joins')).toHaveText('2');
  await expect(metric('Estimated reached till')).toHaveText('2');
  await expect(metric('Estimated lost tracks')).toHaveText('0');
  await expect(metric('Completed track samples')).toHaveText('2');
  await expect(metric('Observed dwell median estimate')).toHaveText('4.2 s');
  await expectNoHorizontalScroll(page);

  await page.setViewportSize({ width: 1440, height: 900 });
  const overlay = page.getByRole('region', { name: 'Overlay playback' });
  await expect(overlay.locator('canvas')).toBeVisible();
  const video = overlay.locator('video');
  await overlay.getByRole('button', { name: 'Play overlay', exact: true }).press('Enter');
  await expect.poll(() => video.evaluate((element: HTMLVideoElement) =>
    element.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA && !element.paused && element.currentTime > 1,
  )).toBe(true);
  await overlay.getByRole('button', { name: 'Pause overlay', exact: true }).press('Enter');
  const position = await video.evaluate((element: HTMLVideoElement) => element.currentTime);
  await overlay.getByRole('button', { name: 'Forward 0.5 s' }).press('Enter');
  await expect.poll(() => video.evaluate((element: HTMLVideoElement) =>
    element.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA && !element.seeking ? element.currentTime : 0,
  )).toBeGreaterThan(position);
  await expect(overlay.getByRole('table').getByText('Reached till', { exact: true })).toHaveCount(2);
  await openSection(page, 'History');
  const download = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Download aggregate CSV' }).press('Enter');
  const csv = await download;
  expect(csv.suggestedFilename()).toBe('queue-analytics.csv');
  const lines = (await readFile(await csv.path(), 'utf8')).trimEnd().split(/\r?\n/);
  const totals = [0, 0, 0, 0];
  for (const row of lines.slice(1)) {
    row.split(',').slice(-4).forEach((value, index) => { totals[index] = (totals[index] ?? 0) + Number(value); });
  }
  expect(totals).toEqual([2, 2, 0, 0]);
  await page.evaluate(() => { document.documentElement.style.zoom = '2'; });
  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});

test('an active run keeps its settings through edits, exports partial history, and supports another run', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Try demo', exact: true }).click();
  await expect(page.getByText('Clip complete', { exact: true })).toBeVisible({ timeout: 30_000 });
  await page.getByLabel('Playback speed').selectOption('1');
  await page.getByRole('button', { name: 'Start counting' }).click();
  await expect(page.getByRole('button', { name: 'Stop run' })).toBeVisible();
  const runningUrl = page.url();
  await openSection(page, 'Queue setup');
  await page.getByLabel('Queue name').fill('Revised orderly queue');
  await page.getByRole('button', { name: 'Save queue' }).click();
  await expect(page.getByRole('heading', { name: 'Revised orderly queue', exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Orderly checkout', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Stop run' }).click();
  await expect(page.getByText('Stopped by operator', { exact: true })).toBeVisible();
  await openSection(page, 'History');
  await expect(page.getByText(/recorded history so far/i)).toBeVisible();
  const csv = await page.request.get(await page.getByRole('link', { name: 'Download aggregate CSV' }).getAttribute('href') ?? '');
  expect(csv.headers()['cache-control']).toContain('no-store');
  expect((await csv.text()).split('\n')[0]).toContain('estimated_reached_till');
  await openSection(page, 'Monitor');
  await page.getByLabel('Playback speed').selectOption('32');
  await page.getByRole('button', { name: 'Start counting' }).click();
  await expect(page.getByText('Clip complete', { exact: true })).toBeVisible({ timeout: 30_000 });
  expect(page.url()).not.toBe(runningUrl);
  await page.reload();
  await expect(page.getByText('Clip complete', { exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Revised orderly queue', exact: true })).toBeVisible();
});

test('a saved queue stays editable with closed advanced settings and off-step legacy values', async ({ page }) => {
  const settings = { nmsIou: 0.51, confidence: 0.315, waitWindowSeconds: 64, frameStride: 3, tracker: 'sort' };
  const created = await page.request.post('/api/v1/queues', {
    data: { ...DEFAULT_SHAPE, sourceId: 'orderly', name: 'Existing queue', ...settings },
  });
  expect(created.status()).toBe(201);
  const path = created.headers().location;
  const { id } = queueSchema.parse(await created.json());
  await page.goto('/');
  await page.getByLabel('Queue configuration').selectOption(id);
  await openSection(page, 'Queue setup');
  await expect(page.getByLabel('Frame sampling stride')).toBeHidden();
  await page.getByLabel('Queue name').fill('Renamed queue');
  await page.getByRole('button', { name: 'Save queue' }).press('Enter');
  await expect(page.getByRole('heading', { name: 'Renamed queue', exact: true })).toBeVisible();
  expect(await (await page.request.get(path ?? '')).json()).toMatchObject({
    ...DEFAULT_SHAPE, ...settings, name: 'Renamed queue',
  });

  await openSection(page, 'Queue setup');
  const advanced = page.getByText('Advanced settings', { exact: true });
  await advanced.press('Enter');
  const stride = page.getByLabel('Frame sampling stride');
  await stride.fill('16');
  await advanced.press('Enter');
  await page.getByRole('button', { name: 'Save queue' }).press('Enter');
  await expect(stride).toBeVisible();
  await expect(stride).toBeFocused();
});
