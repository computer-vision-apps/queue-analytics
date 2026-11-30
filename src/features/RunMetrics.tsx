import type { ReactNode } from 'react';
import type { Summary } from '../api/schemas';
import { useContent } from '../content/context';
import { formatClock, formatMediaTime } from '../lib/time';

function Numbers({ data, current }: { readonly data: Summary; readonly current: boolean }): ReactNode {
  const { t, formatNumber } = useContent();
  const { departCount } = data;
  const values = [
    ['summary.length', current ? data.observedQueueLength : null],
    ['summary.joins', data.joinCount], ['summary.reached', departCount.reachedService],
    ['summary.left', departCount.leftUnserved], ['summary.lost', departCount.lost],
    ['summary.p50', data.dwellSecondsP50], ['summary.p90', data.dwellSecondsP90], ['summary.samples', data.sampleCount],
  ] as const;
  return <dl className="metric-grid">
    {values.map(([key, value], index) => {
      const seconds = key === 'summary.p50' || key === 'summary.p90';
      return <div className={index === 0 ? 'metric lead' : 'metric'} key={key}><dt>{t(key)}</dt>
        <dd>{value === null ? t('common.blank') : seconds
          ? t('summary.seconds', { time: formatNumber(Math.round(value * 10) / 10) })
          : formatNumber(value)}</dd></div>;
    })}
  </dl>;
}

export function Metrics({ summary, current }: { readonly summary?: Summary; readonly current: boolean }): ReactNode {
  const { t, locale, formatNumber } = useContent();
  const blank = t('common.blank');
  if (!summary?.hasData) return <p>{blank} {t('freshness.unknown.detail')}</p>;
  const { confidence, mediaSeconds, asOf, timezone, latencyMsP50, latencyMsP95 } = summary;
  return <>
    <Numbers data={summary} current={current} />
    <p>{t('summary.confidence', { value: current && confidence !== null ? formatNumber(confidence) : blank })}</p>
    {latencyMsP50 != null && latencyMsP95 != null
      ? <p>{t('summary.latency', { p50: formatNumber(latencyMsP50), p95: formatNumber(latencyMsP95) })}</p>
      : null}
    <p>{t('summary.asOf', { time: formatClock(asOf, timezone, locale) })}</p>
    <p>{t('summary.clipTime', { time: mediaSeconds === null ? blank : formatMediaTime(mediaSeconds) })}</p>
    <p className="notice">{t('summary.uncertainty')}</p>
  </>;
}
