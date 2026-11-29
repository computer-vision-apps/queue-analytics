import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { App } from '../App';
import { renderWithContent } from '../test/helpers';
import { error, json, stubApp, summary } from '../test/queueFixtures';
import bundled from '../../public/queue-analytics.model.json';

afterEach(() => vi.unstubAllGlobals());

it('[CON-01] restores downloaded copy after falling back to bundled text', async () => {
  history.replaceState(null, '', '/');
  let attempt = 0;
  stubApp({ overrides: { 'GET /queue-analytics.model.json': () => {
    attempt += 1;
    return attempt === 1 ? error('not_found', 404) : json(bundled);
  } } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  const warning = await screen.findByText(/bundled text is in use/);
  await user.click(within(warning).getByRole('button', { name: 'Retry' }));
  expect(warning).not.toBeInTheDocument();
});

it('[HIS-01] distinguishes a failed timeline from an empty one and offers retry', async () => {
  history.replaceState(null, '', '/?run=run-1');
  let attempt = 0;
  stubApp({ overrides: { 'GET /api/v1/queue-runs/run-1/timeline': () => {
    attempt += 1;
    return attempt === 1 ? error('storage_unavailable') : json([]);
  } } });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await user.click(screen.getByRole('button', { name: 'History' }));
  const failure = await screen.findByRole('alert');
  expect(screen.queryByText('No history recorded yet.')).toBeNull();
  await user.click(within(failure).getByRole('button', { name: 'Retry' }));
  expect(await screen.findByText('No history recorded yet.')).toBeVisible();
});

it('[RUN-02] does not fabricate estimates after a model failure', async () => {
  history.replaceState(null, '', '/?run=run-1');
  stubApp({ readings: { ...summary, status: 'FAILED', freshness: 'unknown',
    errorCode: 'model_unavailable', hasData: false, observedQueueLength: null } });
  renderWithContent(<App />);
  expect(await screen.findByText(/selected pretrained model is unavailable/)).toBeVisible();
  expect(screen.queryByText('Estimated queue length')).toBeNull();
  expect(screen.getByText('Run failed')).toBeVisible();
});
