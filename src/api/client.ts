import { z } from 'zod';
import {
  annotationSchema, groundTruthLengthSchema, observedEventSchema, clipSchema,
  evaluationSchema, metaSchema, overlaySchema, queueSchema, runSchema, summarySchema, timelineSchema,
} from './schemas';
import { createTransport } from './transport';
import type { AnnotationItem, AnnotationInput, OverlayTimeline, QueuePayload } from './schemas';

export { ApiError } from './transport';

const root = '/api/v1';
const queues = `${root}/queues`;
const runs = `${root}/queue-runs`;
const runPath = (id: string): string => `${runs}/${encodeURIComponent(id)}`;
const queuePath = (id: string): string => `${queues}/${encodeURIComponent(id)}`;

export function createApi(fetchImpl: typeof fetch = (input, init) => fetch(input, init)) {
  const http = createTransport(fetchImpl);
  return {
    meta: (signal: AbortSignal) => http.read(metaSchema, `${root}/meta`, { signal }),
    catalog: (signal: AbortSignal) => http.read(z.array(clipSchema), `${root}/catalog`, { signal }),
    queues: (signal: AbortSignal) => http.read(z.array(queueSchema), queues, { signal }),
    runs: (signal: AbortSignal) => http.read(z.array(runSchema), runs, { signal }),
    queue: (id: string, signal: AbortSignal) => http.read(queueSchema, queuePath(id), { signal }),
    createQueue: (body: QueuePayload) => http.read(queueSchema, queues, { method: 'POST', body }),
    updateQueue: (id: string, version: number, body: QueuePayload) => http.read(queueSchema, queuePath(id), {
      method: 'PATCH', body, headers: { 'If-Match': `"${version}"` },
    }),
    deleteQueue: (id: string) => http.send(queuePath(id), { method: 'DELETE' }),
    deleteRun: (id: string) => http.send(runPath(id), { method: 'DELETE' }),
    start: (queueId: string, clipId: string, speed: number) => http.read(runSchema, runs, {
      method: 'POST', body: { queueId, clipId, speed },
    }),
    command: (id: string, action: 'stop' | 'resume') =>
      http.read(runSchema, `${runPath(id)}/${action}`, { method: 'POST' }),
    summary: (id: string, signal: AbortSignal) => http.read(summarySchema, `${runPath(id)}/summary`, { signal }),
    timeline: (id: string, signal: AbortSignal) =>
      http.read(z.array(timelineSchema), `${runPath(id)}/timeline`, { signal }),
    streamUrl: (id: string) => `${runPath(id)}/stream`,
    frameUrl: (id: string) => `${root}/catalog/${encodeURIComponent(id)}/frame.jpg`,
    videoUrl: (id: string) => `${root}/catalog/${encodeURIComponent(id)}/video`,
    uploadVideo: (file: File) => http.read(clipSchema, `${root}/uploads`, { method: 'POST', body: file }),
    deleteUpload: (id: string) => http.send(`${root}/uploads/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    previewUrl: (id: string) => `${runPath(id)}/preview.jpg`,
    overlay: (id: string, signal: AbortSignal): Promise<OverlayTimeline | null> =>
      http.readOptional(overlaySchema, `${runPath(id)}/overlay`, { signal }),
    exportUrl: (id: string) => `${runPath(id)}/export.csv`,
    annotations: (id: string, signal: AbortSignal) =>
      http.read(z.array(annotationSchema), runPath(id) + '/annotations', { signal }),
    comparison: (id: string, signal: AbortSignal) =>
      http.read(z.object({ events: z.array(observedEventSchema) }), runPath(id) + '/evaluation', { signal }),
    events: (id: string, signal: AbortSignal) => http.read(z.object({
      items: z.array(observedEventSchema), next: z.number().nullable(),
    }), runPath(id) + '/events', { signal }),
    annotate: (id: string, body: AnnotationInput, prior?: AnnotationItem) => {
      const path = runPath(id) + '/annotations';
      return prior ? http.read(annotationSchema, [path, encodeURIComponent(prior.id)].join('/'), {
        body, method: 'PATCH', headers: { 'If-Match': JSON.stringify(String(prior.version)) },
      }) : http.read(annotationSchema, path, { body, method: 'POST' });
    },
    groundTruth: (id: string, signal: AbortSignal) =>
      http.read(z.array(groundTruthLengthSchema), runPath(id) + '/ground-truth', { signal }),
    setGroundTruth: (id: string, second: number, length: number, annotator?: string) => http.read(
      groundTruthLengthSchema, `${runPath(id)}/ground-truth/${second}`,
      { method: 'PUT', body: annotator?.trim() ? { second, length, annotator: annotator.trim() } : { second, length } },
    ),
    deleteGroundTruth: (id: string, second: number) =>
      http.send(`${runPath(id)}/ground-truth/${second}`, { method: 'DELETE' }),
    evaluation: (signal: AbortSignal) => http.read(evaluationSchema, `${root}/evaluation/results`, { signal }),
    blindExportUrl: (runId?: string, split: 'train' | 'test' = 'test') => (runId
      ? `${root}/evaluation/blind-export?run_id=${encodeURIComponent(runId)}`
      : `${root}/evaluation/blind-export?split=${split}`),
  };
}

export type ApiClient = ReturnType<typeof createApi>;
export const api = createApi();
