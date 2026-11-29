import type { ReactNode } from 'react';
import { useContent } from '../content/context';

interface Props<T extends string> {
  readonly tabs: readonly T[];
  readonly active: T;
  readonly onSelect: (tab: T) => void;
}

/** Section navigation. `aria-current="page"` (not colour alone) marks where you are. */
export function MainNav<T extends string>({ tabs, active, onSelect }: Props<T>): ReactNode {
  const { t } = useContent();
  return (
    <nav className="main-nav" aria-label={t('nav.label')}>
      <ul>
        {tabs.map((id) => (
          <li key={id}>
            <button type="button" aria-current={active === id ? 'page' : undefined} onClick={() => onSelect(id)}>
              {t(`nav.${id}`)}
            </button>
          </li>
        ))}
      </ul>
    </nav>
  );
}
