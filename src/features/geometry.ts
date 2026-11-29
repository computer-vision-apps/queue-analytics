import type { Point, QueuePayload } from '../api/schemas';

export const DEFAULT_SHAPE: Pick<QueuePayload, 'roiPolygon' | 'exitLine'> = {
  roiPolygon: [{ x: .24, y: .53 }, { x: .80, y: .53 }, { x: .80, y: .92 }, { x: .24, y: .92 }],
  exitLine: { a: { x: .80, y: .52 }, b: { x: .80, y: .93 }, serviceSide: 'left' },
};
export const asPercent = (value: number): number => Math.round(value * 10_000) / 100;
export const clipPoint = (n: number): number => Math.min(1, Math.max(0, n));
export const svgPoint = (p: Point): string => `${p.x},${p.y}`;

export function directionEnd(line: QueuePayload['exitLine']): Point {
  const { a, b, serviceSide } = line;
  const sign = serviceSide === 'left' ? 1 : -1;
  const length = Math.hypot(b.x - a.x, b.y - a.y) || 1;
  return { x: (a.x + b.x) / 2 + sign * .085 * (b.y - a.y) / length,
    y: (a.y + b.y) / 2 - sign * .085 * (b.x - a.x) / length };
}
