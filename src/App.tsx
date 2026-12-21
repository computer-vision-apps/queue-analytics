import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { api } from './api/client';
import type { AppMeta, Queue, QueuePayload } from './api/schemas';
import { useContent } from './content/context';
import { LanguagePicker } from './components/LanguagePicker';
import { StatusMessage } from './components/StatusMessage';
import { QueueEditor } from './features/QueueEditor';
import { PrivacyPanel } from './features/PrivacyPanel';
import { newQueue } from './features/queueDefaults';
import { ResourceState } from './features/ResourceState';
import { RunPanel } from './features/RunPanel';
import { HistoryPanel, EvaluationPanel } from './features/Review';
import { startRun, type Started } from './features/startRun';
import { errorText } from './lib/errorText';
import { pendingKey, settle, uncertain } from './lib/intents';
import { uploadPermission, wholeMinutes } from './lib/uploadPermission';
import { useResource } from './lib/useResource';
import { useSummary } from './lib/useSummary';
import { useVisit, type Visit } from './lib/useVisit';
import { formatDateTime } from './lib/time';

const tabs = ['overview', 'calibration', 'history', 'evaluation', 'help'] as const;
type Page = typeof tabs[number];

function useWorkspace() {
  const [queueId, setQueueId] = useState('');
  const [runId, setRunId] = useState(() => new URLSearchParams(location.search).get('run') ?? '');
  const [reloadVersion, setReloadVersion] = useState(0);
  const [listVersion, setListVersion] = useState(0);
  const [catalogVersion, setCatalogVersion] = useState(0);
  const visit = useVisit(api.openSession);
  const [seen, setSeen] = useState(0);
  if (seen !== visit.generation) { // the session was replaced: nothing selected under the old one survives
    setSeen(visit.generation);
    setQueueId('');
    setRunId('');
  }
  const { ready, generation } = visit;
  const meta = useResource(api.meta, 'meta');
  const clips = useResource(ready ? api.catalog : null, `catalog:${generation}`, catalogVersion);
  const queues = useResource(ready ? api.queues : null, `queues:${generation}`, listVersion);
  const runs = useResource(ready ? api.runs : null, `runs:${generation}`, listVersion);
  const queue = useResource(
    ready && queueId ? (signal) => api.queue(queueId, signal) : null, `${generation}:${queueId}`, reloadVersion,
  );
  const state = useSummary(api, ready && runId ? runId : null);

  useEffect(() => {
    const url = new URL(location.href);
    if (runId) url.searchParams.set('run', runId);
    else url.searchParams.delete('run');
    history.replaceState(null, '', url);
  }, [runId]);

  const selectRun = (id: string): void => {
    setRunId(id);
    setListVersion((n) => n + 1);
  };
  const reload = (): void => setReloadVersion((n) => n + 1);
  const updateQueues = (id: string): void => {
    setQueueId(id);
    setListVersion((n) => n + 1);
    reload();
  };

  const refreshCatalog = (): void => setCatalogVersion((n) => n + 1);
  return {
    visit, queueId, setQueueId, runId, selectRun, updateQueues, reload,
    refreshCatalog, meta, clips, queues, runs, queue, state,
  };
}

type Workspace = ReturnType<typeof useWorkspace>;
type PageProps = { readonly page: Page; readonly go: (next: Page) => void };

export function App(): ReactNode {
  const { t } = useContent();
  const [page, setPage] = useState<Page>('overview');
  const heading = useRef<HTMLHeadingElement>(null);
  const workspace = useWorkspace();
  const go = (next: Page): void => {
    setPage(next);
    heading.current?.focus();
  };

  return <>
    <a className="skip-link" href="#main">{t('common.skip')}</a>
    <Header page={page} go={go} />
    <main id="main" className="app-main" tabIndex={-1}>
      <DemoBanner meta={workspace.meta.data} />
      <SessionNotice visit={workspace.visit} />
      <div className="page-head"><h1 ref={heading} tabIndex={-1}>{t(`nav.${page}`)}</h1>
        <p>{t(`meta.${page}`)}</p></div>
      <ContentWarning />
      <Selection page={page} state={workspace} />
      <Screen key={workspace.visit.generation} page={page} go={go} state={workspace} heading={heading} />
    </main>
  </>;
}

function Header({ page, go }: PageProps): ReactNode {
  const { t } = useContent();
  return <header className="masthead">
    <div className="masthead-inner"><div className="wordmark"><span aria-hidden="true">▥</span>{t('app.title')}</div>
      <p>{t('app.synthetic')}</p><LanguagePicker /></div>
    <nav aria-label={t('nav.label')}>
      {tabs.map((tab) => <button key={tab} type="button" aria-current={tab === page ? 'page' : undefined}
        onClick={() => go(tab)}>{t(`nav.${tab}`)}</button>)}
    </nav>
  </header>;
}

function DemoBanner({ meta }: { readonly meta?: AppMeta }): ReactNode {
  const { t } = useContent();
  if (!meta?.banner) return null;
  const minutes = wholeMinutes(meta.uploadTtlSeconds);
  return <aside className="demo-banner" role="region" aria-label={t('app.demoTitle')}>
    {meta.uploadsEnabled
      ? t('app.demoBanner', { minutes, seconds: Math.round(meta.maxClipSeconds) })
      : t('app.demoBannerNoUploads', { minutes: wholeMinutes(meta.runRetentionSeconds) })}
  </aside>;
}

