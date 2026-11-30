import { useState, type ReactNode } from 'react';
import { api } from '../api/client';
import type { Queue, Summary } from '../api/schemas';
import { ConfirmDelete } from '../components/ConfirmDelete';
import { FreshnessBadge } from '../components/FreshnessBadge';
import { StatusMessage } from '../components/StatusMessage';
import { useContent } from '../content/context';
import { errorText } from '../lib/errorText';
import { Metrics } from './RunMetrics';
import { OverlayPlayer } from './OverlayPlayer';
import type { SummaryState } from '../lib/useSummary';

interface RunProps {
  readonly queue?: Queue;
  readonly id: string;
  readonly state: SummaryState;
  readonly started: (id: string) => void;
  readonly removed: () => void;
  readonly configure: () => void;
}

export function RunPanel({ queue, id, state, started, removed, configure }: RunProps): ReactNode {
  const { t, has } = useContent();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [speed, setSpeed] = useState(4);
  const summary = state.summary;
  const freshness = state.freshness ?? 'unknown';
  const work = (operation: () => Promise<unknown>): void => {
    setError('');
    setBusy(true);
    void operation().catch((failure: unknown) => setError(errorText(t, has, failure))).finally(() => setBusy(false));
  };
  return <div className="workspace">
    <section className="surface run-bar">
      <div>
        <h2>{queue?.name ?? t('overview.noQueue')}</h2>
        <p>{t('overview.startHint')}</p>
      </div>
      {queue ? <div className="actions">
        <label>{t('start.speed')}<select value={speed} onChange={(event) => setSpeed(Number(event.target.value))}>
          {[1, 4, 16, 32].map((n) => <option key={n} value={n}>{t('start.speedValue', { n })}</option>)}
        </select></label>
        <button className="primary" type="button" disabled={busy || summary?.status === 'RUNNING'}
          onClick={() => work(async () => { started((await api.start(queue.id, queue.sourceId, speed)).id); })}>
          {t('start.run')}
        </button>
      </div> : <button className="primary" type="button" onClick={configure}>{t('overview.setup')}</button>}
      {error ? <StatusMessage kind="error">{error}</StatusMessage> : null}
    </section>
    <div className="monitor-grid">
      <section className="surface">
        <h2>{t('feed.title')}</h2>
        <FreshnessBadge freshness={freshness} connection={state.connection} silent={state.silent} />
        <LivePicture key={id} id={id} summary={summary} />
      </section>
      <section className="surface">
        <h2>{t('summary.title')}</h2>
        <Metrics summary={summary} current={freshness === 'live' || freshness === 'final'} />
      </section>
    </div>
    {state.error ? <StatusMessage kind="error">
      {errorText(t, has, state.error)} <button type="button" onClick={state.refresh}>{t('common.retry')}</button>
    </StatusMessage> : null}
    <OverlayPlayer key={id} id={id} summary={summary} />
    <RunActions summary={summary} id={id} busy={busy} work={work} state={state} removed={removed} />
  </div>;
}

function LivePicture({ id, summary }: { readonly id: string; readonly summary?: Summary }): ReactNode {
  const { t } = useContent();
  const [paused, setPaused] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const latest = id && summary && summary.mediaSeconds !== null
    ? `${api.previewUrl(id)}?frame=${summary.mediaSeconds}&seen=${summary.asOf ?? ''}` : '';
  const src = paused ?? latest;
  return <>
    <div className="feed-frame">
      {src && failed !== src ? <img src={src} alt={t('feed.alt')} onError={() => setFailed(src)} /> :
        <p>{t('feed.wait')}</p>}
    </div>
    <button type="button" disabled={!latest} onClick={() => setPaused(paused === null ? latest : null)}>
      {t(paused === null ? 'feed.pause' : 'feed.play')}
    </button>
  </>;
}


function RunActions({ summary, id, busy, work, state, removed }: {
  readonly summary?: Summary;
  readonly id: string;
  readonly busy: boolean;
  readonly work: (operation: () => Promise<unknown>) => void;
  readonly state: SummaryState;
  readonly removed: () => void;
}): ReactNode {
  const { t } = useContent();
  if (!summary) return null;
  return <section className="surface">
      <h2>{summary.name}</h2>
      <p>{t(`status.${summary.status}`)}</p>
      <p>{t('summary.detector', { name: t(`start.${summary.detector}`),
        version: summary.algorithmVersion ?? t('common.blank') })}</p>
      {summary.errorCode ? <StatusMessage kind="error">{t(`error.${summary.errorCode}`)}</StatusMessage> : null}
      <div className="actions">
        {summary.status === 'RUNNING' || summary.status === 'INTERRUPTED' ?
          <button type="button" disabled={busy} onClick={() => work(async () => {
            await api.command(id, summary.status === 'RUNNING' ? 'stop' : 'resume');
            state.refresh();
          })}>{t(summary.status === 'RUNNING' ? 'session.stop' : 'session.resume')}</button> : null}
        {summary.status !== 'RUNNING' ? <ConfirmDelete open={t('session.delete')}
          warning={t('session.deleteWarning')} onConfirm={() => api.deleteRun(id)} onDeleted={removed} /> : null}
      </div>
    </section>;
}
