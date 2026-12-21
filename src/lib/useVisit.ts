import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '../api/client';
import { sessionEnded } from '../api/sessionSignal';
import { toApiError } from './useResource';

// A browser that will not keep the cookie would otherwise open session after session.
const REPLACEMENTS_ALLOWED = 2;
const WINDOW_MS = 30_000;

/** One tab at a time, so two tabs opening together do not create two sessions and overwrite each other's. */
function exclusively<T>(task: () => Promise<T>): Promise<T> {
  return navigator.locks ? navigator.locks.request('queue-analytics.session', task) : task();
}

export interface Visit {
  /** True while requests for this visitor's data may be made. */
  readonly ready: boolean;
  /** Goes up each time the session is replaced; data belonging to an earlier one must be dropped. */
  readonly generation: number;
  readonly error: ApiError | undefined;
  readonly reopen: () => void;
}

interface Status {
  readonly ready: boolean;
  readonly generation: number;
  readonly error?: ApiError;
}

export function useVisit(open: (signal: AbortSignal) => Promise<unknown>): Visit {
  const [status, setStatus] = useState<Status>({ ready: false, generation: 0 });
  const [attempt, setAttempt] = useState(0);
  const live = useRef(false);
  const replaced = useRef<number[]>([]);

  useEffect(() => {
    const controller = new AbortController();
    exclusively(() => open(controller.signal)).then(() => {
      if (controller.signal.aborted) return;
      live.current = true;
      setStatus((previous) => ({ generation: previous.generation, ready: true }));
    }, (failure: unknown) => {
      if (controller.signal.aborted) return;
      setStatus((previous) => ({ generation: previous.generation, ready: false, error: toApiError(failure) }));
    });
    return () => controller.abort();
  }, [open, attempt]);

  useEffect(() => sessionEnded.subscribe(() => {
    if (!live.current) return; // a burst of refusals needs only one replacement
    live.current = false;
    const now = Date.now();
    replaced.current = [...replaced.current.filter((at) => now - at < WINDOW_MS), now];
    const giveUp = replaced.current.length > REPLACEMENTS_ALLOWED;
    const error = giveUp ? new ApiError(401, 'session_required', 'the session was refused') : undefined;
    setStatus((previous) => ({ ready: false, generation: previous.generation + 1, error }));
    if (!giveUp) setAttempt((n) => n + 1);
  }), []);

  const reopen = useCallback(() => {
    replaced.current = [];
    setStatus((previous) => ({ ready: false, generation: previous.generation }));
    setAttempt((n) => n + 1);
  }, []);
  return { ...status, error: status.error, reopen };
}
