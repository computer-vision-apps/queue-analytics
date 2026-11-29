import { ApiError, type ApiClient } from '../api/client';
import { summarySchema, type Summary } from '../api/schemas';

export type Connection = 'idle' | 'connecting' | 'live' | 'reconnecting' | 'polling' | 'closed';
interface SummaryStream {
  close(): void;
  addEventListener(type: string, listener: EventListener): void;
}
export type StreamFactory = (url: string) => SummaryStream;

export interface Handlers {
  readonly onSummary: (summary: Summary) => void;
  readonly onConnection: (connection: Connection) => void;
  readonly onError: (error: ApiError | undefined) => void;
}

const MAX_STREAM_ERRORS = 3;
const POLL_MS = 2000;

export const defaultStreamFactory: StreamFactory | null =
  typeof EventSource === 'undefined' ? null : (url) => new EventSource(url);

/**
 * Follow one session's summary: read it once, then follow the server-sent stream while the run is going. If the
 * stream keeps failing, fall back to polling and say so through `onConnection`. Returns a function that stops
 * everything (stream, timer and any request in flight).
 */
export function followSummary(
  api: ApiClient,
  sessionId: string,
  factory: StreamFactory | null,
  handlers: Handlers,
): () => void {
  const controller = new AbortController();
  let stream: SummaryStream | null = null;
  let timer: ReturnType<typeof setInterval> | undefined;
  let streamErrors = 0;

  const stop = (): void => {
    controller.abort();
    stream?.close();
    if (timer !== undefined) clearInterval(timer);
  };
  const fail = (failure: unknown): void => {
    if (!controller.signal.aborted) handlers.onError(failure instanceof ApiError ? failure : undefined);
  };
  const apply = (summary: Summary): void => {
    handlers.onSummary(summary);
    if (summary.status === 'RUNNING') return;
    stream?.close();
    if (timer !== undefined) clearInterval(timer);
    handlers.onConnection('closed');
  };
  const poll = (): void => {
    api.summary(sessionId, controller.signal).then(apply, fail);
  };
  const startPolling = (): void => {
    stream?.close();
    handlers.onConnection('polling');
    timer = setInterval(poll, POLL_MS);
  };
  const openStream = (make: StreamFactory): void => {
    handlers.onConnection('connecting');
    const source = make(api.streamUrl(sessionId));
    stream = source;
    source.addEventListener('open', () => handlers.onConnection('live'));
    source.addEventListener('summary', (event) => {
      streamErrors = 0;
      handlers.onConnection('live');
      const parsed = summarySchema.safeParse(JSON.parse(String((event as MessageEvent<unknown>).data)));
      if (parsed.success) apply(parsed.data);
    });
    source.addEventListener('error', () => {
      streamErrors += 1;
      if (streamErrors >= MAX_STREAM_ERRORS) startPolling();
      else handlers.onConnection('reconnecting');
    });
  };

  api.summary(sessionId, controller.signal).then((first) => {
    apply(first);
    if (first.status !== 'RUNNING') return;
    if (factory === null) startPolling();
    else openStream(factory);
  }, fail);
  return stop;
}
