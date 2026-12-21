import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '../api/client';

export interface Resource<T> {
  readonly data: T | undefined;
  readonly error: ApiError | undefined;
  readonly loading: boolean;
  readonly reload: () => void;
}

interface Settled<T> {
  readonly key: string;
  readonly data?: T;
  readonly error?: ApiError;
}

export const toApiError = (failure: unknown): ApiError =>
  failure instanceof ApiError ? failure : new ApiError(0, 'network', 'the server could not be reached');

/**
 * Load something from the API.
 *
 * `key` says WHAT is being loaded (for example `events:<sessionId>`): when it changes, the old data is dropped at
 * once, so a reply for the previous thing can never be shown as the new one. `refresh` only says "load it again":
 * the current data stays on screen while the new request is in flight. A request that is no longer wanted is
 * aborted, and a late reply from one is ignored.
 */
export function useResource<T>(
  load: ((signal: AbortSignal) => Promise<T>) | null,
  key: string,
  refresh = 0,
): Resource<T> {
  const [settled, setSettled] = useState<Settled<T> | null>(null);
  const [attempt, setAttempt] = useState(0);
  const loadRef = useRef(load);

  useEffect(() => {
    loadRef.current = load; // written in an effect, never during render
  });

  const enabled = load !== null; // loading may be switched on without the thing being loaded changing

  useEffect(() => {
    const run = loadRef.current;
    if (run === null) return undefined;
    const controller = new AbortController();
    run(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setSettled({ key, data });
      },
      (failure: unknown) => {
        if (!controller.signal.aborted) setSettled({ key, error: toApiError(failure) });
      },
    );
    return () => controller.abort();
  }, [key, refresh, attempt, enabled]);

  const current = load !== null && settled?.key === key ? settled : null;
  const reload = useCallback(() => setAttempt((n) => n + 1), []);
  return { data: current?.data, error: current?.error, loading: load !== null && current === null, reload };
}
