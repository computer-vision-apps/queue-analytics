import type { Clip, QueuePayload } from '../api/schemas';
import { DEFAULT_SHAPE } from './geometry';

export function defaultDetector(clip?: Clip): QueuePayload['detector'] {
  if (clip?.id === 'orderly') return 'motion';
  return clip && ['tuning', 'development', 'held-out'].includes(clip.split) ? 'frozen' : 'yolox';
}

export function newQueue(clip?: Clip): QueuePayload {
  return {
    ...DEFAULT_SHAPE, name: '', sourceId: clip?.id ?? '', timezone: 'UTC',
    detector: defaultDetector(clip), tracker: 'bytetrack', confidence: .30,
    nmsIou: .45, frameStride: 1, waitWindowSeconds: 60,
  };
}
