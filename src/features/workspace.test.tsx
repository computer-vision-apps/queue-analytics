import { fireEvent, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { App } from '../App';
import { renderWithContent } from '../test/helpers';
import { error, json, queue, run, stubApp, summary } from '../test/queueFixtures';

beforeEach(() => history.replaceState(null, '', '/'));
afterEach(() => vi.unstubAllGlobals());

it('[OV-01] shows the empty state and routes the operator to the editor', async () => {
  stubApp({ noQueues: true });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await user.click(screen.getByRole('button', { name: 'Set up a queue' }));
  expect(await screen.findByRole('heading', { name: 'Queue setup', level: 1 })).toHaveFocus();
  expect(await screen.findByLabelText('Queue name')).toHaveValue('');
});

it('[CFG-01] [CFG-04] edits points with the keyboard and handles a conflict before successful reload', async () => {
  let saves = 0;
  stubApp({ overrides: { 'PATCH /api/v1/queues/queue-1': () => {
    saves += 1;
    return saves === 1 ? error('version_conflict', 412) : json({ ...queue, version: 2 });
  } } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await screen.findByRole('option', { name: 'Lane one' });
  await user.selectOptions(screen.getByLabelText('Queue configuration'), queue.id);
  await user.click(screen.getByRole('button', { name: 'Queue setup' }));
  const position = within(await screen.findByRole('group', { name: 'Vertex 1' })).getByLabelText('X (%)');
  fireEvent.change(position, { target: { value: '25' } });
  fireEvent.blur(position);
  const [add] = screen.getAllByRole('button', { name: 'Add after' });
  if (!add) throw new Error('Add button is missing');
  await user.click(add);
  expect(screen.getByRole('group', { name: 'Vertex 5' })).toBeVisible();
  const [remove] = screen.getAllByRole('button', { name: 'Remove' });
  if (!remove) throw new Error('Remove button is missing');
  await user.click(remove);
  await user.click(screen.getByRole('button', { name: 'Reverse service direction' }));
  await user.click(screen.getByRole('button', { name: 'Save queue' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('A newer revision exists');
  await user.click(screen.getByRole('button', { name: 'Reload saved version' }));
  await user.click(screen.getByRole('button', { name: 'Save queue' }));
  expect(await screen.findByRole('heading', { name: 'Monitor', level: 1 })).toBeVisible();
});

it('[RUN-01] [OV-02] [OV-04] starts a run and pauses or resumes the annotated picture', async () => {
  const spy = stubApp();
  const user = userEvent.setup();
  renderWithContent(<App />);
  await screen.findByRole('option', { name: /^Lane one$/ });
  await user.selectOptions(screen.getByLabelText('Queue configuration'), queue.id);
  await screen.findByRole('heading', { name: 'Lane one' });
  await user.selectOptions(screen.getByLabelText('Playback speed'), '16');
  await user.click(screen.getByRole('button', { name: 'Start counting' }));
  expect(spy).toHaveBeenCalledWith('/api/v1/queue-runs', expect.objectContaining({
    method: 'POST', body: JSON.stringify({ queueId: queue.id, clipId: 'orderly', speed: 16 }),
  }));
  expect(await screen.findByText('Clip complete')).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Pause picture' }));
  expect(screen.getByRole('button', { name: 'Resume picture' })).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Resume picture' }));
  expect(screen.getByText(/Last usable frame:.*UTC/)).toBeVisible();
});

it('[LEN-02] stale readings hide current length and keep historical estimates', async () => {
  history.replaceState(null, '', '/?run=run-1');
  stubApp({ readings: { ...summary, freshness: 'stale', status: 'STOPPED' } });
  renderWithContent(<App />);
  const stale = await screen.findByText('Stale', { exact: true });
  expect(stale.closest('[role="status"]')).toHaveTextContent('Stale');
  const length = screen.getByText('Estimated queue length').parentElement;
  const joins = screen.getByText('Estimated joins').parentElement;
  expect(length).toHaveTextContent('—');
  expect(joins).toHaveTextContent('2');
});

it('[HIS-01] handles bounded history and takes the user to the table', async () => {
  history.replaceState(null, '', '/?run=run-1');
  stubApp();
  const user = userEvent.setup();
  renderWithContent(<App />);
  await user.click(screen.getByRole('button', { name: 'History' }));
  expect(await screen.findByRole('table')).toBeVisible();
  expect(screen.getByRole('img')).toHaveAccessibleName(/same values appear in the table/);
  expect(screen.getByRole('link', { name: 'Download aggregate CSV' })).toHaveAttribute('href',
    '/api/v1/queue-runs/run-1/export.csv');
});

it('[EVA-01] shows real-world test evaluation and labels synthetic fixtures separately', async () => {
  stubApp();
  const user = userEvent.setup();
  renderWithContent(<App />);
  await user.click(screen.getByRole('button', { name: 'Evaluation' }));
  expect(await screen.findByRole('heading', { name: 'Real-world test-split evaluation' })).toBeVisible();
  expect(screen.getByRole('table', { name: 'Real-world detector and tracker benchmark matrix' })).toBeVisible();
  expect(screen.getByRole('table', { name: 'Provenance split (MOT17 derived vs Wikimedia draft)' })).toBeVisible();
  expect(screen.getByText(/Independent human queue-event review: pending/)).toBeVisible();
  expect(screen.getByRole('link', { name: 'Download test-split blind template (JSON)' })).toHaveAttribute(
    'href', '/api/v1/evaluation/blind-export?split=test',
  );
  expect(screen.getByText(/Heavy occlusion in densely packed outdoor queue/)).toBeVisible();
  expect(screen.getByRole('heading', { name: 'Synthetic regression fixtures (not real-world accuracy)' })).toBeVisible();
  expect(screen.getByText(/Synthetic CPU/)).toBeVisible();
  expect(screen.getByRole('cell', { name: 'Tuning' })).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Privacy & limits' }));
  expect(screen.getByText(/employee scores/)).toBeVisible();
});

it('[EVA-01] shows fallback note when real evaluation report is absent', async () => {
  stubApp({ overrides: {
    'GET /api/v1/evaluation/results': () => json({
      environment: { cpu: 'Synthetic CPU', logicalCores: 8, opencv: '4.14.0' },
      scenes: [{ scene: 'orderly', detector: 'frozen', split: 'tuning', lengthMae: .2, p95Ms: 2.5,
        usableSamples: 7, sampledSeconds: 8 }],
    }),
  } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await user.click(screen.getByRole('button', { name: 'Evaluation' }));
  expect(await screen.findByText(/Real test-split evaluation results have not been generated yet/)).toBeVisible();
});

it('[CON-01] keeps bundled language available and retries a failed resource', async () => {
  const spy = stubApp({ overrides: {
    'GET /queue-analytics.model.json': () => error('not_found', 404),
    'GET /api/v1/catalog': () => error('storage_unavailable'),
    'GET /api/v1/queue-runs/run-1/summary': () => json(run),
  } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  expect(await screen.findByText(/bundled text is in use/)).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Queue setup' }));
  const alert = await screen.findByRole('alert');
  expect(alert).toHaveTextContent('Local storage is unavailable');
  await user.click(within(alert).getByRole('button', { name: 'Retry' }));
  expect(spy.mock.calls.filter(([url]) => url === '/api/v1/catalog')).toHaveLength(2);
});

it('defaults the Orderly checkout source to motion and submits advanced settings', async () => {
  const spy = stubApp({ noQueues: true });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await user.click(screen.getByRole('button', { name: 'Set up a queue' }));
  expect(await screen.findByLabelText('Detector')).toHaveValue('motion');
  await user.click(screen.getByText('Advanced settings', { exact: true }));
  expect(screen.getByLabelText('Tracker')).toHaveValue('bytetrack');
  await user.selectOptions(screen.getByLabelText('Tracker'), 'sort');
  await user.type(screen.getByLabelText('Queue name'), 'Real camera');
  const confidence = screen.getByLabelText('Detector confidence threshold');
  fireEvent.change(confidence, { target: { value: '2.5' } });
  fireEvent.blur(confidence);
  fireEvent.change(confidence, { target: { value: '0.4' } });
  fireEvent.blur(confidence);
  const nms = screen.getByLabelText('Duplicate box suppression (NMS IoU)');
  fireEvent.change(nms, { target: { value: '0.5' } });
  fireEvent.blur(nms);
  const stride = screen.getByLabelText('Frame sampling stride');
  fireEvent.change(stride, { target: { value: '3.5' } });
  fireEvent.blur(stride);
  fireEvent.change(stride, { target: { value: '3' } });
  fireEvent.blur(stride);
  await user.click(screen.getByRole('button', { name: 'Save queue' }));
  const posted = spy.mock.calls.find(([url, init]) => url === '/api/v1/queues' && init?.method === 'POST');
  expect(posted).toBeDefined();
  const body = JSON.parse(typeof posted?.[1]?.body === 'string' ? posted[1].body : '{}') as Record<string, unknown>;
  expect(body).toMatchObject({ detector: 'motion', tracker: 'sort', confidence: 0.4, nmsIou: 0.5, frameStride: 3 });
});

it('shows public demo notice banner on every tab when running in demo mode', async () => {
  stubApp({
    overrides: {
      'GET /api/v1/meta': () => json({
        mode: 'demo', webcamEnabled: false, maxUploadBytes: 50_000_000,
        maxClipSeconds: 120, uploadTtlSeconds: 1800, uploadsEnabled: true, runRetentionSeconds: 1800, banner: true,
      }),
    },
  });
  const user = userEvent.setup();
  renderWithContent(<App />);
  const banner = await screen.findByRole('region', { name: 'Public demo notice' });
  expect(banner).toHaveTextContent(/Public demo, don't upload private video/);
  await user.click(screen.getByRole('button', { name: 'Queue setup' }));
  expect(screen.getByRole('region', { name: 'Public demo notice' })).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Privacy & limits' }));
  expect(screen.getByRole('region', { name: 'Public demo notice' })).toBeVisible();
});

it('shows measured CPU latency percentiles and Little law wait states cleanly', async () => {
  history.replaceState(null, '', '/?run=run-1');
  stubApp();
  const { unmount } = renderWithContent(<App />);
  expect(await screen.findByText(/CPU frame processing time: p50 4\.2 ms · p95 7\.5 ms/)).toBeVisible();
  expect(screen.getByText(/Rolling arrival rate: 10 joins\/min over last 60 s/)).toBeVisible();
  unmount();
  stubApp({ readings: {
    ...summary, latencyMsP50: null, latencyMsP95: null,
    estimatedWaitSeconds: null, waitReason: 'low_arrival_rate', arrivalRatePerMinute: 0,
  } });
  renderWithContent(<App />);
  await screen.findByText('Estimated queue length');
  expect(screen.queryByText(/CPU frame processing time/)).toBeNull();
  expect(screen.getByText(/Estimated wait unavailable: arrival rate is near zero in the recent window/)).toBeVisible();
});