function SessionNotice({ visit }: { readonly visit: Visit }): ReactNode {
  const { t, has } = useContent();
  if (visit.error) return <StatusMessage kind="error">
    <span>{visit.error.status === 401 ? t('session.failed') : errorText(t, has, visit.error)}</span>{' '}
    <button type="button" onClick={visit.reopen}>{t('session.reopen')}</button>
  </StatusMessage>;
  if (visit.generation > 0) return <StatusMessage kind="info">{t('session.ended')}</StatusMessage>;
  return visit.ready ? null : <StatusMessage kind="info">{t('session.opening')}</StatusMessage>;
}

function ContentWarning(): ReactNode {
  const { t, loadProblem, retryLoad } = useContent();
  if (!loadProblem) return null;
  return <p role="status">{t('content.problem')} <button type="button" onClick={retryLoad}>
    {t('common.retry')}</button></p>;
}

function Selection({ page, state }: { readonly page: Page; readonly state: Workspace }): ReactNode {
  const { t, locale } = useContent();
  const queueVisible = page === 'overview' || page === 'calibration';
  const runVisible = page === 'overview' || page === 'history' || page === 'evaluation';
  return <>
    {queueVisible ? <>
      <label className="pick">{t('picker.queue')}
        <select value={state.queueId} onChange={(e) => state.setQueueId(e.target.value)}>
          <option value="">{t('picker.new')}</option>
          {state.queues.data?.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </label>
      <ResourceState resource={state.queues} /><ResourceState resource={state.queue} />
    </> : null}
    {runVisible ? <>
      <label className="pick">{t('picker.run')}
        <select value={state.runId} onChange={(e) => state.selectRun(e.target.value)}>
          <option value="">{t('picker.noRun')}</option>
          {state.runs.data?.map((item) => <option key={item.id} value={item.id}>
            {t('picker.runName', { name: item.name, date: formatDateTime(item.createdAt, item.timezone, locale) })}
          </option>)}
        </select>
      </label>
      <ResourceState resource={state.runs} />
    </> : null}
  </>;
}

function Screen({ page, go, state, heading }: PageProps & {
  readonly state: Workspace; readonly heading: RefObject<HTMLHeadingElement | null>;
}): ReactNode {
  const saved = (item: Queue): void => { state.updateQueues(item.id); go('overview'); };
  const deleted = (): void => { state.updateQueues(''); state.selectRun(''); heading.current?.focus(); };
  switch (page) {
    case 'overview': return <Overview state={state} configure={() => go('calibration')} />;
    case 'calibration': return <Setup state={state} saved={saved} deleted={deleted} />;
    case 'history': return <HistoryPanel id={state.runId} summary={state.state.summary} />;
    case 'evaluation': return <EvaluationPanel id={state.runId} />;
    case 'help': return <PrivacyPanel meta={state.meta.data} />;
  }
}

/**
 * "Try demo" is one intent made of two requests. Its key is kept until the run is confirmed, so a retry after a lost
 * reply reuses the queue it already made rather than adding another.
 */
async function startDemo(payload: QueuePayload, created: (id: string) => void): Promise<Started> {
  const intent = `demo:${JSON.stringify(payload)}`;
  try {
    const queue = await api.createQueue(payload, pendingKey(intent));
    created(queue.id);
    const run = await startRun(queue, 4);
    settle(intent);
    return run;
  } catch (failure) {
    if (!uncertain(failure)) settle(intent);
    throw failure;
  }
}

function Overview({ state, configure }: { readonly state: Workspace; readonly configure: () => void }): ReactNode {
  const { t } = useContent();
  // A link to a run that is not there must not hide the way to start afresh.
  const idle = !state.queueId && (!state.runId || state.state.error?.status === 404);
  const demo = idle ? state.clips.data?.find((clip) => clip.id === 'orderly' && clip.available) : undefined;
  return <RunPanel queue={state.queue.data} id={state.runId} state={state.state}
    started={state.selectRun} removed={() => state.selectRun('')} configure={configure}
    demo={state.meta.data?.mode === 'demo'}
    tryDemo={demo ? () => startDemo({ ...newQueue(demo), name: t('picker.orderly') }, state.updateQueues) : undefined}
  />;
}

function Setup({ state, saved, deleted }: {
  readonly state: Workspace; readonly saved: (queue: Queue) => void; readonly deleted: () => void;
}): ReactNode {
  const { t } = useContent();
  const { clips, queue, queueId, reload, refreshCatalog, meta } = state;
  return <>
    <ResourceState resource={clips} />
    {clips.data?.length === 0 ? <p>{t('calibration.noClips')}</p> : null}
    {clips.data && (!queueId || queue.data)
      ? <QueueEditor key={`${queueId}:${queue.data?.version}`} queue={queue.data} clips={clips.data}
        saved={saved} deleted={deleted} reload={reload} uploaded={refreshCatalog}
        uploads={uploadPermission(meta, location.host)} recheck={meta.reload} />
      : null}
  </>;
}
