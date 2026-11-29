import { describe, expect, it } from 'vitest';
import bundled from '../../public/queue-analytics.model.json';
import { validateContent } from './validate';

/**
 * Every message key the interface asks for must exist, so a typo can never leak a raw key to the screen, and
 * every error code the API can return must have wording. Both are checked from the real sources.
 */
const messages = validateContent(bundled).locales.en?.messages ?? {};
const sources = import.meta.glob(['/src/**/*.ts', '/src/**/*.tsx', '!/src/**/*.test.*', '!/src/test/**'], {
  query: '?raw',
  import: 'default',
  eager: true,
});
const backend = import.meta.glob('/backend/src/queue_analytics/**/*.py', { query: '?raw', import: 'default', eager: true });

const NAMESPACES =
  'nav|status|freshness|stream|error|overview|picker|start|session|summary|kpi|meta|feed|events|calibration|' +
  'history|chart|adjust|eval|help|app|language|content|common';
const KEY = new RegExp(`'((?:${NAMESPACES})\\.[A-Za-z0-9_.]+)'`, 'g');

function keysUsed(): Set<string> {
  const found = new Set<string>();
  for (const text of Object.values<string>(sources)) {
    for (const match of text.matchAll(KEY)) found.add(match[1] ?? '');
  }
  return found;
}

function errorCodes(): Set<string> {
  const found = new Set<string>();
  const patterns = [
    /ApiError\(\s*\d+,\s*"([a-z_]+)"/g,
    /Problem\(\s*\d+,\s*"([a-z_]+)"/g,
    /RunnerFailure\("([a-z_]+)"\)/g,
    /\(\s*\w+,\s*(?:HTTPStatus\.\w+,\s*)?"([a-z_]+)"(?:,\s*(?:True|False))?\)/g,
  ];
  for (const text of Object.values<string>(backend)) {
    for (const pattern of patterns) for (const match of text.matchAll(pattern)) found.add(match[1] ?? '');
  }
  return found;
}

describe('content coverage', () => {
  it('finds the keys the interface uses', () => {
    expect(keysUsed().size).toBeGreaterThan(100);
  });

  it('[CON-01] has a message for every literal key used in the source', () => {
    const missing = [...keysUsed()].filter((key) => !(key in messages));
    expect(missing).toEqual([]);
  });

  it('has the dynamic key families', () => {
    const families: Record<string, readonly string[]> = {
      nav: ['overview', 'calibration', 'history', 'evaluation', 'help'],
      status: ['RUNNING', 'STOPPED', 'COMPLETED', 'FAILED', 'INTERRUPTED'],
      freshness: ['live', 'stale', 'final', 'unknown'],
      stream: ['connecting', 'reconnecting', 'polling'],
      events: ['ENTERED_QUEUE', 'REACHED_SERVICE', 'LEFT_UNSERVED', 'LOST'],
      start: ['motion', 'frozen', 'exposure_frozen', 'reference', 'yolox'],
      'eval.split': ['tuning', 'development', 'held-out', 'sealed'],
      calibration: ['x', 'y'],
      meta: ['overview', 'calibration', 'history', 'evaluation', 'help'],
      help: ['privacy', 'limits'],
    };
    const missing: string[] = [];
    for (const [family, ids] of Object.entries(families)) {
      for (const id of ids) {
        const keys = family === 'help' ? [`help.${id}.title`, `help.${id}.body`] : [`${family}.${id}`];
        if (family === 'freshness') keys.push(`freshness.${id}.detail`);
        missing.push(...keys.filter((key) => !(key in messages)));
      }
    }
    expect(missing).toEqual([]);
  });

  it('[CON-01] has wording for every error code the API can send, so no one sees a bare code', () => {
    const codes = errorCodes();
    expect(codes.size).toBeGreaterThan(20);
    const missing = [...codes].filter((code) => !(`error.${code}` in messages));
    expect(missing).toEqual([]);
  });
});
