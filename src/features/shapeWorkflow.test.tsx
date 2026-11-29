import { fireEvent, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { renderWithContent } from '../test/helpers';
import { stubApp } from '../test/queueFixtures';
import { DEFAULT_SHAPE } from './geometry';
import { ShapeCanvas } from './ShapeCanvas';

afterEach(() => vi.unstubAllGlobals());

it('[CFG-01] drags a vertex on the preview and clamps it to the image', () => {
  stubApp();
  const move = vi.fn();
  const { container } = renderWithContent(<ShapeCanvas clipId="orderly" shape={DEFAULT_SHAPE} move={move} />);
  const svg = container.querySelector('svg');
  const handle = svg?.querySelector('ellipse');
  if (!svg || !handle) throw new Error('Missing visible queue handles');
  Object.defineProperty(svg, 'setPointerCapture', { value: vi.fn() });
  vi.spyOn(svg, 'getBoundingClientRect').mockReturnValue(DOMRect.fromRect({ x: 10, y: 20, width: 300, height: 100 }));
  fireEvent.pointerMove(svg, { clientX: 170, clientY: 85 });
  expect(move).not.toHaveBeenCalled();
  fireEvent.pointerDown(handle, { pointerId: 1 });
  fireEvent.pointerMove(svg, { clientX: 145, clientY: 90 });
  expect(move).toHaveBeenLastCalledWith(0, { x: .45, y: .7 });
  fireEvent.pointerMove(svg, { clientX: 999, clientY: 0 });
  expect(move).toHaveBeenLastCalledWith(0, { x: 1, y: 0 });
  fireEvent.pointerCancel(svg);
  move.mockClear();
  fireEvent.pointerMove(svg, { clientX: 140, clientY: 55 });
  expect(move).not.toHaveBeenCalled();
  fireEvent.pointerDown(handle, { pointerId: 2 });
  fireEvent.pointerUp(svg, { pointerId: 2 });
  fireEvent.pointerMove(svg, { clientX: 140, clientY: 50 });
  expect(move).not.toHaveBeenCalled();
});

it('[RUN-02] handles a missing clip preview without showing a broken picture', () => {
  stubApp();
  renderWithContent(<ShapeCanvas clipId="missing" shape={DEFAULT_SHAPE} move={vi.fn()} />);
  fireEvent.error(screen.getByRole('img'));
  expect(screen.getByText('The sample frame could not be loaded.')).toBeVisible();
  expect(screen.queryByRole('img')).toBeNull();
});
