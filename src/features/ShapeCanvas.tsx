import { useState, type PointerEvent, type ReactNode } from 'react';
import { api } from '../api/client';
import type { Point, QueuePayload } from '../api/schemas';
import { useContent } from '../content/context';
import { clipPoint, directionEnd, svgPoint } from './geometry';

export type Handle = number | 'a' | 'b';

interface Props {
  readonly shape: Pick<QueuePayload, 'roiPolygon' | 'exitLine'>;
  readonly clipId: string;
  readonly width?: number;
  readonly height?: number;
  readonly move: (handle: Handle, point: Point) => void;
}

export function ShapeCanvas({ shape, clipId, width = 16, height = 9, move }: Props): ReactNode {
  const { t } = useContent();
  const [drag, setDrag] = useState<Handle | null>(null);
  const [failed, setFailed] = useState(false);
  const line = shape.exitLine;
  const end = directionEnd(line);
  const radiusX = .019;
  const radiusY = Number((radiusX * (width / height)).toFixed(4));
  const points: readonly [Handle, Point][] = [...shape.roiPolygon.map((p, i): [Handle, Point] => [i, p]),
    ['a', line.a], ['b', line.b]];
  const update = (event: PointerEvent<SVGSVGElement>): void => {
    if (drag === null) return;
    const rect = event.currentTarget.getBoundingClientRect();
    move(drag, { x: clipPoint((event.clientX - rect.left) / rect.width),
      y: clipPoint((event.clientY - rect.top) / rect.height) });
  };
  return <figure className="calibration-picture" style={{ aspectRatio: `${width} / ${height}` }}>
    {failed ? <p role="status">{t('calibration.previewFailed')}</p> :
      <img src={api.frameUrl(clipId)} alt={t('calibration.sampleAlt')} onError={() => setFailed(true)} />}
    <svg viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true"
      onPointerMove={update} onPointerUp={() => setDrag(null)} onPointerCancel={() => setDrag(null)}>
      <defs><marker id="direction" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5"
        orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#ffe08c" /></marker></defs>
      <polygon points={shape.roiPolygon.map(svgPoint).join(' ')} className="roi" />
      <line x1={line.a.x} y1={line.a.y} x2={line.b.x} y2={line.b.y} className="till" />
      <line x1={(line.a.x + line.b.x) / 2} y1={(line.a.y + line.b.y) / 2} x2={end.x} y2={end.y}
        className="till" markerEnd="url(#direction)" />
      {points.map(([id, p]) => <ellipse key={id} cx={p.x} cy={p.y} rx={radiusX} ry={radiusY}
        className={typeof id === 'number' ? 'roi-handle' : 'till-handle'}
        onPointerDown={(event) => {
          event.currentTarget.ownerSVGElement?.setPointerCapture(event.pointerId);
          setDrag(id);
        }}/>)}
    </svg>
  </figure>;
}
