import { describe, expect, it } from 'vitest';
import bundled from '../../public/queue-analytics.model.json';
import { createTranslator, resolveLocale } from './format';
import { loadContent } from './loader';
import { StrictJsonError, parseStrictJson } from './strictJson';
import type { ContentModel } from './types';
import { ContentError, validateContent } from './validate';

const model = validateContent(bundled);

function twoLocales(es: Record<string, string>, extra: Partial<ContentModel['locales'][string]> = {}): unknown {
  return {
    schemaVersion: 1,
    app: 'queue-analytics',
    defaultLocale: 'en',
    locales: {
      en: { name: 'English', dir: 'ltr', messages: { 'a.one': 'One {n}', 'a.two': 'Two' } },
      es: { name: 'Espanol', dir: 'ltr', messages: es, ...extra },
    },
  };
}

describe('strict JSON', () => {
  it('parses ordinary documents', () => {
    expect(parseStrictJson('{"a":[1,2.5,-3e2,true,false,null,"x\\n\\u0041"]}')).toEqual({
      a: [1, 2.5, -300, true, false, null, 'x\nA'],
    });
  });

  it('strips a byte-order mark', () => {
    expect(parseStrictJson('﻿{"a":1}')).toEqual({ a: 1 });
  });

  it.each([
    ['duplicate key', '{"a":1,"a":2}'],
    ['__proto__ key', '{"__proto__":1}'],
    ['control character in a string', '{"a":"x\u0001y"}'],
    ['bad escape', '{"a":"\\q"}'],
    ['bad unicode escape', '{"a":"\\u12G4"}'],
    ['unterminated string', '{"a":"x'],
    ['trailing content', '{"a":1} x'],
    ['missing comma', '{"a":1 "b":2}'],
    ['missing comma in array', '[1 2]'],
    ['bare word', '{"a":nope}'],
    ['bad number', '{"a":-}'],
  ])('rejects %s', (_name, text) => {
    expect(() => parseStrictJson(text)).toThrow(StrictJsonError);
  });

  it('rejects excessive nesting and oversized documents', () => {
    expect(() => parseStrictJson('['.repeat(40) + ']'.repeat(40))).toThrow(/too deep/);
    expect(() => parseStrictJson(`"${'a'.repeat(2_000_001)}"`)).toThrow(/too large/);
  });

  it('parses empty containers', () => {
    expect(parseStrictJson('{"a":{},"b":[]}')).toEqual({ a: {}, b: [] });
  });
});

describe('content validation', () => {
  it('accepts the shipped content file', () => {
    expect(model.defaultLocale).toBe('en');
    expect(Object.keys(model.locales.en?.messages ?? {}).length).toBeGreaterThan(100);
  });

  it('rejects a locale that is missing a key', () => {
    expect(() => validateContent(twoLocales({ 'a.one': 'Uno {n}' }))).toThrow(/missing key a.two/);
  });

  it('rejects a locale with an extra key', () => {
    expect(() => validateContent(twoLocales({ 'a.one': 'Uno {n}', 'a.two': 'Dos', 'a.three': 'Tres' }))).toThrow(
      /extra key a.three/,
    );
  });

  it('rejects a translation whose placeholders differ from the default', () => {
    expect(() => validateContent(twoLocales({ 'a.one': 'Uno {count}', 'a.two': 'Dos' }))).toThrow(
      /placeholders differ/,
    );
  });

  it('rejects markup and invalid message syntax', () => {
    expect(() => validateContent(twoLocales({ 'a.one': '<b>Uno</b> {n}', 'a.two': 'Dos' }))).toThrow(ContentError);
    expect(() => validateContent(twoLocales({ 'a.one': 'Uno {n', 'a.two': 'Dos' }))).toThrow(ContentError);
  });

  it('rejects a default locale that is not defined and a malformed document', () => {
    const broken = { ...(twoLocales({ 'a.one': 'x {n}', 'a.two': 'y' }) as object), defaultLocale: 'fr' };
    expect(() => validateContent(broken)).toThrow(/default locale/);
    expect(() => validateContent({ schemaVersion: 2 })).toThrow(ContentError);
  });

  it('rejects an empty default message', () => {
    const empty = twoLocales({ 'a.one': 'x {n}', 'a.two': 'y' }) as { locales: { en: { messages: Record<string, string> } } };
    empty.locales.en.messages['a.two'] = '  ';
    expect(() => validateContent(empty)).toThrow(/empty message/);
  });
});

describe('translator', () => {
  const both = validateContent(twoLocales({ 'a.one': 'Uno {n}', 'a.two': 'Dos' }));

  it('uses the active locale and interpolates named values', () => {
    expect(createTranslator(both, 'es').t('a.one', { n: 3 })).toBe('Uno 3');
  });

  it('falls back to the default locale for a key the active one lacks', () => {
    const partial = { ...both, locales: { ...both.locales, es: { name: 'x', dir: 'ltr' as const, messages: {} } } };
    expect(createTranslator(partial, 'es').t('a.two')).toBe('Two');
  });

  it('[CON-01] never shows a raw key: a missing key is empty and reported', () => {
    const missing: string[] = [];
    const { t, has } = createTranslator(both, 'en', (key) => missing.push(key));
    expect(t('nope')).toBe('');
    expect(has('nope')).toBe(false);
    expect(missing).toEqual(['nope']);
  });

  it('formats plurals by the language rules', () => {
    const { t } = createTranslator(model, 'en');
    expect(t('events.sampleCount', { shown: 1 })).toContain('1 event');
    expect(t('events.sampleCount', { shown: 4 })).toContain('4 events');
  });

  it('reports a message that cannot be formatted instead of throwing', () => {
    const missing: string[] = [];
    const { t } = createTranslator(model, 'en', (key) => missing.push(key));
    expect(t('summary.asOf')).toBe(''); // required values were not supplied
    expect(missing).toContain('summary.asOf');
  });

  it('reuses a compiled message', () => {
    const { t } = createTranslator(both, 'en');
    expect(t('a.one', { n: 1 })).toBe(t('a.one', { n: 1 }));
  });
});

describe('locale choice', () => {
  const both = validateContent(twoLocales({ 'a.one': 'Uno {n}', 'a.two': 'Dos' }));

  it('prefers a saved choice, then the device language, then the default', () => {
    expect(resolveLocale(both, 'es', ['en'])).toBe('es');
    expect(resolveLocale(both, 'xx', ['es-MX'])).toBe('es');
    expect(resolveLocale(both, null, ['es'])).toBe('es');
    expect(resolveLocale(both, null, ['fr-CA'])).toBe('en');
    expect(resolveLocale(both, null, [])).toBe('en');
  });
});

describe('content loading', () => {
  it('loads and validates a document', async () => {
    const fetchImpl = (() => Promise.resolve(new Response(JSON.stringify(bundled)))) as typeof fetch;
    expect((await loadContent('/x.json', fetchImpl)).app).toBe('queue-analytics');
  });

  it('[CON-01] rejects on a bad status or a bad document, so the bundled copy stays in use', async () => {
    const down = (() => Promise.resolve(new Response('', { status: 500 }))) as typeof fetch;
    await expect(loadContent('/x.json', down)).rejects.toThrow(/500/);
    const junk = (() => Promise.resolve(new Response('{"a":'))) as typeof fetch;
    await expect(loadContent('/x.json', junk)).rejects.toThrow(StrictJsonError);
  });
});
