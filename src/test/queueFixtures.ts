import { vi } from 'vitest';
import type { Queue, Summary } from '../api/schemas';
import bundled from '../../public/queue-analytics.model.json';

export const queue: Queue = {
  id: 'queue-1', version: 1, name: 'Lane one', sourceId: 'orderly', timezone: 'UTC',
  roiPolygon: [{ x: .24, y: .53 }, { x: .80, y: .53 }, { x: .80, y: .92 }, { x: .24, y: .92 }],
  exitLine: { a: { x: .80, y: .52 }, b: { x: .80, y: .93 }, serviceSide: 'left' },
  detector: 'frozen', tracker: 'bytetrack', confidence: .30, nmsIou: .45, frameStride: 1, waitWindowSeconds: 60,
};
export const run = {
  id: 'run-1', queueId: queue.id, status: 'COMPLETED', configVersion: 1, createdAt: '2026-11-18T10:00:00Z',
  clipId: 'orderly', timezone: 'UTC', name: 'Lane one', detector: 'frozen',
} as const;
export const summary: Summary = {
  ...run, freshness: 'final', asOf: '2026-11-18T10:00:05Z', hasData: true, estimated: true, confidence: .7,
  mediaSeconds: 8.3, unusableFrames: 0, errorCode: null, observedQueueLength: 1, joinCount: 2,
  departCount: { reachedService: 1, leftUnserved: 0, lost: 1 },
  dwellSecondsP50: 6, dwellSecondsP90: 6, sampleCount: 1,
  estimatedWaitSeconds: 6, waitReason: null, arrivalRatePerMinute: 10, waitWindowSeconds: 60,
  latencyMsP50: 4.2, latencyMsP95: 7.5,
};
export const json = (data: unknown, status = 200): Response => new Response(JSON.stringify(data), {
  status, headers: { 'content-type': 'application/json' },
});
export const error = (code: string, status = 500): Response =>
  json({ error: { code, correlationId: 'ref-42', message: 'server detail' } }, status);

export interface Options {
  readonly readings?: Summary;
  readonly noQueues?: boolean;
  readonly overrides?: Record<string, (init: RequestInit | undefined) => Response>;
}

