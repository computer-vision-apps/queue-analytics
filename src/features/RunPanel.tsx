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
import { startRun, type Started } from './startRun';
import type { SummaryState } from '../lib/useSummary';

interface RunProps {
  readonly queue?: Queue;
  readonly id: string;
  readonly state: SummaryState;
  readonly started: (id: string) => void;
  readonly removed: () => void;
  readonly configure: () => void;
  readonly tryDemo?: () => Promise<Started>;
  /** A public demo, where a missing run may belong to another visitor or an ended session. */
  readonly demo: boolean;
}

export function RunPanel(props: RunProps): ReactNode {
  const { queue, id, state, started, removed, configure, tryDemo, demo } = props;
  const { t, has } = useContent();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [replayed, setReplayed] = useState(false);
  const summary = state.summary;
  const freshness = state.freshness ?? 'unknown';
  const work = (operation: () => Promise<unknown>): void => {
    setError('');
    setBusy(true);
    void operation().catch((failure: unknown) => setError(errorText(t, has, failure))).finally(() => setBusy(false));
  };
  const begin = (request: () => Promise<Started>): void => work(async () => {
    setReplayed(false);
    const run = await request();
    setReplayed(run.replayed);
    started(run.id);
  });
  return <div className="workspace">
    <section className="surface run-bar">
      <div>
        <h2>{queue?.name ?? t('overview.noQueue')}</h2>
        <p>{t('overview.startHint')}</p>
      </div>
      <StartControls queue={queue} id={id} state={state} busy={busy} tryDemo={tryDemo}
        configure={configure} start={begin} />
      {replayed ? <StatusMessage kind="info">{t('overview.alreadyStarted')}</StatusMessage> : null}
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
    <RunProblem state={state} demo={demo} clear={removed} />
    <OverlayPlayer key={id} id={id} summary={summary} />
    <RunActions summary={summary} id={id} busy={busy} work={work} state={state} removed={removed} />
  </div>;
}

/** A run that is not there is explained and cleared; anything else can be retried. */
function RunProblem({ state, demo, clear }: {
  readonly state: SummaryState; readonly demo: boolean; readonly clear: () => void;
}): ReactNode {
  const { t, has } = useContent();
  if (!state.error) return null;
  if (state.error.status === 404) return <StatusMessage kind="error">
    <span>{t(demo ? 'overview.unavailableDemo' : 'overview.unavailable')}</span>{' '}
    <button type="button" onClick={clear}>{t('overview.clearRun')}</button>
  </StatusMessage>;
  return <StatusMessage kind="error">
    {errorText(t, has, state.error)} <button type="button" onClick={state.refresh}>{t('common.retry')}</button>
  </StatusMessage>;
}

function StartControls({ queue, id, state, busy, tryDemo, configure, start }: Pick<RunProps,
  'queue' | 'id' | 'state' | 'tryDemo' | 'configure'> & {
  readonly busy: boolean; readonly start: (request: () => Promise<Started>) => void;
}): ReactNode {
  const { t } = useContent();
  const [speed, setSpeed] = useState(4);
  if (!queue) return <div className="actions">
    {tryDemo ? <button type="button" className="primary" disabled={busy}
      onClick={() => start(tryDemo)}>{t('overview.tryDemo')}</button> : null}
    <button className={tryDemo ? undefined : 'primary'} type="button" disabled={busy}
      onClick={configure}>{t('overview.setup')}</button>
  </div>;
  const loadingRun = id !== '' && !state.summary && !state.error;
  return <div className="actions">
    <label>{t('start.speed')}<select value={speed} onChange={(event) => setSpeed(Number(event.target.value))}>
      {[1, 4, 16, 32].map((n) => <option key={n} value={n}>{t('start.speedValue', { n })}</option>)}
    </select></label>
    <button className="primary" type="button" disabled={busy || loadingRun || state.summary?.status === 'RUNNING'}
      onClick={() => start(() => startRun(queue, speed))}>{t('start.run')}</button>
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
