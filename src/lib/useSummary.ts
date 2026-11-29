import { useCallback, useEffect, useState } from 'react';
import type { ApiClient, ApiError } from '../api/client';
import type { Freshness, Summary } from '../api/schemas';
import { defaultStreamFactory, followSummary, type Connection, type StreamFactory } from './followSummary';

export type { Connection } from './followSummary';

/**
 * How long a "live" run may go without any update reaching the page before the page stops calling it live. The
 * server sends a new summary at least every half second while frames are processed and marks a run stale itself
 * after 5 s without a frame, so 6 s of silence means the page has lost the server or the connection.
 */
export const SILENCE_MS = 6000;

export interface SummaryState {
  readonly summary: Summary | undefined;
  /** The server's freshness, except that a live run the page has not heard from for SILENCE_MS is stale. */
  readonly freshness: Freshness | undefined;
  /** True when freshness was lowered because nothing has arrived; the badge then says why. */
  readonly silent: boolean;
  readonly connection: Connection;
  readonly error: ApiError | undefined;
  readonly refresh: () => void;
}

interface Held {
  readonly sessionId: string;
  readonly summary?: Summary;
  readonly receivedAt?: number;
  readonly connection?: Connection;
  readonly error?: ApiError;
}

/** What the page may claim now. Only a live claim can go out of date; stale, unknown and final are never raised. */
export function judgeFreshness(held: Held | null, now: number): { freshness: Freshness | undefined; silent: boolean } {
  const claimed = held?.summary?.freshness;
  const silent = claimed === 'live' && now - (held?.receivedAt ?? now) > SILENCE_MS;
  return { freshness: silent ? 'stale' : claimed, silent };
}

/** The current time, refreshed once a second while `active`, so a page can notice that nothing has arrived. */
function useClock(active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return undefined;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [active]);
  return now;
}

/** The live summary of one session. State is keyed by session, so a reply for another session is never shown. */
export function useSummary(
  api: ApiClient,
  sessionId: string | null,
  factory: StreamFactory | null = defaultStreamFactory,
): SummaryState {
  const [held, setHeld] = useState<Held | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (sessionId === null) return undefined;
    const patch = (change: Partial<Held>): void =>
      setHeld((prev) => ({ ...(prev?.sessionId === sessionId ? prev : {}), sessionId, ...change }));
    return followSummary(api, sessionId, factory, {
      onSummary: (summary) => patch({ summary, receivedAt: Date.now(), error: undefined }),
      onConnection: (connection) => patch({ connection }),
      onError: (error) => patch({ error }),
    });
  }, [api, sessionId, factory, attempt]);

  const current = held !== null && held.sessionId === sessionId ? held : null;
  const now = useClock(current?.summary?.freshness === 'live');
  const refresh = useCallback(() => setAttempt((n) => n + 1), []);
  return {
    summary: current?.summary,
    ...judgeFreshness(current, now),
    connection: connectionOf(sessionId, current),
    error: current?.error,
    refresh,
  };
}

function connectionOf(sessionId: string | null, held: Held | null): Connection {
  return sessionId === null ? 'idle' : (held?.connection ?? 'connecting');
}
