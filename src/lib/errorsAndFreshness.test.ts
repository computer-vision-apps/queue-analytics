import { expect, it, vi } from 'vitest';
import { ApiError } from '../api/client';
import type { Translate } from '../content/types';
import { summary } from '../test/queueFixtures';
import { errorText } from './errorText';
import { judgeFreshness } from './useSummary';

it('[SEC-02] exposes only authored messages and a safe correlation reference', () => {
  const translate: Translate = (key, values) => key === 'error.reference' ? (typeof values?.id === 'string' ? values.id : '') : key;
  const has = (key: string): boolean => key === 'error.not_found';
  expect(errorText(translate, has, new Error('private URL'))).toBe('error.generic');
  expect(errorText(translate, has, new ApiError(404, 'not_found', 'untranslated'))).toBe('error.not_found');
  expect(errorText(translate, has, new ApiError(500, 'unexpected', 'not shown', 'abc'))).toBe('error.generic abc');
});

it('[OV-03] never upgrades an unknown or stale value and tolerates missing timestamps', () => {
  const clock = vi.spyOn(Date, 'now').mockReturnValue(1000);
  expect(judgeFreshness(null, Date.now())).toEqual({ freshness: undefined, silent: false });
  const held = { sessionId: 'run', summary: { ...summary, freshness: 'live' as const } };
  expect(judgeFreshness(held, Date.now())).toEqual({ freshness: 'live', silent: false });
  expect(judgeFreshness({ ...held, summary: { ...summary, freshness: 'stale' } }, Date.now()))
    .toEqual({ freshness: 'stale', silent: false });
  clock.mockRestore();
});
