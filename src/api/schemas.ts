import { z } from 'zod';

export const errorBodySchema = z.object({ error: z.object({
  code: z.string(), message: z.string(), correlationId: z.string(),
}) });
const point = z.object({ x: z.number().min(0).max(1), y: z.number().min(0).max(1) });
export const detectorSchema = z.enum(['frozen', 'exposure_frozen', 'motion', 'reference', 'yolox']);
export const trackerSchema = z.enum(['greedy', 'sort', 'bytetrack']);
export const queuePayload = z.object({
  sourceId: z.string(), name: z.string(), timezone: z.string(), detector: detectorSchema,
  tracker: trackerSchema.default('bytetrack'),
  confidence: z.number(),
  nmsIou: z.number().min(0.05).max(0.95).default(.45),
  frameStride: z.number().int().min(1).max(15).default(1),
  waitWindowSeconds: z.number().min(10).max(600).default(60),
  roiPolygon: z.array(point).min(3).max(16),
  exitLine: z.object({ a: point, b: point, serviceSide: z.enum(['left', 'right']) }),
});
export const queueSchema = queuePayload.extend({ id: z.string(), version: z.number().int().positive() });
export type QueuePayload = z.infer<typeof queuePayload>;
export type Queue = z.infer<typeof queueSchema>;
export type Point = z.infer<typeof point>;
export const clipSchema = z.object({
  id: z.string(), available: z.boolean(), width: z.number().positive(), height: z.number().positive(), fps: z.number(),
  frames: z.number(), split: z.string(),
});
export type Clip = z.infer<typeof clipSchema>;
const freshness = z.enum(['live', 'stale', 'unknown', 'final']);
export type Freshness = z.infer<typeof freshness>;
export const runSchema = z.object({
  id: z.string(), queueId: z.string(), configVersion: z.number(), createdAt: z.string(), name: z.string(),
  clipId: z.string(), timezone: z.string(), detector: detectorSchema,
  tracker: trackerSchema.optional(), algorithmVersion: z.string().optional(),
  status: z.enum(['RUNNING', 'INTERRUPTED', 'STOPPED', 'COMPLETED', 'FAILED']),
});
export const summarySchema = runSchema.extend({
  freshness, estimated: z.literal(true), hasData: z.boolean(), asOf: z.string().nullable(),
  observedQueueLength: z.number().nullable(), joinCount: z.number(), confidence: z.number().nullable(),
  mediaSeconds: z.number().nullable(), unusableFrames: z.number(), errorCode: z.string().nullable(),
  departCount: z.object({ reachedService: z.number(), leftUnserved: z.number(), lost: z.number() }),
  dwellSecondsP50: z.number().nullable(), dwellSecondsP90: z.number().nullable(), sampleCount: z.number(),
  estimatedWaitSeconds: z.number().nullable().optional(),
  waitReason: z.string().nullable().optional(),
  arrivalRatePerMinute: z.number().nullable().optional(),
  waitWindowSeconds: z.number().optional(),
  latencyMsP50: z.number().nullable().optional(),
  latencyMsP95: z.number().nullable().optional(),
});
export type Summary = z.infer<typeof summarySchema>;
export const timelineSchema = z.object({
  mediaSeconds: z.number(), observedQueueLength: z.number().nullable(), confidence: z.number().nullable(),
  joinCount: z.number(), reachedTill: z.number(), leftUnserved: z.number(), lost: z.number(),
});
export type Timeline = z.infer<typeof timelineSchema>;
const outcomeCountsSchema = z.object({ tp: z.number().int(), fp: z.number().int(), fn: z.number().int() });
export const realMatrixRowSchema = z.object({
  detector: detectorSchema,
  tracker: trackerSchema,
  clipsEvaluated: z.number().int(),
  usableSeconds: z.number().int(),
  totalSeconds: z.number().int(),
  frameSteps: z.number().int().optional(),
  lengthMae: z.number().nullable(),
  joinPrecision: z.number().nullable(),
  joinRecall: z.number().nullable(),
  joinCounts: outcomeCountsSchema.optional(),
  leavePrecision: z.number().nullable(),
  leaveRecall: z.number().nullable(),
  leaveCounts: outcomeCountsSchema.optional(),
  tillPrecision: z.number().nullable(),
  tillRecall: z.number().nullable(),
  tillCounts: outcomeCountsSchema.optional(),
  dwellMaeSeconds: z.number().nullable(),
  dwellBiasSeconds: z.number().nullable().optional(),
  dwellMatched: z.number().int().optional(),
  truthDwellSamples: z.number().int().optional(),
  timestampMaeSeconds: z.number().nullable().optional(),
  timestampBiasSeconds: z.number().nullable().optional(),
  tillTimestampMaeSeconds: z.number().nullable().optional(),
  timestampMatched: z.number().int().optional(),
  arrivalRateMaePerMin: z.number().nullable().optional(),
  arrivalRateBiasPerMin: z.number().nullable().optional(),
  arrivalRateClips: z.number().int().optional(),
  entryWaitMaeSeconds: z.number().nullable().optional(),
  entryWaitBiasSeconds: z.number().nullable().optional(),
  entryWaitSamples: z.number().int().optional(),
  entryWaitEligible: z.number().int().optional(),
  entryWaitAvailability: z.number().nullable().optional(),
  retrospectiveWaitMaeSeconds: z.number().nullable().optional(),
  retrospectiveWaitBiasSeconds: z.number().nullable().optional(),
  retrospectiveWaitSamples: z.number().int().optional(),
  retrospectiveWaitEligible: z.number().int().optional(),
  waitMaeSeconds: z.number().nullable(),
  waitBiasSeconds: z.number().nullable(),
  idf1: z.number().nullable(),
  motGtDetections: z.number().int().optional(),
  p50Ms: z.number(),
  p95Ms: z.number(),
});
export const provenanceMatrixRowSchema = realMatrixRowSchema.extend({
  group: z.string(),
  label: z.string(),
});
export const realProvenanceSchema = z.object({
  humanQueueReview: z.string(),
  humanTrajectories: z.array(z.string()),
  derivedQueueEvents: z.array(z.string()),
  uncheckedVisualDrafts: z.array(z.string()),
});
export const failureGalleryItemSchema = z.object({
  image: z.string(),
  clipId: z.string(),
  detector: detectorSchema,
  tracker: trackerSchema,
  title: z.string(),
  reason: z.string(),
  metricNote: z.string(),
});
export const realEvaluationSchema = z.object({
  environment: z.object({ cpu: z.string(), logicalCores: z.number(), opencv: z.string() }),
  split: z.string(),
  provenance: realProvenanceSchema.optional(),
  matrix: z.array(realMatrixRowSchema),
  provenanceBreakdown: z.array(provenanceMatrixRowSchema).optional(),
  failureGallery: z.array(failureGalleryItemSchema),
});
export type RealMatrixRow = z.infer<typeof realMatrixRowSchema>;
export type ProvenanceMatrixRow = z.infer<typeof provenanceMatrixRowSchema>;
export type FailureGalleryItem = z.infer<typeof failureGalleryItemSchema>;
export type RealEvaluation = z.infer<typeof realEvaluationSchema>;
export const evaluationSchema = z.object({
  environment: z.object({ cpu: z.string(), logicalCores: z.number(), opencv: z.string() }),
  scenes: z.array(z.object({ scene: z.string(), detector: detectorSchema, split: z.string(),
    experiment: z.string().optional(),
    lengthMae: z.number().nullable(), p95Ms: z.number(), usableSamples: z.number(), sampledSeconds: z.number() })),
  realEvaluation: realEvaluationSchema.optional(),
});

