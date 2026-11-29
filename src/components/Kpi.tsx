import type { ReactNode } from 'react';

interface Props {
  readonly label: string;
  readonly value: string;
  readonly note?: string;
  readonly tone?: 'normal' | 'warning';
}

/** One figure with its label and a plain-words caveat. `value` is text so "no data" can show a dash, not a zero. */
export function Kpi({ label, value, note, tone = 'normal' }: Props): ReactNode {
  return (
    <div className={`kpi kpi-${tone}`}>
      <dt>{label}</dt>
      <dd className="kpi-value">{value}</dd>
      {note ? <dd className="kpi-note">{note}</dd> : null}
    </div>
  );
}
