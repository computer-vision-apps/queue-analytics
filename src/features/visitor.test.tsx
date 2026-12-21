import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { App } from '../App';
import { renderWithContent } from '../test/helpers';
import { error, json, queue, run, stubApp, summary } from '../test/queueFixtures';

beforeEach(() => history.replaceState(null, '', '/'));
afterEach(() => vi.unstubAllGlobals());

const meta = (changes: Record<string, unknown> = {}) => () => json({
  mode: 'demo', webcamEnabled: false, maxUploadBytes: 200_000_000, maxClipSeconds: 120,
  uploadTtlSeconds: 1800, uploadsEnabled: true, runRetentionSeconds: 1800, banner: true, ...changes,
});
const file = new File([new Uint8Array([0, 0, 0, 20, 102, 116, 121, 112])], 'queue.mp4', { type: 'video/mp4' });
type Spy = ReturnType<typeof stubApp>;

const calls = (spy: Spy, request: string) => spy.mock.calls.filter(
  ([url, init]) => [init?.method ?? 'GET', new URL(String(url), 'http://localhost').pathname].join(' ') === request,
);
const keys = (spy: Spy, request: string) => calls(spy, request)
  .map(([, init]) => (init?.headers as Record<string, string> | undefined)?.['Idempotency-Key'] ?? '');
const accepted = (data: unknown, replayed: boolean): Response => new Response(JSON.stringify(data), {
  status: 202, headers: replayed ? { 'idempotency-replayed': 'true' } : {},
});

async function openEditor(user: ReturnType<typeof userEvent.setup>): Promise<void> {
  await user.click(screen.getByRole('button', { name: 'Queue setup' }));
  await screen.findByLabelText('Queue name');
}

it('opens a visitor session before it asks for any visitor data', async () => {
  const spy = stubApp();
  renderWithContent(<App />);
  await screen.findByRole('option', { name: 'Lane one' });
  const order = spy.mock.calls.map(([url]) => String(url));
  expect(order.indexOf('/api/v1/session')).toBeGreaterThanOrEqual(0);
  expect(order.indexOf('/api/v1/session')).toBeLessThan(order.indexOf('/api/v1/queues'));
  expect(order.indexOf('/api/v1/session')).toBeLessThan(order.indexOf('/api/v1/catalog'));
});

it('when the session ends, drops the old selection, opens a new session and says so', async () => {
  history.replaceState(null, '', '/?run=run-1');
  let refused = false;
  const spy = stubApp({ overrides: {
    'GET /api/v1/meta': meta(),
    'GET /api/v1/queue-runs/run-1/summary': () => {
      if (refused) return json(summary);
      refused = true;
      return error('session_expired', 401);
    },
  } });
  renderWithContent(<App />);
  expect(await screen.findByText(/Your demo session ended/)).toBeVisible();
  await waitFor(() => expect(calls(spy, 'POST /api/v1/session')).toHaveLength(2));
  await waitFor(() => expect(location.search).toBe(''));
  expect(screen.getByLabelText('Run')).toHaveValue('');
});

it('stops and offers a retry when the new session is refused as well', async () => {
  const spy = stubApp({ overrides: {
    'GET /api/v1/queues': () => error('session_required', 401),
  } });
  renderWithContent(<App />);
  expect(await screen.findByRole('button', { name: 'Open a new session' })).toBeVisible();
  expect(calls(spy, 'POST /api/v1/session').length).toBeLessThanOrEqual(4);
});

