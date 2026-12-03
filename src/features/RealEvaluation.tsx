import type { ReactNode } from 'react';
import { api } from '../api/client';
import type { FailureGalleryItem, ProvenanceMatrixRow, RealEvaluation, RealMatrixRow } from '../api/schemas';
import { useContent } from '../content/context';

type Formatter = (value: number, maximumFractionDigits?: number) => string;

function formatNullable(value: number | null | undefined, format: Formatter, blank: string, digits = 2): string {
  return value === null || value === undefined ? blank : format(value, digits);
}

function formatPair(
  pair: readonly [number | null | undefined, number | null | undefined],
  format: Formatter,
  blank: string,
  digits = 2,
): string {
  return `${formatNullable(pair[0], format, blank, digits)} / ${formatNullable(pair[1], format, blank, digits)}`;
}

function formatSigned(value: number | null | undefined, format: Formatter, blank: string): string {
  if (value === null || value === undefined) return blank;
  const formatted = format(value, 1);
  return value > 0 ? `+${formatted}` : formatted;
}

interface WaitViewSpec {
  readonly mae: number | null | undefined;
  readonly bias: number | null | undefined;
  readonly samples?: number;
  readonly eligible?: number;
}

function formatWait(wait: WaitViewSpec, format: Formatter, blank: string): string {
  const base = `${formatNullable(wait.mae, format, blank, 1)} / ${formatSigned(wait.bias, format, blank)}`;
  if (wait.samples !== undefined && wait.eligible !== undefined && wait.eligible > 0) {
    return `${base} (${wait.samples}/${wait.eligible})`;
  }
  return base;
}

function MatrixRowView({ row }: { readonly row: RealMatrixRow }): ReactNode {
  const { t, formatNumber } = useContent();
  const blank = t('common.blank');
  const entryWait = formatWait({
    mae: row.entryWaitMaeSeconds ?? row.waitMaeSeconds,
    bias: row.entryWaitBiasSeconds ?? row.waitBiasSeconds,
    samples: row.entryWaitSamples,
    eligible: row.entryWaitEligible,
  }, formatNumber, blank);
  const retroWait = formatWait({
    mae: row.retrospectiveWaitMaeSeconds,
    bias: row.retrospectiveWaitBiasSeconds,
  }, formatNumber, blank);
  return <tr>
    <td>{t(`start.${row.detector}`)}</td>
    <td>{t(`tracker.${row.tracker}`)}</td>
    <td>{row.frameSteps ?? blank}</td>
    <td>{t('eval.sampleCoverage', { usable: row.usableSeconds, total: row.totalSeconds })}</td>
    <td>{formatNullable(row.lengthMae, formatNumber, blank, 2)}</td>
    <td>{formatPair([row.joinPrecision, row.joinRecall], formatNumber, blank)}</td>
    <td>{formatPair([row.leavePrecision, row.leaveRecall], formatNumber, blank)}</td>
    <td>{formatPair([row.tillPrecision, row.tillRecall], formatNumber, blank)}</td>
    <td>{formatNullable(row.timestampMaeSeconds, formatNumber, blank, 2)}</td>
    <td>{formatNullable(row.arrivalRateMaePerMin, formatNumber, blank, 2)}</td>
    <td>{formatNullable(row.dwellMaeSeconds, formatNumber, blank, 2)}</td>
    <td>{entryWait}</td>
    <td>{retroWait}</td>
    <td>{formatNullable(row.idf1, formatNumber, blank, 3)}</td>
    <td>{formatPair([row.p50Ms, row.p95Ms], formatNumber, blank, 1)}</td>
  </tr>;
}

