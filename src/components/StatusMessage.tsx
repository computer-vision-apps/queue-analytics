import type { ReactNode } from 'react';

interface Props {
  readonly kind: 'info' | 'error' | 'success';
  readonly children: ReactNode;
  readonly action?: { readonly label: string; readonly onClick: () => void };
}

/** A banner that screen readers announce: `alert` for errors, polite `status` otherwise. */
export function StatusMessage({ kind, children, action }: Props): ReactNode {
  return (
    <div className={`banner ${kind === 'info' ? '' : kind}`.trim()} role={kind === 'error' ? 'alert' : 'status'}>
      <span>{children}</span>
      {action ? (
        <button type="button" onClick={action.onClick}>
          {action.label}
        </button>
      ) : null}
    </div>
  );
}
