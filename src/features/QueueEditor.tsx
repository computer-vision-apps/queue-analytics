import { useState, type FormEvent, type ReactNode } from 'react';
import { api } from '../api/client';
import {
  detectorSchema, trackerSchema, type Clip, type Point, type Queue, type QueuePayload,
} from '../api/schemas';
import { ConfirmDelete } from '../components/ConfirmDelete';
import { StatusMessage } from '../components/StatusMessage';
import { useContent } from '../content/context';
import { errorText } from '../lib/errorText';
import { once } from '../lib/intents';
import type { UploadPermission } from '../lib/uploadPermission';
import { asPercent } from './geometry';
import { defaultDetector, newQueue } from './queueDefaults';
import { ShapeCanvas, type Handle } from './ShapeCanvas';
import { UploadField } from './UploadField';

interface Props {
  readonly queue?: Queue;
  readonly clips: readonly Clip[];
  readonly saved: (queue: Queue) => void;
  readonly deleted: () => void;
  readonly reload: () => void;
  readonly uploaded?: () => void;
  readonly uploads: UploadPermission;
  readonly recheck: () => void;
}

function initial(queue: Queue | undefined, clips: readonly Clip[]): QueuePayload {
  return queue === undefined ? newQueue(clips.find((clip) => clip.available)) : {
    name: queue.name, sourceId: queue.sourceId, timezone: queue.timezone, detector: queue.detector,
    tracker: queue.tracker, confidence: queue.confidence, nmsIou: queue.nmsIou,
    frameStride: queue.frameStride, waitWindowSeconds: queue.waitWindowSeconds,
    roiPolygon: queue.roiPolygon, exitLine: queue.exitLine,
  };
}

function Coordinates({ label, point, set }: {
  readonly label: string; readonly point: Point; readonly set: (next: Point) => void;
}): ReactNode {
  const { t } = useContent();
  return <fieldset className="coordinate">
    <legend>{label}</legend>
    {(['x', 'y'] as const).map((axis) => <label key={axis}>
      {t(`calibration.${axis}`)}
      <input type="number" required min="0" max="100" step=".01" defaultValue={asPercent(point[axis])}
        key={`${axis}:${asPercent(point[axis])}`}
        onBlur={(event) => {
          const value = event.currentTarget.valueAsNumber;
          if (Number.isFinite(value) && value >= 0 && value <= 100) set({ ...point, [axis]: value / 100 });
        }}/>
    </label>)}
  </fieldset>;
}

export function QueueEditor(props: Props): ReactNode {
  const { queue, clips, saved, deleted, reload, uploaded, uploads, recheck } = props;
  const { t, has } = useContent();
  const [form, setForm] = useState(() => initial(queue, clips));
  const [error, setError] = useState('');
  const [working, setWorking] = useState(false);
  const [detectorChosen, setDetectorChosen] = useState(queue !== undefined);
  const selectedClip = clips.find((clip) => clip.id === form.sourceId);
  const patch = (fields: Partial<QueuePayload>): void => setForm((previous) => ({ ...previous, ...fields }));
  const move = (handle: Handle, point: Point): void => setForm((previous) => typeof handle === 'number'
    ? { ...previous, roiPolygon: previous.roiPolygon.map((old, i) => i === handle ? point : old) }
    : { ...previous, exitLine: { ...previous.exitLine, [handle]: point } });
  const add = (index: number): void => {
    const a = form.roiPolygon[index];
    const b = form.roiPolygon[(index + 1) % form.roiPolygon.length];
    if (!a || !b) return;
    const next = [...form.roiPolygon];
    next.splice(index + 1, 0, { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });
    patch({ roiPolygon: next });
  };
  const save = (event: FormEvent): void => {
    event.preventDefault();
    setWorking(true);
    setError('');
    const operation = queue
      ? api.updateQueue(queue.id, queue.version, form)
      : once(`queue:${JSON.stringify(form)}`, (key) => api.createQueue(form, key));
    void operation.then(saved, (failure: unknown) => setError(errorText(t, has, failure)))
      .finally(() => setWorking(false));
  };
  return <form className="editor-grid" onSubmit={save}>
    <section className="surface">
      <h2>{t('calibration.preview')}</h2>
      {form.sourceId ? <ShapeCanvas key={form.sourceId} clipId={form.sourceId}
        width={selectedClip?.width} height={selectedClip?.height} shape={form} move={move} /> : null}
      <p className="legend">{t('calibration.legend')}</p>
      <QueueSettings form={form} clips={clips} patch={(fields) => {
        if (fields.detector !== undefined) setDetectorChosen(true);
        patch(fields);
      }} sourceChanged={(sourceId) => patch(detectorChosen ? { sourceId } : {
        sourceId, detector: defaultDetector(clips.find((clip) => clip.id === sourceId)),
      })} uploaded={uploaded} uploads={uploads} recheck={recheck} />
    </section>
    <section className="surface">
      <h2>{t('calibration.points')}</h2>
      <p>{t('calibration.controls')}</p>
      <GeometryFields form={form} move={move} add={add} patch={patch} />
      <EditorActions queue={queue} blocked={working || !form.sourceId} reload={reload} deleted={deleted} />
      {error ? <StatusMessage kind="error">{error}</StatusMessage> : null}
    </section>
  </form>;
}

