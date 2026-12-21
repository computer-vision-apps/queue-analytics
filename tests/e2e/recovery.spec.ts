import { execFile, spawn, type ChildProcess } from 'node:child_process';
import { mkdir, mkdtemp } from 'node:fs/promises';
import { once } from 'node:events';
import { resolve } from 'node:path';
import { promisify } from 'node:util';
import { z } from 'zod';
import { expect, test, type APIRequestContext } from '@playwright/test';

const origin = 'http://127.0.0.1:8022';
const run = promisify(execFile);

async function ready(): Promise<boolean> {
  try {
    return (await fetch(origin + '/health/ready', { signal: AbortSignal.timeout(500) })).ok;
  } catch {
    return false;
  }
}

function start(data: string): ChildProcess {
  const python = resolve(process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
  return spawn(python, ['-m', 'queue_analytics'], {
    windowsHide: true,
    stdio: 'ignore',
    env: { ...process.env, PYTHONPATH: resolve('backend/src'), QUEUE_ANALYTICS_PORT: '8022',
      QUEUE_ANALYTICS_DATA_DIR: data, QUEUE_ANALYTICS_STATIC_DIR: 'dist' },
  });
}

async function kill(server: ChildProcess): Promise<void> {
  if (!server.pid || server.exitCode !== null || server.signalCode !== null) return;
  // Windows can report a disappearing tree member while the owned process is already exiting.
  // The caller also checks that the server stopped listening before restarting it.
  const exited = once(server, 'exit', { signal: AbortSignal.timeout(8000) });
  if (process.platform === 'win32') {
    const request = run('taskkill.exe', ['/PID', String(server.pid), '/T', '/F'], { windowsHide: true, timeout: 5000 })
      .catch((error: unknown) => error);
    const [result, processExit] = await Promise.allSettled([request, exited]);
    if (processExit.status === 'rejected') {
      throw new Error('The owned server process could not be terminated', {
        cause: result.status === 'fulfilled' ? result.value : processExit.reason,
      });
    }
  } else {
    server.kill('SIGKILL');
    await exited;
  }
}

test('[REL-01] [OV-03] server killed while a live page stays open', async ({ page }) => {
  expect(await ready()).toBe(false);
  await mkdir('.tmp', { recursive: true });
  const data = await mkdtemp(resolve('.tmp', 'crash-'));
  let server = start(data);
  try {
    await expect.poll(ready, { timeout: 15_000 }).toBe(true);
    await page.goto(origin);
    await page.getByRole('button', { name: 'Queue setup' }).click();
    await page.getByLabel('Queue name').fill('Recovery QA');
    await page.getByRole('combobox', { name: 'Detector', exact: true }).selectOption('frozen');
    await page.getByRole('button', { name: 'Save queue' }).click();
    await page.getByLabel('Playback speed').selectOption('1');
    await page.getByRole('button', { name: 'Start counting' }).click();
    await expect(page.getByText('Live', { exact: true })).toBeVisible({ timeout: 10_000 });
    const run = new URL(page.url()).searchParams.get('run');
    if (!run) throw new Error('Expected an active run in the URL');
    const base = origin + '/api/v1/queue-runs/' + run;
    const firstJoin = await captureJoin(page.request, base);
    const elapsed = Date.now();
    await kill(server);
    await expect.poll(ready, { timeout: 2_000 }).toBe(false);
    const stale = page.getByRole('status').filter({ has: page.getByText('Stale', { exact: true }) });
    await expect(stale).toBeVisible({ timeout: 8_000 });
    expect(Date.now() - elapsed).toBeLessThan(9_000);
    server = start(data);
    await expect.poll(ready, { timeout: 15_000 }).toBe(true);
    await expect(page.getByRole('button', { name: 'Resume run' })).toBeVisible({ timeout: 20_000 });
    await page.getByRole('button', { name: 'Resume run' }).click();
    await expect(page.getByText('Clip complete', { exact: true })).toBeVisible({ timeout: 26_000 });
    const summary = await page.request.get(base + '/summary');
    expect(await summary.json()).toMatchObject({ joinCount: 2, sampleCount: 2,
      departCount: { reachedService: 2, leftUnserved: 0, lost: 0 } });
    expect(await captureJoin(page.request, base)).toBe(firstJoin);
    const events = await page.request.get(base + '/events');
    expect(await events.json()).toMatchObject({ items: [
      { outcome: 'ENTERED_QUEUE' }, { outcome: 'REACHED_SERVICE' },
      { outcome: 'ENTERED_QUEUE' }, { outcome: 'REACHED_SERVICE' },
    ] });
  } finally {
    await kill(server);
    await expect.poll(ready, { timeout: 4_000 }).toBe(false);
  }
});

async function captureJoin(request: APIRequestContext, base: string): Promise<string> {
  const schema = z.object({ items: z.array(z.object({ eventId: z.string(), outcome: z.string() })) });
  let first = '';
  await expect.poll(async () => {
    const response = await request.get(base + '/events');
    const events = schema.parse(await response.json());
    first = events.items.find((item) => item.outcome === 'ENTERED_QUEUE')?.eventId ?? '';
    return first;
  }, { timeout: 8000 }).not.toBe('');
  return first;
}