export function stubApp({ readings = summary, noQueues = false, overrides = {} }: Options = {}) {
  const synthetic = [{ id: 'orderly', available: true, width: 640, height: 360, fps: 12, frames: 180, split: 'tuning' }];
  const responses: Record<string, () => Response> = {
    GET: () => error('not_found', 404),
    'GET /queue-analytics.model.json': () => json(bundled),
    'GET /api/v1/meta': () => json({
      mode: 'local', webcamEnabled: false, maxUploadBytes: 200_000_000,
      maxClipSeconds: 1800, uploadTtlSeconds: 1800, uploadsEnabled: true, runRetentionSeconds: 2_592_000,
      banner: false,
    }),
    'POST /api/v1/session': () => json({ visitorId: null, expiresAt: null }),
    'GET /api/v1/catalog': () => json(synthetic),
    'GET /api/v1/queues': () => json(noQueues ? [] : [queue]),
    'GET /api/v1/queues/queue-1': () => json(queue),
    'GET /api/v1/queue-runs': () => json([run]),
    'GET /api/v1/queue-runs/run-1/summary': () => json(readings),
    'GET /api/v1/queue-runs/run-1/timeline': () => json([
      { mediaSeconds: 0, observedQueueLength: null, confidence: null, joinCount: 0, reachedTill: 0, leftUnserved: 0, lost: 0 },
      { mediaSeconds: 1, observedQueueLength: 1, confidence: .8, joinCount: 1, reachedTill: 0, leftUnserved: 0, lost: 0 },
    ]),
    'GET /api/v1/queue-runs/run-1/evaluation': () => json({ events: [] }),
    'GET /api/v1/queue-runs/run-1/annotations': () => json([]),
    'GET /api/v1/queue-runs/run-1/ground-truth': () => json([]),
    'GET /api/v1/queue-runs/run-1/events': () => json({ items: [], next: null }),
    'GET /api/v1/queue-runs/run-1/overlay': () => json({
      clipId: 'orderly', width: 640, height: 360, durationSeconds: 15,
      roiPolygon: queue.roiPolygon, exitLine: queue.exitLine,
      frames: [
        { seconds: 0.5, usable: true, boxes: [
          { trackId: 1, x1: .30, y1: .55, x2: .38, y2: .80, inQueue: true, confidence: .88 },
          { trackId: 2, x1: .10, y1: .20, x2: .16, y2: .45, inQueue: false, confidence: .62 },
        ] },
      ],
      events: [
        { mediaSeconds: 0.5, outcome: 'ENTERED_QUEUE' },
        { mediaSeconds: 6.5, outcome: 'REACHED_SERVICE' },
      ],
    }),
    'GET /api/v1/evaluation/results': () => json({
      environment: { cpu: 'Synthetic CPU', logicalCores: 8, opencv: '4.14.0' },
      scenes: [{ scene: 'orderly', detector: 'frozen', split: 'tuning', lengthMae: .2, p95Ms: 2.5,
        usableSamples: 7, sampledSeconds: 8 }],
      realEvaluation: {
        environment: { cpu: 'Real Test CPU', logicalCores: 16, opencv: '4.14.0' },
        split: 'test',
        provenance: {
          humanQueueReview: 'pending',
          humanTrajectories: ['MOT17-02-FRCNN', 'MOT17-04-FRCNN'],
          derivedQueueEvents: ['MOT17-02-FRCNN', 'MOT17-04-FRCNN'],
          uncheckedVisualDrafts: ['flying_tiger_queue', 'tarragona_queue', 'minsk_queue_1'],
        },
        matrix: [
          {
            detector: 'yolox', tracker: 'bytetrack', clipsEvaluated: 5, usableSeconds: 79, totalSeconds: 79,
            frameSteps: 893,
            lengthMae: 7.08, joinPrecision: 0.32, joinRecall: 0.44, leavePrecision: 0.08, leaveRecall: 0.43,
            tillPrecision: 0.92, tillRecall: 0.71, dwellMaeSeconds: 0.13,
            timestampMaeSeconds: 0.55, arrivalRateMaePerMin: 1.9,
            entryWaitMaeSeconds: 29.4, entryWaitBiasSeconds: 29.4, entryWaitSamples: 7, entryWaitEligible: 9,
            entryWaitAvailability: 0.7778,
            retrospectiveWaitMaeSeconds: 41.5, retrospectiveWaitBiasSeconds: 41.5,
            waitMaeSeconds: 29.4, waitBiasSeconds: 29.4,
            idf1: 0.449, p50Ms: 93.8, p95Ms: 180.9,
          },
          {
            detector: 'motion', tracker: 'sort', clipsEvaluated: 5, usableSeconds: 72, totalSeconds: 79,
            frameSteps: 893,
            lengthMae: 12.1, joinPrecision: null, joinRecall: 0.22, leavePrecision: null, leaveRecall: null,
            tillPrecision: 0.6, tillRecall: 0.18, dwellMaeSeconds: null,
            timestampMaeSeconds: 1.1, arrivalRateMaePerMin: 4.0,
            entryWaitMaeSeconds: null, entryWaitBiasSeconds: null, entryWaitSamples: 0, entryWaitEligible: 9,
            entryWaitAvailability: 0.0,
            retrospectiveWaitMaeSeconds: 8.9, retrospectiveWaitBiasSeconds: -1.7,
            waitMaeSeconds: null, waitBiasSeconds: null,
            idf1: null, p50Ms: 18.0, p95Ms: 49.5,
          },
        ],
        provenanceBreakdown: [
          {
            group: 'mot17_derived', label: 'MOT17 (human boxes + QueueEngine-derived labels)',
            detector: 'yolox', tracker: 'bytetrack', clipsEvaluated: 2, usableSeconds: 51, totalSeconds: 51,
            lengthMae: 2.31, joinPrecision: 0.32, joinRecall: 0.44, leavePrecision: 0.08, leaveRecall: 0.43,
            tillPrecision: 0.92, tillRecall: 0.71, dwellMaeSeconds: 0.13,
            entryWaitMaeSeconds: 29.4, entryWaitBiasSeconds: 29.4, entryWaitSamples: 7, entryWaitEligible: 9,
            waitMaeSeconds: 29.4, waitBiasSeconds: 29.4, idf1: 0.449, p50Ms: 95.0, p95Ms: 185.0,
          },
          {
            group: 'wikimedia_draft', label: 'Wikimedia (unchecked visual 1s drafts; no dwell truth)',
            detector: 'yolox', tracker: 'bytetrack', clipsEvaluated: 3, usableSeconds: 28, totalSeconds: 28,
            lengthMae: 13.7, joinPrecision: null, joinRecall: null, leavePrecision: null, leaveRecall: null,
            tillPrecision: null, tillRecall: null, dwellMaeSeconds: null,
            entryWaitMaeSeconds: null, entryWaitBiasSeconds: null, entryWaitSamples: 0, entryWaitEligible: 0,
            waitMaeSeconds: null, waitBiasSeconds: null, idf1: null, p50Ms: 65.0, p95Ms: 90.0,
          },
        ],
        failureGallery: [{
          image: 'scale_and_surge_diagram.jpg',
          clipId: 'scale_and_surge_diagram',
          detector: 'yolox',
          tracker: 'bytetrack',
          title: 'Heavy occlusion in densely packed outdoor queue',
          reason: 'Shoulder-to-shoulder overlap hides back-row members.',
          metricNote: 'minsk_queue_1 Queue MAE: 14.92 people.',
        }],
      },
    }),
    'POST /api/v1/queues': () => json(queue, 201),
    'POST /api/v1/queue-runs': () => json(run, 202),
    'PATCH /api/v1/queues/queue-1': () => json({ ...queue, version: 2 }),
    'DELETE /api/v1/queues/queue-1': () => new Response(null, { status: 204 }),
    'DELETE /api/v1/queue-runs/run-1': () => new Response(null, { status: 204 }),
  };
  const fetch = vi.fn((input: string | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost');
    const request = [init?.method ?? 'GET', url.pathname].join(' ');
    const handler = overrides[request];
    return Promise.resolve(handler ? handler(init) : (responses[request] ?? responses.GET)?.() ?? error('not_found'));
  });
  vi.stubGlobal('fetch', fetch);
  return fetch;
}
