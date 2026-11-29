import { screen, within } from '@testing-library/react';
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
