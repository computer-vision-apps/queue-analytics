import type { ReactNode } from 'react';

interface Props {
  /** The accessible name of the region: the same words as the table's caption. */
  readonly label: string;
  readonly children: ReactNode;
}

/**
 * A table that may be wider than the screen scrolls sideways inside this region. The region is focusable and named,
 * so a keyboard user can reach it and scroll it with the arrow keys (WCAG 2.1.1); axe flags a scrollable region
 * that is not.
 */
export function TableScroll({ label, children }: Props): ReactNode {
  return (
    // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a scrollable region must be keyboard focusable
    <div className="table-wrap" role="region" aria-label={label} tabIndex={0}>
      {children}
    </div>
  );
}
