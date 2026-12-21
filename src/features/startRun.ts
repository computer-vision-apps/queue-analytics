import { api } from '../api/client';
import type { Queue } from '../api/schemas';
import { once } from '../lib/intents';

export interface Started {
  readonly id: string;
  /** True when the server had already started this run for the same request. */
  readonly replayed: boolean;
}

/** Start a run of a saved queue. Sending it again before the server has answered cannot start a second run. */
export const startRun = (queue: Queue, speed: number): Promise<Started> => once(
  `run:${queue.id}:${queue.version}:${speed}`,
  (key) => api.start(queue.id, queue.sourceId, speed, key),
);
