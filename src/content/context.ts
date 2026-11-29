import { createContext, useContext } from 'react';
import type { Translate } from './types';

export interface ContentContextValue {
  readonly t: Translate;
  readonly has: (key: string) => boolean;
  readonly locale: string;
  /** Locale-aware number formatting (grouping and decimal marks follow the active language). */
  readonly formatNumber: (value: number) => string;
  readonly locales: readonly { code: string; name: string }[];
  readonly setLocale: (code: string) => void;
  /** True when the content file could not be loaded and the bundled copy is being shown. */
  readonly loadProblem: boolean;
  readonly retryLoad: () => void;
}

export const ContentContext = createContext<ContentContextValue | null>(null);

export function useContent(): ContentContextValue {
  const value = useContext(ContentContext);
  if (!value) throw new Error('useContent must be used inside <ContentProvider>');
  return value;
}
