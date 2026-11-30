import { useState, type FormEvent, type ReactNode } from 'react';
import { api } from '../api/client';
import {
  detectorSchema, trackerSchema, type Clip, type Point, type Queue, type QueuePayload,
} from '../api/schemas';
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
  readonly uploaded?: () => void;
}

function initial(queue: Queue | undefined, clips: readonly Clip[]): QueuePayload {
  return queue === undefined ? { ...DEFAULT_SHAPE, name: '', sourceId: clips[0]?.id ?? '',
    timezone: 'UTC', detector: 'yolox', tracker: 'bytetrack', confidence: .30,
    nmsIou: .45, frameStride: 1, waitWindowSeconds: 60 } : {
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

export function QueueEditor({ queue, clips, saved, deleted, reload, uploaded }: Props): ReactNode {
  const { t, has } = useContent();
  const [form, setForm] = useState(() => initial(queue, clips));
  const [error, setError] = useState('');
  const [working, setWorking] = useState(false);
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
    const operation = queue ? api.updateQueue(queue.id, queue.version, form) : api.createQueue(form);
    void operation.then(saved, (failure: unknown) => setError(errorText(t, has, failure)))
      .finally(() => setWorking(false));
  };
  return <form className="editor-grid" onSubmit={save}>
    <section className="surface">
      <h2>{t('calibration.preview')}</h2>
      {form.sourceId ? <ShapeCanvas key={form.sourceId} clipId={form.sourceId}
        width={selectedClip?.width} height={selectedClip?.height} shape={form} move={move} /> : null}
      <p className="legend">{t('calibration.legend')}</p>
      <QueueSettings form={form} clips={clips} patch={patch} uploaded={uploaded} />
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

function BoundNumber({ label, value, min, max, step, integer, apply }: {
  readonly label: string; readonly value: number; readonly min: number; readonly max: number;
  readonly step: string; readonly integer?: boolean; readonly apply: (next: number) => void;
}): ReactNode {
  return <label>{label}<input type="number" min={min} max={max} step={step} required
    key={`${label}:${value}`} defaultValue={value}
    onBlur={(e) => {
      const next = e.currentTarget.valueAsNumber;
      const valid = Number.isFinite(next) && (!integer || Number.isInteger(next)) && next >= min && next <= max;
      if (valid) apply(next);
    }} /></label>;
}

function UploadField({ onSelect }: { readonly onSelect: (clipId: string) => void }): ReactNode {
  const { t, has } = useContent();
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState('');
  const handleUpload = (file: File | undefined): void => {
    if (!file) return;
    setUploading(true);
    setUploadError('');
    void api.uploadVideo(file).then((clip) => onSelect(clip.id),
      (failure: unknown) => setUploadError(errorText(t, has, failure))).finally(() => setUploading(false));
  };
  return <>
    <label>{t('calibration.upload')}
      <input type="file" accept=".mp4,.webm,video/mp4,video/webm" disabled={uploading}
        onChange={(e) => { handleUpload(e.currentTarget.files?.[0]); e.currentTarget.value = ''; }} />
    </label>
    {uploading ? <StatusMessage kind="info">{t('calibration.uploading')}</StatusMessage> : null}
    {uploadError ? <StatusMessage kind="error">{uploadError}</StatusMessage> : null}
  </>;
}

function QueueSettings({ form, clips, patch, uploaded }: {
  readonly form: QueuePayload; readonly clips: readonly Clip[];
  readonly patch: (value: Partial<QueuePayload>) => void; readonly uploaded?: () => void;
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
    <UploadField onSelect={(id) => { uploaded?.(); patch({ sourceId: id }); }} />
    <label>{t('calibration.name')}<input value={form.name} maxLength={80} required
      onChange={(e) => patch({ name: e.target.value })} /></label>
    <label>{t('calibration.timezone')}<input value={form.timezone} maxLength={80} required
      onChange={(e) => patch({ timezone: e.target.value })} /></label>
    <label>{t('calibration.detector')}
      <select value={form.detector} onChange={(e) => patch({ detector: detectorSchema.parse(e.target.value) })}>
        {detectorSchema.options.map((name) => <option key={name} value={name}>{t(`start.${name}`)}</option>)}
      </select>
    </label>
    <label>{t('calibration.tracker')}
      <select value={form.tracker} onChange={(e) => patch({ tracker: trackerSchema.parse(e.target.value) })}>
        {trackerSchema.options.map((name) => <option key={name} value={name}>{t(`tracker.${name}`)}</option>)}
      </select>
    </label>
    <BoundNumber label={t('calibration.confidence')} value={form.confidence} min={0.05} max={0.99} step=".01"
      apply={(confidence) => patch({ confidence })} />
    <BoundNumber label={t('calibration.nmsIou')} value={form.nmsIou} min={0.05} max={0.95} step=".05"
      apply={(nmsIou) => patch({ nmsIou })} />
    <BoundNumber label={t('calibration.frameStride')} value={form.frameStride} min={1} max={15} step="1" integer
      apply={(frameStride) => patch({ frameStride })} />
    <BoundNumber label={t('calibration.waitWindow')} value={form.waitWindowSeconds} min={10} max={600} step="5"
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