export const outcomeSchema = z.enum(['ENTERED_QUEUE', 'REACHED_SERVICE', 'LEFT_UNSERVED', 'LOST']);
export const observedEventSchema = z.object({
  mediaSeconds: z.number(), outcome: outcomeSchema, dwellSeconds: z.number().nullable(),
});
export const annotationInput = observedEventSchema.pick({ mediaSeconds: true, outcome: true }).extend({
  reason: z.string(),
  actor: z.string().optional(),
});
export const annotationSchema = annotationInput.extend({
  id: z.string(), version: z.number(), actor: z.string(), createdAt: z.string(),
});
export const groundTruthLengthSchema = z.object({
  second: z.number().int().nonnegative(),
  length: z.number().int().nonnegative(),
  annotator: z.string(),
  createdAt: z.string(),
});
export const overlayBoxSchema = z.object({
  trackId: z.number().int(), x1: z.number(), y1: z.number(), x2: z.number(), y2: z.number(),
  inQueue: z.boolean(), confidence: z.number(),
});
export const overlayFrameSchema = z.object({
  seconds: z.number(), usable: z.boolean(), boxes: z.array(overlayBoxSchema),
});
export const overlayEventSchema = z.object({ mediaSeconds: z.number(), outcome: outcomeSchema });
export const overlaySchema = z.object({
  clipId: z.string(), width: z.number().positive(), height: z.number().positive(),
  durationSeconds: z.number().nonnegative(), roiPolygon: z.array(point),
  exitLine: z.object({ a: point, b: point, serviceSide: z.enum(['left', 'right']) }),
  frames: z.array(overlayFrameSchema), events: z.array(overlayEventSchema),
});
export const metaSchema = z.object({
  mode: z.enum(['local', 'demo']),
  webcamEnabled: z.boolean(),
  maxUploadBytes: z.number().positive(),
  maxClipSeconds: z.number().positive(),
  uploadTtlSeconds: z.number().positive(),
  uploadsEnabled: z.boolean(),
  runRetentionSeconds: z.number().positive(),
  banner: z.boolean(),
});
export const sessionSchema = z.object({ visitorId: z.string().nullable(), expiresAt: z.string().nullable() });
export type AppMeta = z.infer<typeof metaSchema>;
export type AnnotationItem = z.infer<typeof annotationSchema>;
export type AnnotationInput = z.infer<typeof annotationInput>;
export type GroundTruthLength = z.infer<typeof groundTruthLengthSchema>;
export type OverlayBox = z.infer<typeof overlayBoxSchema>;
export type OverlayFrame = z.infer<typeof overlayFrameSchema>;
export type OverlayTimeline = z.infer<typeof overlaySchema>;
