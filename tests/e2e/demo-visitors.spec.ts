import { spawn, type ChildProcess } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp } from 'node:fs/promises';
import { resolve } from 'node:path';
import { expect, test, type Browser, type Page } from '@playwright/test';
import { sessionSchema } from '../../src/api/schemas';
import { expectNoAxeViolations, expectNoHorizontalScroll, openSection } from './helpers';

// A public-demo server of its own, on the app's API port, with a new database for every run.
const origin = 'http://127.0.0.1:8020';
const clip = resolve('samples/orderly.mp4'); // generated, synthetic footage
let server: ChildProcess;

async function ready(): Promise<boolean> {
  try {
    return (await fetch(origin + '/health/ready', { signal: AbortSignal.timeout(500) })).ok;
  } catch {
    return false;
  }
}

test.beforeAll(async () => {
  expect(await ready(), 'port 8020 must be free').toBe(false);
  await mkdir('.tmp', { recursive: true });
  const data = await mkdtemp(resolve('.tmp', 'demo-'));
  const python = resolve(process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
  server = spawn(python, ['-m', 'queue_analytics'], {
    windowsHide: true,
    stdio: 'ignore',
    env: {
      ...process.env, PYTHONPATH: resolve('backend/src'), QUEUE_ANALYTICS_MODE: 'demo',
      QUEUE_ANALYTICS_HOST: '127.0.0.1', QUEUE_ANALYTICS_PORT: '8020', QUEUE_ANALYTICS_DATA_DIR: data,
      QUEUE_ANALYTICS_STATIC_DIR: 'dist', QUEUE_ANALYTICS_DEMO_UPLOADS: '1',
      QUEUE_ANALYTICS_DEMO_RATE_LIMIT_REQUESTS: '1000',
    },
  });
  await expect.poll(ready, { timeout: 20_000 }).toBe(true);
});

test.afterEach(async ({ browser }) => {
  await Promise.all(browser.contexts().map((context) => context.close()));
});

test.afterAll(async () => {
  if (server.exitCode !== null) return;
  const exited = once(server, 'exit');
  server.kill();
  await exited;
});

async function profile(browser: Browser, width = 1440): Promise<Page> {
  const context = await browser.newContext({ viewport: { width, height: 900 } });
  return context.newPage();
}

async function runDemo(page: Page): Promise<string> {
  await page.getByRole('button', { name: 'Try demo', exact: true }).click();
  await expect(page.getByText('Clip complete', { exact: true })).toBeVisible({ timeout: 40_000 });
  return new URL(page.url()).searchParams.get('run') ?? '';
}

async function total(page: Page, path: string): Promise<number> {
  return ((await (await page.request.get(origin + path)).json()) as unknown[]).length;
}

const options = (page: Page, label: string) => page.getByLabel(label).locator('option');

test('two fresh tabs of one profile open the same visitor session', async ({ browser }) => {
  const first = await profile(browser);
  const second = await first.context().newPage();
  const opened = [first, second].map((page) => page.waitForResponse((response) =>
    response.url().endsWith('/api/v1/session') && response.status() === 200));
  await Promise.all([first.goto(origin), second.goto(origin)]);
  const [initial, concurrent] = await Promise.all(opened.map(async (response) =>
    sessionSchema.parse(await (await response).json())));
  expect(initial?.visitorId).toMatch(/^[0-9a-f]{32}$/);
  expect(concurrent?.visitorId).toBe(initial?.visitorId);
  await runDemo(first);
  await second.reload();
  await expect(options(second, 'Run')).toHaveCount(2);
});

test('two visitors use their own work and never see each other\'s [SEC-04]', async ({ browser }) => {
  const first = await profile(browser);
  const second = await profile(browser, 320);
  await first.goto(origin);
  await second.goto(origin);
  await expect(options(first, 'Run')).toHaveCount(1);
  await expect(options(second, 'Run')).toHaveCount(1);

  await openSection(first, 'Queue setup');
  const uploaded = first.waitForResponse((r) => r.url().endsWith('/api/v1/uploads'));
  await first.getByLabel('Upload local clip (.mp4 or .webm)').setInputFiles(clip);
  expect((await uploaded).status()).toBe(201);
  const catalog = (await (await first.request.get(origin + '/api/v1/catalog')).json()) as { id: string }[];
  const clipId = catalog.find((item) => item.id.startsWith('up_'))?.id ?? '';
  expect(clipId).toMatch(/^up_/);
  await first.getByLabel('Queue name').fill('Private lane of visitor A');
  await first.getByRole('combobox', { name: 'Detector', exact: true }).selectOption('frozen');
  await first.getByRole('button', { name: 'Save queue' }).click();
  await first.getByLabel('Playback speed').selectOption('32');
  await first.getByRole('button', { name: 'Start counting' }).click();
  await expect(first.getByText('Clip complete', { exact: true })).toBeVisible({ timeout: 40_000 });
  const run = new URL(first.url()).searchParams.get('run') ?? '';
  expect(run).toMatch(/^[0-9a-f]{32}$/);

  await second.reload();
  await expect(options(second, 'Queue configuration')).toHaveCount(1);
  await expect(options(second, 'Run')).toHaveCount(1);
  await openSection(second, 'Queue setup');
  await expect(second.getByLabel('Clip source').locator(`option[value="${clipId}"]`)).toHaveCount(0);
  await expect(second.getByLabel('Clip source').locator('option[value="orderly"]')).toHaveCount(1);
  await expectNoHorizontalScroll(second);
  await expectNoAxeViolations(second);

  // The link A saved, opened by B: an explanation, and nothing of A's.
  await second.goto(`${origin}/?run=${run}`);
  await expect(second.getByText(/isn't available in your session/)).toBeVisible();
  await expect(second.getByText('Private lane of visitor A')).toHaveCount(0);
  await expectNoHorizontalScroll(second);
  await expectNoAxeViolations(second);
  for (const path of [`/api/v1/queue-runs/${run}/export.csv`, `/api/v1/queue-runs/${run}/overlay`]) {
    expect((await second.request.get(origin + path)).status()).toBe(404);
  }
  expect((await second.request.get(`${origin}/api/v1/catalog/${clipId}/video`,
    { headers: { Range: 'bytes=0-31' } })).status()).toBe(422);
  expect((await second.request.delete(`${origin}/api/v1/queue-runs/${run}`)).status()).toBe(404);

  await second.goto(origin);
  await runDemo(second);
  await expect(options(second, 'Run')).toHaveCount(2);
  await first.reload();
  await expect(first.getByText('Clip complete', { exact: true })).toBeVisible();
  await expect(options(first, 'Run')).toHaveCount(2);
  expect((await first.request.get(`${origin}/api/v1/catalog/${clipId}/frame.jpg`)).status()).toBe(200);
});

test('a session that ended is explained, including from a saved link [SEC-05]', async ({ browser }) => {
  const page = await profile(browser, 390);
  await page.goto(origin);
  const run = await runDemo(page);
  await page.context().clearCookies();
  await page.goto(`${origin}/?run=${run}`);
  await expect(page.getByText(/isn't available in your session/)).toBeVisible();
  await expect(options(page, 'Run')).toHaveCount(1);
  await expect(options(page, 'Queue configuration')).toHaveCount(1);

  await runDemo(page);
  // The cookie stops being valid while the page stays open.
  await page.context().addCookies([{ name: 'qa_visitor', value: 'x'.repeat(43), url: origin }]);
  await openSection(page, 'History');
  await expect(page.getByText(/Your demo session ended/)).toBeVisible();
  await expect(options(page, 'Run')).toHaveCount(1);
  await openSection(page, 'Monitor');
  await runDemo(page);
});

test('no file leaves the browser until the server settings are verified [SEC-06]', async ({ browser }) => {
  const page = await profile(browser, 320);
  const sent: string[] = [];
  page.on('request', (request) => { if (request.url().endsWith('/api/v1/uploads')) sent.push(request.method()); });
  await page.route('**/api/v1/meta', (route) => route.fulfill({
    status: 503, contentType: 'application/json',
    body: JSON.stringify({ error: { code: 'storage_unavailable', message: 'down', correlationId: 'test' } }),
  }));
  await page.goto(origin);
  await openSection(page, 'Queue setup');
  await expect(page.getByLabel('Queue name')).toBeVisible();
  const picker = page.getByLabel('Upload local clip (.mp4 or .webm)');
  if (await picker.count()) await picker.setInputFiles(clip);
  await page.waitForTimeout(1_000); // time enough for a transfer to begin, if the app were going to start one
  expect(sent).toEqual([]);
  await expect(picker).toHaveCount(0);
  await expect(page.getByText(/Uploads are off until the server settings load/)).toBeVisible();
  await expectNoHorizontalScroll(page);
  await expectNoAxeViolations(page);

  await page.unroute('**/api/v1/meta');
  await page.getByRole('button', { name: 'Check settings again' }).press('Enter');
  await expect(page.getByText(/The file is sent to 127\.0\.0\.1:8020.*30 minutes/)).toBeVisible();
  await expect(page.getByRole('region', { name: 'Public demo notice' })).toBeVisible();
  expect(sent).toEqual([]);
  await picker.setInputFiles(clip);
  await expect.poll(() => sent).toEqual(['POST']);
});

test('a demo start whose reply was lost is reconciled, and new runs stay possible [REL-05]', async ({ browser }) => {
  const page = await profile(browser);
  await page.goto(origin);
  let dropped = 0;
  await page.route('**/api/v1/queue-runs', async (route) => {
    if (route.request().method() !== 'POST' || dropped > 0) return route.continue();
    const reply = await route.fetch();
    expect(reply.status()).toBe(202);
    dropped += 1;
    return route.abort('connectionreset');
  });
  await page.getByRole('button', { name: 'Try demo', exact: true }).click();
  await expect(page.getByText(/could not be reached/)).toBeVisible();

  await page.reload();
  const run = await runDemo(page);
  expect(run).toMatch(/^[0-9a-f]{32}$/);
  expect(await total(page, '/api/v1/queues')).toBe(1);
  expect(await total(page, '/api/v1/queue-runs')).toBe(1);
  await expect(page.getByText(/had already started/)).toBeVisible();
  const metric = (name: string) => page.locator('.metric').filter({ has: page.getByText(name, { exact: true }) })
    .locator('dd');
  await expect(metric('Estimated joins')).toHaveText('2');
  await expect(metric('Estimated reached till')).toHaveText('2');
  await expect(metric('Estimated lost tracks')).toHaveText('0');
  await expect(metric('Observed dwell median estimate')).toHaveText('4.2 s');

  await page.getByRole('button', { name: 'Start counting' }).press('Enter');
  await expect.poll(() => total(page, '/api/v1/queue-runs')).toBe(2);
  await expect.poll(() => total(page, '/api/v1/queues')).toBe(1);
  await expect(page.getByText(/had already started/)).toHaveCount(0);
});
