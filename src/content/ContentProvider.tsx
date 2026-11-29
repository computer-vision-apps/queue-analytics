import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { ContentContext, type ContentContextValue } from './context';
import { createTranslator, resolveLocale } from './format';
import { bundledContent, loadContent } from './loader';
import type { ContentModel } from './types';

const STORAGE_KEY = 'queue-analytics.locale';
const CONTENT_URL = `${import.meta.env.BASE_URL}queue-analytics.model.json`;

function readSavedLocale(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return null; // storage can be blocked; the saved choice is only a convenience
  }
}

function saveLocale(code: string): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, code);
  } catch {
    /* a blocked store only means the choice is not remembered */
  }
}

interface Props {
  readonly children: ReactNode;
  readonly url?: string;
  readonly fetchImpl?: typeof fetch;
}

export function ContentProvider({ children, url = CONTENT_URL, fetchImpl }: Props): ReactNode {
  const [model, setModel] = useState<ContentModel>(bundledContent);
  const [loadProblem, setLoadProblem] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [saved, setSaved] = useState<string | null>(readSavedLocale);

  useEffect(() => {
    const controller = new AbortController();
    loadContent(url, fetchImpl, controller.signal).then(
      (loaded) => {
        setModel(loaded);
        setLoadProblem(false);
      },
      () => {
        if (!controller.signal.aborted) setLoadProblem(true); // keep showing the bundled copy
      },
    );
    return () => controller.abort();
  }, [url, fetchImpl, attempt]);

  const locale = useMemo(() => resolveLocale(model, saved, navigator.languages), [model, saved]);
  const translator = useMemo(() => createTranslator(model, locale), [model, locale]);
  const setLocale = useCallback((code: string) => {
    setSaved(code);
    saveLocale(code);
  }, []);
  const retryLoad = useCallback(() => setAttempt((n) => n + 1), []);

  useEffect(() => {
    document.documentElement.lang = locale;
    document.documentElement.dir = model.locales[locale]?.dir ?? 'ltr';
    document.title = translator.t('app.title');
    document.querySelector('meta[name=description]')?.setAttribute('content', translator.t('app.description'));
  }, [locale, model, translator]);

  const value = useMemo<ContentContextValue>(
    () => ({
      ...translator,
      locale,
      formatNumber: (n: number) => new Intl.NumberFormat(locale, { maximumFractionDigits: 6 }).format(n),
      locales: Object.entries(model.locales).map(([code, block]) => ({ code, name: block.name })),
      setLocale,
      loadProblem,
      retryLoad,
    }),
    [translator, locale, model, setLocale, loadProblem, retryLoad],
  );
  return <ContentContext.Provider value={value}>{children}</ContentContext.Provider>;
}
