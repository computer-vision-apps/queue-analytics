import type { ReactNode } from 'react';
import { useContent } from '../content/context';

export function LanguagePicker(): ReactNode {
  const { t, locale, locales, setLocale } = useContent();
  if (locales.length < 2) return null;
  return (
    <div className="lang-picker">
      <label htmlFor="language">{t('language.label')}</label>
      <select id="language" value={locale} onChange={(e) => setLocale(e.target.value)}>
        {locales.map((entry) => (
          <option key={entry.code} value={entry.code} lang={entry.code}>
            {entry.name}
          </option>
        ))}
      </select>
    </div>
  );
}
