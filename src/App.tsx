import { useRef, useState, type ReactNode, type RefObject } from 'react';
import { api } from './api/client';
import type { AppMeta, Queue } from './api/schemas';
import { useContent } from './content/context';
import { LanguagePicker } from './components/LanguagePicker';
import { QueueEditor } from './features/QueueEditor';
import { ResourceState } from './features/ResourceState';
import { RunPanel } from './features/RunPanel';
import { HistoryPanel, EvaluationPanel } from './features/Review';
import { useResource } from './lib/useResource';
import { useSummary } from './lib/useSummary';
import { formatDateTime } from './lib/time';

const tabs = ['overview', 'calibration', 'history', 'evaluation', 'help'] as const;
type Page = typeof tabs[number];

function useWorkspace() {
  const [queueId, setQueueId] = useState('');
  const [runId, setRunId] = useState(() => new URLSearchParams(location.search).get('run') ?? '');
  const [reloadVersion, setReloadVersion] = useState(0);
  const [listVersion, setListVersion] = useState(0);
  const [catalogVersion, setCatalogVersion] = useState(0);
  const clips = useResource(api.catalog, 'catalog', catalogVersion);
  const meta = useResource(api.meta, 'meta');
  const queues = useResource(api.queues, 'queues', listVersion);
  const runs = useResource(api.runs, 'runs', listVersion);
  const queue = useResource(queueId ? (signal) => api.queue(queueId, signal) : null, queueId, reloadVersion);
  const state = useSummary(api, runId || null);

  const selectRun = (id: string): void => {
    setRunId(id);
    setListVersion((n) => n + 1);
    const url = new URL(location.href);
    if (id) url.searchParams.set('run', id);
    else url.searchParams.delete('run');
    history.replaceState(null, '', url);
  };
  const reload = (): void => setReloadVersion((n) => n + 1);
  const updateQueues = (id: string): void => {
    setQueueId(id);
    setListVersion((n) => n + 1);
    reload();
  };

  const refreshCatalog = (): void => setCatalogVersion((n) => n + 1);
  return {
    queueId, setQueueId, runId, selectRun, updateQueues, reload,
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
      <div className="page-head"><h1 ref={heading} tabIndex={-1}>{t(`nav.${page}`)}</h1>
        <p>{t(`meta.${page}`)}</p></div>
      <ContentWarning />
      <Selection page={page} state={workspace} />
      <Screen page={page} go={go} state={workspace} heading={heading} />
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
  const minutes = Math.max(1, Math.round(meta.uploadTtlSeconds / 60));
  return <aside className="demo-banner" role="region" aria-label={t('app.demoTitle')}>
    {t('app.demoBanner', { minutes, seconds: Math.round(meta.maxClipSeconds) })}
  </aside>;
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
  const { t } = useContent();
  const saved = (item: Queue): void => { state.updateQueues(item.id); go('overview'); };
  const deleted = (): void => { state.updateQueues(''); state.selectRun(''); heading.current?.focus(); };
  switch (page) {
    case 'overview': return <RunPanel queue={state.queue.data} id={state.runId} state={state.state}
      started={state.selectRun} removed={() => state.selectRun('')} configure={() => go('calibration')} />;
    case 'calibration': return <Setup state={state} saved={saved} deleted={deleted} />;
    case 'history': return <HistoryPanel id={state.runId} summary={state.state.summary} />;
    case 'evaluation': return <EvaluationPanel id={state.runId} />;
    case 'help': return <section className="surface privacy">
      <h2>{t('help.privacy.title')}</h2><p>{t('help.privacy.body')}</p>
      <h2>{t('help.limits.title')}</h2><p>{t('help.limits.body')}</p>
    </section>;
  }
}

function Setup({ state, saved, deleted }: {
  readonly state: Workspace; readonly saved: (queue: Queue) => void; readonly deleted: () => void;
}): ReactNode {
  const { t } = useContent();
  const { clips, queue, queueId, reload, refreshCatalog } = state;
  return <>
    <ResourceState resource={clips} />
    {clips.data?.length === 0 ? <p>{t('calibration.noClips')}</p> : null}
    {clips.data && (!queueId || queue.data)
      ? <QueueEditor key={`${queueId}:${queue.data?.version}`} queue={queue.data} clips={clips.data}
        saved={saved} deleted={deleted} reload={reload} uploaded={refreshCatalog} />
      : null}
  </>;
}