function ProvenanceTable({ rows }: { readonly rows: readonly ProvenanceMatrixRow[] }): ReactNode {
  const { t, formatNumber } = useContent();
  const blank = t('common.blank');
  const groupLabel = (row: ProvenanceMatrixRow): string => {
    if (row.group === 'mot17_derived') return t('eval.real.groupMot17');
    if (row.group === 'wikimedia_draft') return t('eval.real.groupWikimedia');
    return row.label;
  };
  return <>
    <h3>{t('eval.real.provenanceTitle')}</h3>
    {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- keyboard access to a scroll region */}
    <div className="scroll-table" tabIndex={0} role="region" aria-label={t('eval.real.provenanceTitle')}>
      <table aria-label={t('eval.real.provenanceTitle')}>
        <thead><tr>
          <th scope="col">{t('eval.real.provenanceGroup')}</th>
          <th scope="col">{t('calibration.detector')}</th>
          <th scope="col">{t('calibration.tracker')}</th>
          <th scope="col">{t('eval.real.usable')}</th>
          <th scope="col">{t('eval.real.lengthMae')}</th>
          <th scope="col">{t('eval.real.tillPr')}</th>
          <th scope="col">{t('eval.real.dwellMae')}</th>
          <th scope="col">{t('eval.real.entryWaitMaeBias')}</th>
          <th scope="col">{t('eval.real.idf1')}</th>
        </tr></thead>
        <tbody>{rows.map((row) => <tr key={`${row.group}:${row.detector}:${row.tracker}`}>
          <td>{groupLabel(row)}</td>
          <td>{t(`start.${row.detector}`)}</td>
          <td>{t(`tracker.${row.tracker}`)}</td>
          <td>{t('eval.sampleCoverage', { usable: row.usableSeconds, total: row.totalSeconds })}</td>
          <td>{formatNullable(row.lengthMae, formatNumber, blank, 2)}</td>
          <td>{formatPair([row.tillPrecision, row.tillRecall], formatNumber, blank)}</td>
          <td>{formatNullable(row.dwellMaeSeconds, formatNumber, blank, 2)}</td>
          <td>{formatWait({
            mae: row.entryWaitMaeSeconds ?? row.waitMaeSeconds,
            bias: row.entryWaitBiasSeconds ?? row.waitBiasSeconds,
            samples: row.entryWaitSamples,
            eligible: row.entryWaitEligible,
          }, formatNumber, blank)}</td>
          <td>{formatNullable(row.idf1, formatNumber, blank, 3)}</td>
        </tr>)}</tbody>
      </table>
    </div>
  </>;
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
      {data.provenance ? <p className="notice">{t('eval.real.provenancePending', {
        mot17: data.provenance.humanTrajectories.join(', '),
        wikimedia: data.provenance.uncheckedVisualDrafts.join(', '),
        status: data.provenance.humanQueueReview,
      })}</p> : null}
      <p><a className="download" href={api.blindExportUrl(undefined, 'test')} download>{t('eval.real.blindExport')}</a></p>
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- keyboard access to a scroll region */}
      <div className="scroll-table" tabIndex={0} role="region" aria-label={t('eval.real.tableLabel')}>
        <table aria-label={t('eval.real.tableLabel')}>
          <thead><tr>
            <th scope="col">{t('calibration.detector')}</th>
            <th scope="col">{t('calibration.tracker')}</th>
            <th scope="col">{t('eval.real.frames')}</th>
            <th scope="col">{t('eval.real.usable')}</th>
            <th scope="col">{t('eval.real.lengthMae')}</th>
            <th scope="col">{t('eval.real.joinPr')}</th>
            <th scope="col">{t('eval.real.leavePr')}</th>
            <th scope="col">{t('eval.real.tillPr')}</th>
            <th scope="col">{t('eval.real.timestampMae')}</th>
            <th scope="col">{t('eval.real.arrivalMae')}</th>
            <th scope="col">{t('eval.real.dwellMae')}</th>
            <th scope="col">{t('eval.real.entryWaitMaeBias')}</th>
            <th scope="col">{t('eval.real.retroWaitMaeBias')}</th>
            <th scope="col">{t('eval.real.idf1')}</th>
            <th scope="col">{t('eval.real.latency')}</th>
          </tr></thead>
          <tbody>{data.matrix.map((row) => <MatrixRowView key={`${row.detector}:${row.tracker}`} row={row} />)}</tbody>
        </table>
      </div>
      {data.provenanceBreakdown?.length ? <ProvenanceTable rows={data.provenanceBreakdown} /> : null}
      <FailureGalleryGrid items={data.failureGallery} />
    </> : <p>{t('eval.real.empty')}</p>}
  </section>;
}
