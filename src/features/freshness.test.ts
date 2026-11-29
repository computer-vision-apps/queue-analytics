import { expect, it } from 'vitest';
import { summarySchema } from '../api/schemas';
import { judgeFreshness } from '../lib/useSummary';

it('[OV-03] downgrades a live reading after six seconds of silence', () => {
  const summary = summarySchema.parse({ id: 'run', queueId: 'queue', configVersion: 1, createdAt: '2026-11-18',
    name: 'Local', clipId: 'orderly', timezone: 'UTC', detector: 'frozen', status: 'RUNNING',
    freshness: 'live', estimated: true, hasData: true, asOf: '2026-11-18', observedQueueLength: 1,
    joinCount: 2, confidence: .7, mediaSeconds: 3, unusableFrames: 0, errorCode: null,
    departCount: { reachedService: 0, leftUnserved: 0, lost: 0 },
    dwellSecondsP50: null, dwellSecondsP90: null, sampleCount: 0 });
  const held = { sessionId: 'run', summary, receivedAt: 100 };
  expect(judgeFreshness(held, 6100)).toEqual({ freshness: 'live', silent: false });
  expect(judgeFreshness(held, 6101)).toEqual({ freshness: 'stale', silent: true });
});
