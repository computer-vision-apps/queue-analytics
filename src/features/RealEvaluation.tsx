import type { ReactNode } from 'react';
import type { FailureGalleryItem, RealEvaluation, RealMatrixRow } from '../api/schemas';
import { useContent } from '../content/context';

type Formatter = (value: number, maximumFractionDigits?: number) => string;

function formatNullable(value: number | null, format: Formatter, blank: string, digits = 2): string {
  return value === null ? blank : format(value, digits);
}

function formatPair(
  pair: readonly [number | null, number | null], format: Formatter, blank: string, digits = 2,
): string {
  return `${formatNullable(pair[0], format, blank, digits)} / ${formatNullable(pair[1], format, blank, digits)}`;
}

function formatSigned(value: number | null, format: Formatter, blank: string): string {
  if (value === null) return blank;
  const formatted = format(value, 1);
  return value > 0 ? `+${formatted}` : formatted;
}

function MatrixRowView({ row }: { readonly row: RealMatrixRow }): ReactNode {
  const { t, formatNumber } = useContent();
  const blank = t('common.blank');
  const wait = `${formatNullable(row.waitMaeSeconds, formatNumber, blank, 1)} / ` +
    formatSigned(row.waitBiasSeconds, formatNumber, blank);
  return <tr>
    <td>{t(`start.${row.detector}`)}</td>
    <td>{t(`tracker.${row.tracker}`)}</td>
    <td>{t('eval.sampleCoverage', { usable: row.usableSeconds, total: row.totalSeconds })}</td>
    <td>{formatNullable(row.lengthMae, formatNumber, blank, 2)}</td>
    <td>{formatPair([row.joinPrecision, row.joinRecall], formatNumber, blank)}</td>
    <td>{formatPair([row.leavePrecision, row.leaveRecall], formatNumber, blank)}</td>
    <td>{formatPair([row.tillPrecision, row.tillRecall], formatNumber, blank)}</td>
    <td>{formatNullable(row.dwellMaeSeconds, formatNumber, blank, 2)}</td>
    <td>{wait}</td>
    <td>{formatNullable(row.idf1, formatNumber, blank, 3)}</td>
    <td>{formatPair([row.p50Ms, row.p95Ms], formatNumber, blank, 1)}</td>
  </tr>;
}

function FailureGalleryGrid({ items }: { readonly items: readonly FailureGalleryItem[] }): ReactNode {
  const { t } = useContent();
  return <div className="failure-gallery">
    <h3>{t('eval.real.failuresTitle')}</h3>
    <p>{t('eval.real.failuresExplainer')}</p>
    <div className="failure-grid">
      {items.map((item) => <figure className="failure-card" key={item.image}>
        <img
          src={`/api/v1/evaluation/failures/${item.image}`}
          alt={`${item.clipId} (${item.detector} + ${item.tracker}): ${item.title}`}
          loading="lazy"
        />
        <figcaption>
          <strong>{item.title}</strong>
          <p>{item.reason}</p>
          <p className="failure-note">{item.metricNote}</p>
        </figcaption>
      </figure>)}
    </div>
  </div>;
}

export function RealEvaluationSection({ data }: { readonly data?: RealEvaluation }): ReactNode {
  const { t } = useContent();
  return <section className="surface">
    <h2>{t('eval.real.title')}</h2>
    <p>{t('eval.real.explainer')}</p>
    {data ? <>
      <p>{t('eval.env', {
        cpu: data.environment.cpu,
        cores: data.environment.logicalCores,
        opencv: data.environment.opencv,
      })}</p>
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- keyboard access to a scroll region */}
      <div className="scroll-table" tabIndex={0} role="region" aria-label={t('eval.real.tableLabel')}>
        <table aria-label={t('eval.real.tableLabel')}>
          <thead><tr>
            <th scope="col">{t('calibration.detector')}</th>
            <th scope="col">{t('calibration.tracker')}</th>
            <th scope="col">{t('eval.real.usable')}</th>
            <th scope="col">{t('eval.real.lengthMae')}</th>
            <th scope="col">{t('eval.real.joinPr')}</th>
            <th scope="col">{t('eval.real.leavePr')}</th>
            <th scope="col">{t('eval.real.tillPr')}</th>
            <th scope="col">{t('eval.real.dwellMae')}</th>
            <th scope="col">{t('eval.real.waitMaeBias')}</th>
            <th scope="col">{t('eval.real.idf1')}</th>
            <th scope="col">{t('eval.real.latency')}</th>
          </tr></thead>
          <tbody>{data.matrix.map((row) => <MatrixRowView key={`${row.detector}:${row.tracker}`} row={row} />)}</tbody>
        </table>
      </div>
      <FailureGalleryGrid items={data.failureGallery} />
    </> : <p>{t('eval.real.empty')}</p>}
  </section>;
}
