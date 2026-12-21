import { fireEvent, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { App } from '../App';
import { createTransport } from '../api/transport';
import { overlaySchema } from '../api/schemas';
import { renderWithContent } from '../test/helpers';
import { error, json, stubApp } from '../test/queueFixtures';

afterEach(() => vi.unstubAllGlobals());

it('uploads a local clip, resizes calibration canvas aspect ratio, and handles upload errors', async () => {
  const uploaded = { id: 'up_1234', available: true, width: 360, height: 640, fps: 15, frames: 90, split: 'uploaded' };
  let attempt = 0;
  const spy = stubApp({
    noQueues: true,
    overrides: {
      'GET /api/v1/catalog': () => json([
        { id: 'orderly', available: true, width: 640, height: 360, fps: 12, frames: 180, split: 'tuning' },
        ...(attempt >= 2 ? [uploaded] : []),
      ]),
      'POST /api/v1/uploads': () => {
        attempt += 1;
        return attempt === 1 ? error('invalid_media', 422) : json(uploaded, 201);
      },
    },
  });
  const user = userEvent.setup();
  renderWithContent(<App />);
  await user.click(screen.getByRole('button', { name: 'Set up a queue' }));
  const input = await screen.findByLabelText(/Upload local clip/);
  const detector = screen.getByRole('combobox', { name: /^Detector$/ });
  expect(detector).toHaveValue('motion');
  const file = new File([new Uint8Array([0, 0, 0, 20, 102, 116, 121, 112])], 'queue.mp4', { type: 'video/mp4' });
  await user.upload(input, file);
  expect(await screen.findByRole('alert')).toHaveTextContent(/cannot be decoded/);

  await user.upload(input, file);
  expect(await screen.findByRole('option', { name: 'up_1234' })).toBeInTheDocument();
  expect(screen.getByLabelText('Clip source')).toHaveValue('up_1234');
  expect(detector).toHaveValue('yolox');
  await user.selectOptions(detector, 'reference');
  await user.selectOptions(screen.getByLabelText('Clip source'), 'orderly');
  expect(detector).toHaveValue('reference');
  await user.selectOptions(screen.getByLabelText('Clip source'), 'up_1234');
  const figure = document.querySelector<HTMLElement>('figure.calibration-picture');
  expect(figure?.style.aspectRatio).toBe('360 / 640');
  expect(spy).toHaveBeenCalledWith('/api/v1/uploads', expect.objectContaining({ method: 'POST' }));
});

it('renders overlay playback canvas, keyboard navigation, timeline markers, and accessible table fallback', async () => {
  history.replaceState(null, '', '/?run=run-1');
  const ctx = {
    clearRect: vi.fn(), save: vi.fn(), restore: vi.fn(), beginPath: vi.fn(), moveTo: vi.fn(),
    lineTo: vi.fn(), closePath: vi.fn(), fill: vi.fn(), stroke: vi.fn(), strokeRect: vi.fn(),
    fillRect: vi.fn(), fillText: vi.fn(), setLineDash: vi.fn(), measureText: () => ({ width: 32 }),
    createPattern: vi.fn(() => null), fillStyle: '', strokeStyle: '', lineWidth: 1, font: '',
  };
  const protoSpy = vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
    ctx as unknown as CanvasRenderingContext2D,
  );
  const playSpy = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
  const pauseSpy = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined);
  try {
    stubApp();
    const user = userEvent.setup();
    renderWithContent(<App />);
    const region = await screen.findByRole('region', { name: 'Overlay playback' });
    expect(await within(region).findByText(/At 0:00: 2 active tracks \(1 in queue\)/)).toBeVisible();
    expect(ctx.strokeRect).toHaveBeenCalled();

    const stepForward = within(region).getByRole('button', { name: 'Forward 0.5 s' });
    await user.click(stepForward);
    await user.click(stepForward);
    expect(within(region).getByText(/At 0:01: 2 active tracks/)).toBeVisible();

    const stage = region.querySelector('.overlay-region') as HTMLElement;
    fireEvent.keyDown(stage, { key: 'ArrowRight' });
    fireEvent.keyDown(stage, { key: 'ArrowLeft' });
    fireEvent.keyDown(stage, { key: ' ' });
    expect(playSpy).toHaveBeenCalled();
    fireEvent.keyDown(stage, { key: 'o' });
    await user.selectOptions(within(region).getByLabelText('Playback rate'), '2');

    const table = within(region).getByRole('table');
    const jump = within(table).getByRole('button', { name: '0:06' });
    await user.click(jump);
    expect(within(region).getByLabelText(/Playback position/)).toHaveValue('6.5');

    // Spacebar already started playback; click Pause -> Play -> Pause.
    await user.click(within(region).getByRole('button', { name: 'Pause overlay' }));
    expect(pauseSpy).toHaveBeenCalled();
    await user.click(within(region).getByRole('button', { name: 'Play overlay' }));
    const video = region.querySelector('video');
    if (video) {
      fireEvent.timeUpdate(video);
      fireEvent.ended(video);
    }

    await user.click(within(region).getByLabelText('Show track boxes'));
    const slider = within(region).getByLabelText(/Playback position/);
    fireEvent.change(slider, { target: { value: '1.5' } });
    const markerButtons = region.querySelectorAll('.marker-pin');
    if (markerButtons[0]) await user.click(markerButtons[0]);

    playSpy.mockRejectedValueOnce(new Error('Unsupported video'));
    await user.click(within(region).getByRole('button', { name: 'Play overlay' }));
    expect(await within(region).findByRole('alert')).toHaveTextContent('The browser could not play this video');
    await user.click(within(region).getByRole('button', { name: 'Play overlay' }));
    expect(await within(region).findByRole('button', { name: 'Pause overlay' })).toBeVisible();
    expect(within(region).queryByRole('alert')).toBeNull();
    if (video) fireEvent.error(video);
    expect(await within(region).findByRole('button', { name: 'Play overlay' })).toBeVisible();
  } finally {
    protoSpy.mockRestore();
    playSpy.mockRestore();
    pauseSpy.mockRestore();
  }
});

it('handles 204 no-content, invalid JSON, and empty overlay event lists cleanly', async () => {
  const fetchSpy = vi.fn(() => Promise.resolve(new Response(null, { status: 204 })));
  const transport = createTransport(fetchSpy);
  await expect(transport.readOptional(overlaySchema, '/api/v1/queue-runs/r1/overlay')).resolves.toBeNull();
  const bad = createTransport(vi.fn(() => Promise.resolve(json({ bad: true }))));
  await expect(bad.readOptional(overlaySchema, '/api/v1/queue-runs/r1/overlay'))
    .rejects.toMatchObject({ code: 'invalid_response' });

  history.replaceState(null, '', '/?run=run-1');
  stubApp({ overrides: {
    'GET /api/v1/queue-runs/run-1/overlay': () => json({
      clipId: 'orderly', width: 640, height: 360, durationSeconds: 2,
      roiPolygon: [], exitLine: { a: { x: 0, y: 0 }, b: { x: 1, y: 0 }, serviceSide: 'left' },
      frames: [], events: [],
    }),
  } });
  renderWithContent(<App />);
  const region = await screen.findByRole('region', { name: 'Overlay playback' });
  expect(within(region).getByText('No events recorded.')).toBeVisible();
});
