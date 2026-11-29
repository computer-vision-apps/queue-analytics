import { IntlMessageFormat } from 'intl-messageformat';
import type { ContentModel, MessageValues, Translate } from './types';

export interface Translator {
  readonly t: Translate;
  readonly has: (key: string) => boolean;
}

/**
 * Message lookup: the active locale first, then the default locale. A key that exists nowhere renders
 * as an empty string (and is reported) rather than leaking the raw key into the interface.
 */
export function createTranslator(
  model: ContentModel,
  locale: string,
  onMissing: (key: string) => void = () => {},
): Translator {
  const primary = model.locales[locale];
  const fallback = model.locales[model.defaultLocale];
  const compiled = new Map<string, IntlMessageFormat>();

  const lookup = (key: string): { message: string; language: string } | undefined => {
    const own = primary?.messages[key];
    if (own !== undefined) return { message: own, language: locale };
    const base = fallback?.messages[key];
    return base === undefined ? undefined : { message: base, language: model.defaultLocale };
  };

  const t: Translate = (key: string, values?: MessageValues) => {
    const found = lookup(key);
    if (!found) {
      onMissing(key);
      return '';
    }
    try {
      const cacheKey = `${found.language}\u0000${key}`;
      let formatter = compiled.get(cacheKey);
      if (!formatter) {
        formatter = new IntlMessageFormat(found.message, found.language);
        compiled.set(cacheKey, formatter);
      }
      const output = formatter.format(values);
      return Array.isArray(output) ? output.join('') : String(output);
    } catch {
      onMissing(key);
      return '';
    }
  };

  return { t, has: (key) => lookup(key) !== undefined };
}

/** Language order: explicit/saved choice, then the device's languages, then the default. */
export function resolveLocale(model: ContentModel, saved: string | null, deviceLanguages: readonly string[]): string {
  const supported = Object.keys(model.locales);
  if (saved && supported.includes(saved)) return saved;
  for (const wanted of deviceLanguages) {
    const exact = supported.find((code) => code.toLowerCase() === wanted.toLowerCase());
    if (exact) return exact;
    const subtag = wanted.split('-')[0]?.toLowerCase();
    const loose = supported.find((code) => code.split('-')[0]?.toLowerCase() === subtag);
    if (loose) return loose;
  }
  return model.defaultLocale;
}
