import type { ReactNode } from 'react';
import type { Freshness } from '../api/schemas';
import { useContent } from '../content/context';
import type { Connection } from '../lib/useSummary';

/** Each state has its own shape AND its own words, so it never depends on colour alone. */
const SHAPES: Record<Freshness, ReactNode> = {
  live: <circle cx="8" cy="8" r="6" fill="currentColor" />,
  stale: <path d="M8 2 15 14H1Z" fill="none" stroke="currentColor" strokeWidth="2" />,
  final: <rect x="3" y="3" width="10" height="10" fill="currentColor" />,
  unknown: <path d="M8 1 15 8 8 15 1 8Z" fill="none" stroke="currentColor" strokeWidth="2" strokeDasharray="3 2" />,
};

interface Props {
  readonly freshness: Freshness;
  readonly connection?: Connection;
  /** The page has heard nothing from the server for a while, which is why a live run is shown as stale. */
  readonly silent?: boolean;
}

export function FreshnessBadge({ freshness, connection, silent = false }: Props): ReactNode {
  const { t, has } = useContent();
  const link = connection !== undefined && has(`stream.${connection}`) ? t(`stream.${connection}`) : null;
  return (
    <p className={`badge badge-${freshness}`}>
      <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" focusable="false">
        {SHAPES[freshness]}
      </svg>
      <span className="badge-status" role="status" aria-atomic="true">
        <strong>{t(`freshness.${freshness}`)}</strong>
        <span className="badge-detail">{silent ? t('freshness.silent.detail') : t(`freshness.${freshness}.detail`)}</span>
      </span>
      {link ? <span className="badge-link">{link}</span> : null}
    </p>
  );
}
