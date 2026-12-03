import { fireEvent, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { App } from '../App';
import { renderWithContent } from '../test/helpers';
import { error, json, run, stubApp, summary } from '../test/queueFixtures';

afterEach(() => vi.unstubAllGlobals());

it('[EVA-02] preserves each revision and distinguishes script and counter events', async () => {
  history.replaceState(null, '', '/?run=run-1');
  const item = { id: 'annotation', version: 1, actor: 'local operator', createdAt: '2026-11-18T12:00:00Z',
    outcome: 'ENTERED_QUEUE', mediaSeconds: 1, reason: 'The first observation' };
  const revised = { ...item, version: 2, reason: 'A better reason' };
  let notes: unknown[] = [];
  const mock = stubApp({ overrides: {
    'GET /api/v1/queue-runs/run-1/annotations': () => json(notes),
    'GET /api/v1/queue-runs/run-1/evaluation': () => json({
      events: [{ outcome: 'ENTERED_QUEUE', mediaSeconds: 1.345, dwellSeconds: null }],
    }),
    'GET /api/v1/queue-runs/run-1/events': () => json({
      items: [{ outcome: 'LOST', mediaSeconds: 2, dwellSeconds: null }], next: null,
    }),
    'POST /api/v1/queue-runs/run-1/annotations': () => { notes = [item]; return json(item, 201); },
    'PATCH /api/v1/queue-runs/run-1/annotations/annotation': () => {
      notes = [item, revised];
      return json(revised);
    },
  } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await user.click(screen.getByRole('button', { name: 'Evaluation' }));
  expect(await screen.findByText(/1.35 s · Joined queue/)).toBeVisible();
  expect(await screen.findByText(/2 s · Unresolved track loss/)).toBeVisible();
  await user.type(screen.getByLabelText('Time into clip'), '1');
  await user.type(screen.getByLabelText('Reason'), item.reason);
  await user.click(screen.getByRole('button', { name: 'Save annotation' }));
  await user.click(await screen.findByRole('button', { name: 'Revise annotation' }));
  expect(screen.getByLabelText('Reason')).toHaveValue(item.reason);
  await user.click(screen.getByRole('button', { name: 'Cancel' }));
  expect(screen.getByRole('button', { name: 'Save annotation' })).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Revise annotation' }));
  await user.clear(screen.getByLabelText('Reason'));
  await user.type(screen.getByLabelText('Reason'), revised.reason);
  await user.click(screen.getByRole('button', { name: 'Save revision' }));
  expect(await screen.findByText(/Revision 2 · A better reason/)).toBeVisible();
  expect(screen.getByText(/Revision 1 · The first observation/)).toBeVisible();
  expect(mock).toHaveBeenCalledWith('/api/v1/queue-runs/run-1/annotations/annotation', expect.objectContaining({
    method: 'PATCH', headers: { 'If-Match': '"1"', 'Content-Type': 'application/json' },
  }));
});

it('[CFG-05] requires confirmation and handles a failed run deletion', async () => {
  history.replaceState(null, '', '/?run=run-1');
  let deletions = 0;
  stubApp({ overrides: { 'DELETE /api/v1/queue-runs/run-1': () => {
    deletions += 1;
    return deletions === 1 ? error('conflict', 409) : new Response(null, { status: 204 });
  } } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await user.click(await screen.findByRole('button', { name: 'Delete run' }));
  await user.click(screen.getByRole('button', { name: 'Keep it' }));
  expect(deletions).toBe(0);
  await user.click(screen.getByRole('button', { name: 'Delete run' }));
  await user.click(screen.getByRole('button', { name: 'Confirm deletion' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('current run or queue state');
  await user.click(screen.getByRole('button', { name: 'Confirm deletion' }));
  expect(await screen.findByText('No queue selected')).toBeVisible();
  expect(deletions).toBe(2);
});

it('[REL-01] resumes from the selected interrupted run', async () => {
  history.replaceState(null, '', '/?run=run-1');
  let resumed = false;
  const mock = stubApp({ overrides: {
    'POST /api/v1/queue-runs/run-1/resume': () => { resumed = true; return json(run, 202); },
    'GET /api/v1/queue-runs/run-1/summary': () => json({ ...summary,
      status: resumed ? 'COMPLETED' : 'INTERRUPTED', freshness: resumed ? 'final' : 'stale' }),
  } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await user.click(await screen.findByRole('button', { name: 'Resume run' }));
  expect(await screen.findByText('Clip complete')).toBeVisible();
  expect(mock).toHaveBeenCalledWith('/api/v1/queue-runs/run-1/resume', expect.objectContaining({ method: 'POST' }));
});

it('[EVA-02] explains rejected corrections and allows retry', async () => {
  history.replaceState(null, '', '/?run=run-1');
  stubApp({ overrides: { 'POST /api/v1/queue-runs/run-1/annotations': () => error('validation_failed', 422) } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await user.click(screen.getByRole('button', { name: 'Evaluation' }));
  const editor = (await screen.findByRole('heading', { name: 'Review annotations' })).parentElement;
  if (!editor) throw new Error('Missing annotation region');
  await user.type(within(editor).getByLabelText('Time into clip'), '1');
  await user.type(within(editor).getByLabelText('Reason'), 'Test annotation');
  await user.click(within(editor).getByRole('button', { name: 'Save annotation' }));
  expect(await within(editor).findByRole('alert')).toHaveTextContent('Check the submitted values');
  expect(within(editor).getByLabelText('Reason')).toHaveValue('Test annotation');
});

it('[EVA-02] records and removes per-second queue length truth and steps clip time', async () => {
  history.replaceState(null, '', '/?run=run-1');
  let counts = [{ second: 2, length: 4, annotator: 'local operator', createdAt: '2026-11-29T12:00:00Z' }];
  let failSave = true;
  const createObj = vi.fn(() => 'blob:local-preview');
  const revokeObj = vi.fn();
  Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: createObj });
  Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: revokeObj });
  const mock = stubApp({ overrides: {
    'GET /api/v1/queue-runs/run-1/ground-truth': () => json(counts),
    'PUT /api/v1/queue-runs/run-1/ground-truth/3': () => {
      if (failSave) { failSave = false; return error('conflict', 409); }
      const next = { second: 3, length: 5, annotator: 'local operator', createdAt: '2026-11-29T12:01:00Z' };
      counts = [...counts, next];
      return json(next, 201);
    },
    'DELETE /api/v1/queue-runs/run-1/ground-truth/2': () => {
      counts = counts.filter((c) => c.second !== 2);
      return new Response(null, { status: 204 });
    },
  } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await user.click(screen.getByRole('button', { name: 'Evaluation' }));
  expect(await screen.findByText('2 s · 4 people')).toBeVisible();

  const fileInput = screen.getByLabelText(/Local video for review/);
  await user.upload(fileInput, new File(['video'], 'clip.mp4', { type: 'video/mp4' }));
  expect(createObj).toHaveBeenCalledTimes(1);

  const video = document.querySelector('video');
  expect(video).not.toBeNull();
  if (video) {
    Object.defineProperty(video, 'currentTime', { writable: true, value: 4.4 });
    fireEvent.timeUpdate(video);
  }
  expect(screen.getByLabelText('Clip second')).toHaveValue(4);
  await user.click(screen.getByRole('button', { name: 'Back 1 s' }));
  expect(screen.getByLabelText('Clip second')).toHaveValue(3);

  const lengthInput = screen.getByLabelText('Observed queue length');
  await user.clear(lengthInput);
  await user.type(lengthInput, '5');
  await user.click(screen.getByRole('button', { name: 'Save second count' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('current run or queue state');

  await user.click(screen.getByRole('button', { name: 'Save second count' }));
  expect(await screen.findByText('3 s · 5 people')).toBeVisible();

  await user.click(screen.getByRole('button', { name: 'Remove count at 2 s' }));
  expect(mock).toHaveBeenCalledWith('/api/v1/queue-runs/run-1/ground-truth/2', expect.objectContaining({ method: 'DELETE' }));
  expect(await screen.findByText('3 s · 5 people')).toBeVisible();

  await user.clear(screen.getByLabelText('Clip second'));
  expect(screen.getByLabelText('Clip second')).toHaveValue(0);
  await user.clear(lengthInput);
  expect(lengthInput).toHaveValue(0);
  fireEvent.change(fileInput, { target: { files: [] } });

  await user.click(screen.getByRole('button', { name: 'Mark side exit (L)' }));
  expect(screen.getByLabelText('Observed outcome')).toHaveValue('LEFT_UNSERVED');
  const tillBtn = screen.getByRole('button', { name: 'Mark till arrival (T)' });
  await user.click(tillBtn);
  expect(screen.getByLabelText('Time into clip')).toHaveValue(0);
  expect(screen.getByLabelText('Observed outcome')).toHaveValue('REACHED_SERVICE');
  tillBtn.focus();
  await user.keyboard('x');
  await user.keyboard('j');
  expect(screen.getByLabelText('Observed outcome')).toHaveValue('ENTERED_QUEUE');
  lengthInput.focus();
  await user.keyboard('t');
  expect(screen.getByLabelText('Observed outcome')).toHaveValue('ENTERED_QUEUE');
  await user.click(screen.getByRole('button', { name: 'Forward 1 s' }));
  expect(screen.getByLabelText('Clip second')).toHaveValue(1);
});

it('[EVA-02] supports blind review mode, custom reviewer name, and run blind-export link', async () => {
  history.replaceState(null, '', '/?run=run-1');
  const item = { id: 'note-1', version: 1, actor: 'Alice Chen', createdAt: '2026-12-01T12:00:00Z',
    outcome: 'ENTERED_QUEUE', mediaSeconds: 2, reason: 'Blind pass join' };
  let counts: { second: number; length: number; annotator: string; createdAt: string }[] = [];
  const mock = stubApp({ overrides: {
    'GET /api/v1/queue-runs/run-1/evaluation': () => json({
      events: [{ outcome: 'ENTERED_QUEUE', mediaSeconds: 1.5, dwellSeconds: null }],
    }),
    'GET /api/v1/queue-runs/run-1/events': () => json({
      items: [{ outcome: 'LOST', mediaSeconds: 3.0, dwellSeconds: null }], next: null,
    }),
    'GET /api/v1/queue-runs/run-1/ground-truth': () => json(counts),
    'POST /api/v1/queue-runs/run-1/annotations': () => json(item, 201),
    'PUT /api/v1/queue-runs/run-1/ground-truth/4': () => {
      const next = { second: 4, length: 6, annotator: 'Alice Chen', createdAt: '2026-12-01T12:01:00Z' };
      counts = [next];
      return json(next, 201);
    },
  } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await user.click(screen.getByRole('button', { name: 'Evaluation' }));
  expect(await screen.findByText(/1.5 s · Joined queue/)).toBeVisible();
  expect(screen.getByRole('link', { name: 'Download run blind template (JSON)' })).toHaveAttribute(
    'href', '/api/v1/evaluation/blind-export?run_id=run-1',
  );

  await user.click(screen.getByLabelText(/Blind review mode/));
  expect(screen.queryByText(/1.5 s · Joined queue/)).toBeNull();
  expect(screen.queryByText(/3 s · Unresolved track loss/)).toBeNull();
  expect(screen.getByText(/Blind review active/)).toBeVisible();

  await user.type(screen.getByLabelText('Reviewer name (optional)'), 'Alice Chen');
  await user.type(screen.getByLabelText('Time into clip'), '2');
  await user.type(screen.getByLabelText('Reason'), 'Blind pass join');
  await user.click(screen.getByRole('button', { name: 'Save annotation' }));

  const secInput = screen.getByLabelText('Clip second');
  await user.clear(secInput);
  await user.type(secInput, '4');
  const lenInput = screen.getByLabelText('Observed queue length');
  await user.clear(lenInput);
  await user.type(lenInput, '6');
  await user.click(screen.getByRole('button', { name: 'Save second count' }));

  expect(await screen.findByText(/4 s · 6 people/)).toBeVisible();
  expect(screen.getByText(/\(Alice Chen\)/)).toBeVisible();
  const postCall = mock.mock.calls.find(
    ([url, init]) => url === '/api/v1/queue-runs/run-1/annotations' && init?.method === 'POST',
  );
  expect(JSON.parse(typeof postCall?.[1]?.body === 'string' ? postCall[1].body : '{}')).toMatchObject({
    actor: 'Alice Chen',
  });
  const putCall = mock.mock.calls.find(
    ([url, init]) => url === '/api/v1/queue-runs/run-1/ground-truth/4' && init?.method === 'PUT',
  );
  expect(JSON.parse(typeof putCall?.[1]?.body === 'string' ? putCall[1].body : '{}')).toMatchObject({
    annotator: 'Alice Chen',
  });
});