it('explains a saved link to a run that is not in this session', async () => {
  history.replaceState(null, '', '/?run=someone-else');
  stubApp({ overrides: {
    'GET /api/v1/meta': meta(),
    'GET /api/v1/queue-runs/someone-else/summary': () => error('not_found', 404),
  } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  expect(await screen.findByText(/isn't available in your session/)).toBeVisible();
  expect(await screen.findByRole('button', { name: 'Try demo' })).toBeEnabled(); // not a dead end
  await user.click(screen.getByRole('button', { name: 'Clear selection' }));
  expect(location.search).toBe('');
  expect(screen.queryByText(/isn't available in your session/)).toBeNull();
});

it('sends no file while the server settings are unverified, then states where it goes and for how long', async () => {
  let healthy = false;
  const spy = stubApp({ overrides: {
    'GET /api/v1/meta': () => (healthy ? meta()() : error('storage_unavailable', 503)),
  } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await openEditor(user);
  expect(await screen.findByText(/Uploads are off until the server settings load/)).toBeVisible();
  expect(screen.queryByLabelText(/Upload local clip/)).toBeNull();
  expect(calls(spy, 'POST /api/v1/uploads')).toHaveLength(0);

  healthy = true;
  await user.click(screen.getByRole('button', { name: 'Check settings again' }));
  const input = await screen.findByLabelText(/Upload local clip/);
  const notice = screen.getByText(/The file is sent to localhost.* 30 minutes/);
  expect(notice.compareDocumentPosition(input) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.getByText(/Don't upload private video\./)).toBeVisible();
  expect(calls(spy, 'POST /api/v1/uploads')).toHaveLength(0);
  await user.upload(input, file);
  await waitFor(() => expect(calls(spy, 'POST /api/v1/uploads')).toHaveLength(1));
});

it('offers no file input when the demo does not accept uploads', async () => {
  const spy = stubApp({ overrides: { 'GET /api/v1/meta': meta({ uploadsEnabled: false }) } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await openEditor(user);
  expect(await screen.findByText(/doesn't accept uploads/)).toBeVisible();
  expect(screen.queryByLabelText(/Upload local clip/)).toBeNull();
  expect(screen.getByRole('region', { name: 'Public demo notice' })).toHaveTextContent(/Uploads are off/);
  expect(calls(spy, 'POST /api/v1/uploads')).toHaveLength(0);
});

it('reuses the same intent after a lost reply, says the run had started, and keeps later runs new', async () => {
  let attempt = 0;
  const spy = stubApp({ overrides: { 'POST /api/v1/queue-runs': () => {
    attempt += 1;
    if (attempt === 1) throw new TypeError('connection lost');
    return accepted(run, attempt === 2);
  } } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await screen.findByRole('option', { name: 'Lane one' });
  await user.selectOptions(screen.getByLabelText('Queue configuration'), queue.id);
  await screen.findByRole('heading', { name: 'Lane one' });
  const start = screen.getByRole('button', { name: 'Start counting' });
  await user.click(start);
  expect(await screen.findByText(/could not be reached/)).toBeVisible();
  await user.click(start);
  expect(await screen.findByText(/had already started/)).toBeVisible();
  await waitFor(() => expect(start).toBeEnabled());
  await user.click(start);
  await waitFor(() => expect(screen.queryByText(/had already started/)).toBeNull());
  const [first, retry, next] = keys(spy, 'POST /api/v1/queue-runs');
  expect(first).toMatch(/^[A-Za-z0-9._:-]{8,80}$/);
  expect(retry).toBe(first);
  expect(next).not.toBe(first);
});

it('keeps the demo intent across a reload, so retrying creates one queue and one run', async () => {
  let attempt = 0;
  const overrides = { 'POST /api/v1/queue-runs': () => {
    attempt += 1;
    if (attempt === 1) throw new TypeError('connection lost');
    return accepted(run, true);
  } };
  const user = userEvent.setup();
  const before = stubApp({ noQueues: true, overrides });
  const page = renderWithContent(<App />);
  await user.click(await screen.findByRole('button', { name: 'Try demo' }));
  expect(await screen.findByText(/could not be reached/)).toBeVisible();
  page.unmount();

  const after = stubApp({ noQueues: true, overrides });
  renderWithContent(<App />);
  await user.click(await screen.findByRole('button', { name: 'Try demo' }));
  expect(await screen.findByText(/had already started/)).toBeVisible();
  expect(keys(after, 'POST /api/v1/queues')).toEqual(keys(before, 'POST /api/v1/queues'));
  expect(keys(after, 'POST /api/v1/queue-runs')).toEqual(keys(before, 'POST /api/v1/queue-runs'));
  expect(keys(after, 'POST /api/v1/queues')[0]).not.toBe('');
});

it('starts a fresh intent after the server refuses a request outright', async () => {
  let attempt = 0;
  const spy = stubApp({ overrides: { 'POST /api/v1/queue-runs': () => {
    attempt += 1;
    return attempt === 1 ? error('conflict', 409) : accepted(run, false);
  } } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await screen.findByRole('option', { name: 'Lane one' });
  await user.selectOptions(screen.getByLabelText('Queue configuration'), queue.id);
  await screen.findByRole('heading', { name: 'Lane one' });
  await user.click(screen.getByRole('button', { name: 'Start counting' }));
  await screen.findByRole('alert');
  await user.click(screen.getByRole('button', { name: 'Start counting' }));
  await waitFor(() => expect(keys(spy, 'POST /api/v1/queue-runs')).toHaveLength(2));
  const [first, second] = keys(spy, 'POST /api/v1/queue-runs');
  expect(second).not.toBe(first);
});

it('describes uploads, forecasts and retention as the app really handles them', async () => {
  stubApp({ overrides: { 'GET /api/v1/meta': meta() } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await user.click(screen.getByRole('button', { name: 'Privacy & limits' }));
  expect(await screen.findByText(/private to this browser session/)).toBeVisible();
  expect(screen.queryByText(/local workspace\./)).toBeNull();
  expect(screen.getByText(/stored on its disk for up to 30 minutes/)).toBeVisible();
  const limits = screen.getByRole('heading', { name: 'What the estimates can show' }).nextElementSibling;
  expect(limits).toHaveTextContent(/wait forecast appears only/);
  expect(limits).not.toHaveTextContent(/Store footage.*wait forecasts are outside/);
});

it('claims no retention period it has not verified', async () => {
  stubApp({ overrides: { 'GET /api/v1/meta': () => error('storage_unavailable', 503) } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await user.click(screen.getByRole('button', { name: 'Privacy & limits' }));
  expect(await screen.findByText(/storage period isn't known yet/)).toBeVisible();
  expect(screen.queryByText(/30 minutes/)).toBeNull();
});

it('says why a session could not be opened, and opens one when asked', async () => {
  let healthy = false;
  stubApp({ overrides: { 'POST /api/v1/session': () => (healthy
    ? json({ visitorId: 'v2', expiresAt: '2026-12-13T10:00:00Z' })
    : error('storage_unavailable', 503)) } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  expect(await screen.findByText(/Local storage is unavailable/)).toBeVisible();
  expect(screen.queryByRole('option', { name: 'Lane one' })).toBeNull();
  healthy = true;
  await user.click(screen.getByRole('button', { name: 'Open a new session' }));
  expect(await screen.findByRole('option', { name: 'Lane one' })).toBeInTheDocument();
});

it('loads again after the operator asks for a new session that the server then accepts', async () => {
  let accept = false;
  stubApp({ overrides: {
    'GET /api/v1/queues': () => (accept ? json([queue]) : error('session_required', 401)),
  } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  const retry = await screen.findByRole('button', { name: 'Open a new session' });
  expect(screen.getByText(/needs cookies/)).toBeVisible();
  accept = true;
  await user.click(retry);
  expect(await screen.findByRole('option', { name: 'Lane one' })).toBeInTheDocument();
});

it('opens sessions one tab at a time where the browser can', async () => {
  const request = vi.fn((_name: string, task: () => Promise<unknown>) => task());
  Object.defineProperty(navigator, 'locks', { configurable: true, value: { request } });
  try {
    stubApp();
    renderWithContent(<App />);
    await screen.findByRole('option', { name: 'Lane one' });
    expect(request).toHaveBeenCalledWith('queue-analytics.session', expect.any(Function));
  } finally {
    Reflect.deleteProperty(navigator, 'locks');
  }
});

it('shows that upload permission is still being checked, without a file input', async () => {
  const spy = stubApp();
  const answer = spy.getMockImplementation();
  spy.mockImplementation((input, init) => (String(input) === '/api/v1/meta'
    ? new Promise<Response>(() => undefined)
    : (answer?.(input, init) ?? Promise.resolve(error('not_found', 404)))));
  const user = userEvent.setup();
  renderWithContent(<App />);
  await openEditor(user);
  expect(screen.getByText(/Checking whether uploads are allowed/)).toBeVisible();
  expect(screen.queryByLabelText(/Upload local clip/)).toBeNull();
});

it('says on the privacy page when uploads are switched off', async () => {
  stubApp({ overrides: { 'GET /api/v1/meta': meta({ uploadsEnabled: false }) } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await user.click(screen.getByRole('button', { name: 'Privacy & limits' }));
  expect(await screen.findByText(/does not accept uploads; only the built-in samples/)).toBeVisible();
});

it('replaces the session once when several requests are refused together', async () => {
  let refusals = 0;
  const refuseOnce = (data: unknown) => () => {
    refusals += 1;
    return refusals <= 3 ? error('session_expired', 401) : json(data);
  };
  const spy = stubApp({ overrides: {
    'GET /api/v1/catalog': refuseOnce([]),
    'GET /api/v1/queues': refuseOnce([queue]),
    'GET /api/v1/queue-runs': refuseOnce([run]),
  } });
  renderWithContent(<App />);
  expect(await screen.findByRole('option', { name: 'Lane one' })).toBeInTheDocument();
  expect(calls(spy, 'POST /api/v1/session')).toHaveLength(2);
});

it.each([
  ['succeeds', () => json({ visitorId: null, expiresAt: null })],
  ['fails', () => error('storage_unavailable', 503)],
])('ignores a session reply that %s after the page has gone', async (_outcome, reply) => {
  let answer: (response: Response) => void = () => undefined;
  const spy = stubApp();
  const normal = spy.getMockImplementation();
  spy.mockImplementation((input, init) => (String(input) === '/api/v1/session'
    ? new Promise<Response>((resolve) => { answer = resolve; })
    : (normal?.(input, init) ?? Promise.resolve(error('not_found', 404)))));
  const page = renderWithContent(<App />);
  await waitFor(() => expect(calls(spy, 'POST /api/v1/session')).toHaveLength(1));
  page.unmount();
  answer(reply());
  await Promise.resolve();
  expect(calls(spy, 'GET /api/v1/queues')).toHaveLength(0);
});
