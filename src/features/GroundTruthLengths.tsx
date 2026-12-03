import {
  useEffect, useRef, useState,
  type ChangeEvent, type FormEvent, type ReactNode,
} from 'react';
import { api } from '../api/client';
import type { GroundTruthLength } from '../api/schemas';
import { StatusMessage } from '../components/StatusMessage';
import { useContent } from '../content/context';
import { errorText } from '../lib/errorText';
import { useResource } from '../lib/useResource';
import { ResourceState } from './ResourceState';

type QuickOutcome = 'ENTERED_QUEUE' | 'LEFT_UNSERVED' | 'REACHED_SERVICE';
const QUICK_KEYS: Record<string, QuickOutcome> = {
  j: 'ENTERED_QUEUE', l: 'LEFT_UNSERVED', t: 'REACHED_SERVICE',
};

interface Props {
  readonly id: string;
  readonly annotator?: string;
  readonly onPickEvent: (second: number, outcome: QuickOutcome) => void;
}

export function GroundTruthLengths({ id, annotator, onPickEvent }: Props): ReactNode {
  const { t, has } = useContent();
  const resource = useResource((signal) => api.groundTruth(id, signal), id);
  const [second, setSecond] = useState(0);
  const [length, setLength] = useState(0);
  const [videoUrl, setVideoUrl] = useState('');
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  const panelRef = useRef<HTMLElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);

  useEffect(() => () => { if (videoUrl) URL.revokeObjectURL(videoUrl); }, [videoUrl]);

  useEffect(() => {
    const el = panelRef.current;
    if (!el) return undefined;
    const onKey = (event: globalThis.KeyboardEvent): void => {
      const target = event.target;
      if (!(target instanceof HTMLElement) || !el.contains(target)) return;
      if (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT') return;
      const matched = QUICK_KEYS[event.key.toLowerCase()];
      if (matched) onPickEvent(second, matched);
    };
    el.addEventListener('keydown', onKey);
    return () => el.removeEventListener('keydown', onKey);
  }, [second, onPickEvent]);

  const jump = (nextSecond: number): void => {
    const clamped = Math.max(0, Math.min(10_800, Math.round(nextSecond)));
    setSecond(clamped);
    if (videoRef.current) videoRef.current.currentTime = clamped;
  };
  const chooseFile = (event: ChangeEvent<HTMLInputElement>): void => {
    const file = event.currentTarget.files?.[0];
    setVideoUrl(file ? URL.createObjectURL(file) : '');
  };
  const runMutation = (work: () => Promise<unknown>): void => {
    setProblem('');
    setBusy(true);
    void work().then(() => resource.reload(), (failure: unknown) => setProblem(errorText(t, has, failure)))
      .finally(() => setBusy(false));
  };

  return <section className="truth-panel" ref={panelRef}>
    <h3>{t('adjust.lengthTitle')}</h3>
    <p>{t('adjust.lengthExplainer')}</p>
    <label>{t('adjust.clipFile')}<input type="file" accept="video/mp4,video/webm" onChange={chooseFile} /></label>
    {videoUrl ? <video ref={videoRef} src={videoUrl} controls muted className="review-video"
      onTimeUpdate={(e) => setSecond(Math.floor(e.currentTarget.currentTime))} /> : null}
    <StepBar second={second} onJump={jump} onPick={(outcome) => onPickEvent(second, outcome)} />
    <LengthForm second={second} length={length} busy={busy} onJump={jump} onLength={setLength}
      onSubmit={(e) => {
        e.preventDefault();
        runMutation(() => api.setGroundTruth(id, second, length, annotator));
      }} />
    {problem ? <StatusMessage kind="error">{problem}</StatusMessage> : null}
    <ResourceState resource={resource} />
    <LengthList items={resource.data} busy={busy}
      onRemove={(target) => runMutation(() => api.deleteGroundTruth(id, target))} />
  </section>;
}

function StepBar({ second, onJump, onPick }: {
  readonly second: number; readonly onJump: (s: number) => void; readonly onPick: (o: QuickOutcome) => void;
}): ReactNode {
  const { t } = useContent();
  return <div className="actions">
    <button type="button" onClick={() => onJump(second - 1)}>{t('adjust.stepBack')}</button>
    <button type="button" onClick={() => onJump(second + 1)}>{t('adjust.stepForward')}</button>
    <button type="button" onClick={() => onPick('ENTERED_QUEUE')}>{t('adjust.markJoin')}</button>
    <button type="button" onClick={() => onPick('LEFT_UNSERVED')}>{t('adjust.markLeave')}</button>
    <button type="button" onClick={() => onPick('REACHED_SERVICE')}>{t('adjust.markTill')}</button>
  </div>;
}

function LengthForm({ second, length, busy, onJump, onLength, onSubmit }: {
  readonly second: number; readonly length: number; readonly busy: boolean;
  readonly onJump: (s: number) => void; readonly onLength: (n: number) => void;
  readonly onSubmit: (e: FormEvent) => void;
}): ReactNode {
  const { t } = useContent();
  const numOrZero = (raw: number): number => (Number.isFinite(raw) ? raw : 0);
  return <form onSubmit={onSubmit} className="form-grid">
    <label>{t('adjust.second')}
      <input type="number" min="0" max="10800" step="1" required value={second}
        onChange={(e) => onJump(numOrZero(e.currentTarget.valueAsNumber))} />
    </label>
    <label>{t('adjust.length')}
      <input type="number" min="0" max="500" step="1" required value={length}
        onChange={(e) => onLength(numOrZero(e.currentTarget.valueAsNumber))} />
    </label>
    <button type="submit" disabled={busy}>{t('adjust.saveLength')}</button>
  </form>;
}

function LengthList({ items, onRemove, busy }: {
  readonly items?: readonly GroundTruthLength[];
  readonly onRemove: (second: number) => void;
  readonly busy: boolean;
}): ReactNode {
  const { t } = useContent();
  if (items?.length === 0) return <p>{t('adjust.lengthEmpty')}</p>;
  return <ul>{items?.map((item) => <li key={item.second}>
    {t('adjust.lengthEntry', { second: item.second, length: item.length })}
    {item.annotator !== 'local operator' ? <span>{` (${item.annotator})`}</span> : null}
    <button type="button" disabled={busy} onClick={() => onRemove(item.second)}>
      {t('adjust.deleteLength', { second: item.second })}
    </button>
  </li>)}</ul>;
}