function GeometryFields({ form, move, add, patch }: {
  readonly form: QueuePayload; readonly move: (handle: Handle, point: Point) => void;
  readonly add: (index: number) => void; readonly patch: (fields: Partial<QueuePayload>) => void;
}): ReactNode {
  const { t } = useContent();
  return <>
      {form.roiPolygon.map((point, index) => <div className="point-row" key={index}>
        <Coordinates label={t('calibration.vertex', { number: index + 1 })} point={point}
          set={(value) => move(index, value)} />
        <button type="button" disabled={form.roiPolygon.length === 16} onClick={() => add(index)}>
          {t('calibration.add')}
        </button>
        <button type="button" disabled={form.roiPolygon.length === 3}
          onClick={() => patch({ roiPolygon: form.roiPolygon.filter((_item, i) => i !== index) })}>
          {t('calibration.remove')}
        </button>
      </div>)}
      <div className="point-row">
        <Coordinates label={t('calibration.endA')} point={form.exitLine.a} set={(p) => move('a', p)} />
        <Coordinates label={t('calibration.endB')} point={form.exitLine.b} set={(p) => move('b', p)} />
      </div>
      <button type="button" onClick={() => patch({ exitLine: {
        ...form.exitLine, serviceSide: form.exitLine.serviceSide === 'left' ? 'right' : 'left',
      } })}>{t('calibration.reverse')}</button>
  </>;
}

function BoundNumber({ label, value, min, max, integer, apply }: {
  readonly label: string; readonly value: number; readonly min: number; readonly max: number;
  readonly integer?: boolean; readonly apply: (next: number) => void;
}): ReactNode {
  return <label>{label}<input type="number" min={min} max={max} step={integer ? 1 : 'any'} required
    key={`${label}:${value}`} defaultValue={value}
    onBlur={(e) => {
      const next = e.currentTarget.valueAsNumber;
      const valid = Number.isFinite(next) && (!integer || Number.isInteger(next)) && next >= min && next <= max;
      if (valid) apply(next);
    }} /></label>;
}

function QueueSettings({ form, clips, patch, sourceChanged, uploaded, uploads, recheck }: {
  readonly form: QueuePayload; readonly clips: readonly Clip[];
  readonly patch: (value: Partial<QueuePayload>) => void;
  readonly sourceChanged: (id: string) => void; readonly uploaded?: () => void;
  readonly uploads: UploadPermission; readonly recheck: () => void;
}): ReactNode {
  const { t, has } = useContent();
  return <div className="form-grid">
    <label>{t('calibration.source')}
      <select value={form.sourceId} onChange={(e) => sourceChanged(e.target.value)} required>
        {form.sourceId ? null : <option value="">{t('calibration.chooseSource')}</option>}
        {clips.map((clip) => <option key={clip.id} value={clip.id} disabled={!clip.available}>
          {has(`picker.${clip.id}`) ? t(`picker.${clip.id}`) : clip.id}
        </option>)}
      </select>
    </label>
    <UploadField permission={uploads} recheck={recheck}
      onSelect={(id) => { sourceChanged(id); uploaded?.(); }} />
    <label>{t('calibration.name')}<input value={form.name} maxLength={80} required
      onChange={(e) => patch({ name: e.target.value })} /></label>
    <label>{t('calibration.timezone')}<input value={form.timezone} maxLength={80} required
      onChange={(e) => patch({ timezone: e.target.value })} /></label>
    <label>{t('calibration.detector')}
      <select value={form.detector} onChange={(e) => patch({ detector: detectorSchema.parse(e.target.value) })}>
        {detectorSchema.options.map((name) => <option key={name} value={name}>{t(`start.${name}`)}</option>)}
      </select>
    </label>
    <details className="queue-advanced" onInvalidCapture={(event) => { event.currentTarget.open = true; }}>
      <summary>{t('calibration.advanced')}</summary>
      <AdvancedSettings form={form} patch={patch} />
    </details>
  </div>;
}

function AdvancedSettings({ form, patch }: {
  readonly form: QueuePayload; readonly patch: (value: Partial<QueuePayload>) => void;
}): ReactNode {
  const { t } = useContent();
  return <div className="form-grid">
    <label>{t('calibration.tracker')}
      <select value={form.tracker} onChange={(e) => patch({ tracker: trackerSchema.parse(e.target.value) })}>
        {trackerSchema.options.map((name) => <option key={name} value={name}>{t(`tracker.${name}`)}</option>)}
      </select>
    </label>
    <BoundNumber label={t('calibration.confidence')} value={form.confidence} min={0.05} max={0.99}
      apply={(confidence) => patch({ confidence })} />
    <BoundNumber label={t('calibration.nmsIou')} value={form.nmsIou} min={0.05} max={0.95}
      apply={(nmsIou) => patch({ nmsIou })} />
    <BoundNumber label={t('calibration.frameStride')} value={form.frameStride} min={1} max={15} integer
      apply={(frameStride) => patch({ frameStride })} />
    <BoundNumber label={t('calibration.waitWindow')} value={form.waitWindowSeconds} min={10} max={600}
      apply={(waitWindowSeconds) => patch({ waitWindowSeconds })} />
  </div>;
}


function EditorActions({ queue, blocked, reload, deleted }: {
  readonly queue?: Queue; readonly blocked: boolean; readonly reload: () => void; readonly deleted: () => void;
}): ReactNode {
  const { t } = useContent();
  return <div className="actions">
        <button type="submit" className="primary" disabled={blocked}>{t('common.save')}</button>
        {queue ? <button type="button" onClick={reload}>{t('common.reload')}</button> : null}
        {queue ? <ConfirmDelete open={t('calibration.delete')} warning={t('calibration.deleteWarning')}
          onConfirm={() => api.deleteQueue(queue.id)} onDeleted={deleted} /> : null}
      </div>;
}
