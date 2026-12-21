import type { ReactNode } from 'react';
import { api } from '../api/client';
import type { Summary, Timeline } from '../api/schemas';
import { useContent } from '../content/context';
import { formatMediaTime } from '../lib/time';
import { useResource } from '../lib/useResource';
import { ResourceState } from './ResourceState';
import { Annotations } from './Annotations';
import { RealEvaluationSection } from './RealEvaluation';

export function HistoryPanel({ id, summary }: { readonly id: string; readonly summary?: Summary }): ReactNode {
  const { t } = useContent();
  const points = useResource(id ? (signal) => api.timeline(id, signal) : null, id, summary?.mediaSeconds ?? undefined);
  if (!id) return <p>{t('picker.noRun')}</p>;
  const samples = points.data;
  return <section className="surface">
    <h2>{summary?.name ?? t('history.title')}</h2>
    <p>{t('history.description')}</p>
    <ResourceState resource={points} />
    {samples ? <HistoryDisplay points={samples} /> : null}
    {summary?.freshness !== 'final' ? <p>{t('history.partialExport')}</p> : null}
    <a className="download" href={api.exportUrl(id)} download>{t('history.csv')}</a>
  </section>;
}

function HistoryDisplay({ points }: { readonly points: readonly Timeline[] }): ReactNode {
  const { t, formatNumber } = useContent();
  if (points.length === 0) return <p>{t('history.empty')}</p>;
  const max = Math.max(1, ...points.map((p) => p.observedQueueLength ?? 0));
  return <>
    <svg viewBox={`0 0 ${points.length} 24`} preserveAspectRatio="none" role="img" aria-label={t('chart.label')}
      className="chart">
      {points.map((point, index) => point.observedQueueLength === null ? null : <rect
        key={point.mediaSeconds} x={index + .06} y={23 - (point.observedQueueLength / max) * 19}
        width={.88} height={1 + (point.observedQueueLength / max) * 19} />)}
    </svg>
    {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- keyboard access to a scroll region */}
    <div className="scroll-table" role="region" tabIndex={0} aria-label={t('history.title')}>
      <table><thead><tr>
        <th scope="col">{t('history.clipTime')}</th><th scope="col">{t('summary.length')}</th>
        <th scope="col">{t('history.confidence')}</th>
        <th scope="col">{t('summary.joins')}</th><th scope="col">{t('summary.reached')}</th>
        <th scope="col">{t('summary.left')}</th><th scope="col">{t('summary.lost')}</th>
      </tr></thead><tbody>
        {points.map((point) => <tr key={point.mediaSeconds}><td>{formatMediaTime(point.mediaSeconds)}</td>
          <td>{point.observedQueueLength === null ? t('common.blank') : formatNumber(point.observedQueueLength)}</td>
          <td>{point.confidence === null ? t('common.blank') : formatNumber(point.confidence)}</td>
          <td>{formatNumber(point.joinCount)}</td><td>{formatNumber(point.reachedTill)}</td>
          <td>{formatNumber(point.leftUnserved)}</td><td>{formatNumber(point.lost)}</td></tr>)}
      </tbody></table>
    </div>
  </>;
}

export function EvaluationPanel({ id }: { readonly id: string }): ReactNode {
  const { t, has, formatNumber } = useContent();
  const evaluation = useResource(api.evaluation, 'evaluation');
  const result = evaluation.data;
  return <>
    {result ? <RealEvaluationSection data={result.realEvaluation} /> : null}
    <section className="surface">
      <h2>{t('eval.title')}</h2><p>{t('eval.explainer')}</p>
      <ResourceState resource={evaluation} />
      {result ? <>
        <p>{t('eval.env', { cpu: result.environment.cpu, cores: result.environment.logicalCores,
          opencv: result.environment.opencv })}</p>
        {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- keyboard access to a scroll region */}
        <div className="scroll-table" tabIndex={0} role="region" aria-label={t('eval.title')}>
          <table aria-label={t('eval.title')}><thead><tr><th scope="col">{t('eval.scene')}</th>
            <th scope="col">{t('eval.split')}</th>
            <th scope="col">{t('calibration.detector')}</th><th scope="col">{t('eval.mae')}</th>
            <th scope="col">{t('eval.usable')}</th><th scope="col">{t('eval.p95')}</th></tr></thead>
            <tbody>{result.scenes.map((row) => <tr key={`${row.scene}:${row.experiment ?? row.detector}`}>
              <td>{has(`picker.${row.scene}`) ? t(`picker.${row.scene}`) : row.scene}</td>
              <td>{t(`eval.split.${row.split}`)}</td><td>{row.experiment ?? t(`start.${row.detector}`)}</td>
              <td>{row.lengthMae === null ? t('common.blank') : formatNumber(row.lengthMae)}</td>
              <td>{t('eval.sampleCoverage', { usable: row.usableSamples, total: row.sampledSeconds })}</td>
              <td>{formatNumber(row.p95Ms)}</td></tr>)}</tbody></table>
        </div>
      </> : null}
    </section>
    {id ? <Annotations key={id} id={id} /> : <p>{t('picker.noRun')}</p>}
  </>;
}
