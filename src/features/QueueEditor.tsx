import { useState, type FormEvent, type ReactNode } from 'react';
import { api } from '../api/client';
import { detectorSchema, type Clip, type Point, type Queue, type QueuePayload } from '../api/schemas';
import { ConfirmDelete } from '../components/ConfirmDelete';
import { StatusMessage } from '../components/StatusMessage';
import { useContent } from '../content/context';
import { errorText } from '../lib/errorText';
import { asPercent, DEFAULT_SHAPE } from './geometry';
import { ShapeCanvas, type Handle } from './ShapeCanvas';

interface Props {
  readonly queue?: Queue;
  readonly clips: readonly Clip[];
  readonly saved: (queue: Queue) => void;
  readonly deleted: () => void;
  readonly reload: () => void;
}

function initial(queue: Queue | undefined, clips: readonly Clip[]): QueuePayload {
  return queue === undefined ? { ...DEFAULT_SHAPE, name: '', sourceId: clips[0]?.id ?? '',
    timezone: 'UTC', detector: 'frozen', confidence: .30 } : {
    name: queue.name, sourceId: queue.sourceId, timezone: queue.timezone, detector: queue.detector,
    confidence: queue.confidence, roiPolygon: queue.roiPolygon, exitLine: queue.exitLine,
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

export function QueueEditor({ queue, clips, saved, deleted, reload }: Props): ReactNode {
  const { t, has } = useContent();
  const [form, setForm] = useState(() => initial(queue, clips));
  const [error, setError] = useState('');
  const [working, setWorking] = useState(false);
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
    const operation = queue ? api.updateQueue(queue.id, queue.version, form) : api.createQueue(form);
    void operation.then(saved, (failure: unknown) => setError(errorText(t, has, failure)))
      .finally(() => setWorking(false));
  };
  return <form className="editor-grid" onSubmit={save}>
    <section className="surface">
      <h2>{t('calibration.preview')}</h2>
      {form.sourceId ? <ShapeCanvas key={form.sourceId} clipId={form.sourceId} shape={form} move={move} /> : null}
      <p className="legend">{t('calibration.legend')}</p>
      <QueueSettings form={form} clips={clips} patch={patch} />
    </section>
    <section className="surface">
      <h2>{t('calibration.points')}</h2>
      <p>{t('calibration.controls')}</p>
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
      <EditorActions queue={queue} blocked={working || !form.sourceId} reload={reload} deleted={deleted} />
      {error ? <StatusMessage kind="error">{error}</StatusMessage> : null}
    </section>
  </form>;
}

function QueueSettings({ form, clips, patch }: {
  readonly form: QueuePayload; readonly clips: readonly Clip[]; readonly patch: (value: Partial<QueuePayload>) => void;
}): ReactNode {
  const { t, has } = useContent();
  return <div className="form-grid">
    <label>{t('calibration.source')}
      <select value={form.sourceId} onChange={(e) => patch({ sourceId: e.target.value })} required>
        {clips.map((clip) => <option key={clip.id} value={clip.id} disabled={!clip.available}>
          {has(`picker.${clip.id}`) ? t(`picker.${clip.id}`) : clip.id}
        </option>)}
      </select>
    </label>
    <label>{t('calibration.name')}<input value={form.name} maxLength={80} required
      onChange={(e) => patch({ name: e.target.value })} /></label>
    <label>{t('calibration.timezone')}<input value={form.timezone} maxLength={80} required
      onChange={(e) => patch({ timezone: e.target.value })} /></label>
    <label>{t('calibration.detector')}
      <select value={form.detector} onChange={(e) => patch({ detector: detectorSchema.parse(e.target.value) })}>
        {detectorSchema.options.map((name) => <option key={name} value={name}>{t(`start.${name}`)}</option>)}
      </select>
    </label>
    <label>{t('calibration.confidence')}<input type="number" min=".05" max=".99" step=".01" required
      defaultValue={form.confidence} onBlur={(e) => patch({ confidence: e.target.valueAsNumber })} /></label>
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
