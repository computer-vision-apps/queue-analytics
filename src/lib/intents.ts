/**
 * Remembers what the page asked the server to create until the server has answered. If the reply is lost (a dropped
 * connection, a reload), the same request is sent with the same Idempotency-Key and the server returns what it
 * already made. A new click after an answer is a new intent with a new key.
 */
import { ApiError } from '../api/client';

const STORE = 'queue-analytics.intents';
const KEEP_MS = 30 * 60_000;

interface Pending {
  readonly key: string;
  readonly at: number;
}

let memory: Record<string, Pending> = {}; // used only where storage is unavailable

function read(): Record<string, Pending> {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(STORE) ?? '{}');
    memory = typeof saved === 'object' && saved !== null ? (saved as Record<string, Pending>) : {};
  } catch {
    /* private browsing or a damaged value: fall back to what this page remembers */
  }
  const fresh = Object.entries(memory).filter(([, item]) => Date.now() - item.at < KEEP_MS);
  return Object.fromEntries(fresh);
}

function write(next: Record<string, Pending>): void {
  memory = next;
  try {
    localStorage.setItem(STORE, JSON.stringify(next));
  } catch {
    /* the in-memory copy still covers a retry without a reload */
  }
}

const newKey = (): string =>
  Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, '0')).join('');

export function pendingKey(intent: string): string {
  const all = read();
  const key = all[intent]?.key ?? newKey();
  write({ ...all, [intent]: { key, at: Date.now() } });
  return key;
}

export function settle(intent: string): void {
  write(Object.fromEntries(Object.entries(read()).filter(([name]) => name !== intent)));
}

/** Whether the server may have acted on a request even though it failed here. */
export function uncertain(failure: unknown): boolean {
  if (!(failure instanceof ApiError)) return true;
  const retryable = failure.status === 0 || failure.status >= 500 || failure.status === 401 || failure.status === 429;
  return retryable || failure.code === 'invalid_response';
}

export async function once<T>(intent: string, send: (key: string) => Promise<T>): Promise<T> {
  try {
    const result = await send(pendingKey(intent));
    settle(intent);
    return result;
  } catch (failure) {
    if (!uncertain(failure)) settle(intent);
    throw failure;
  }
}
