import { afterEach, expect, it, vi } from 'vitest';
import { ApiError } from '../api/client';
import { once, pendingKey, settle, uncertain } from './intents';

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

const refused = (status: number, code = 'conflict') => new ApiError(status, code, 'no');

it('keeps one key per intent until it is settled', () => {
  const first = pendingKey('a');
  expect(pendingKey('a')).toBe(first);
  expect(pendingKey('b')).not.toBe(first);
  settle('a');
  expect(pendingKey('a')).not.toBe(first);
});

it('forgets a pending intent after half an hour', () => {
  vi.useFakeTimers();
  const first = pendingKey('old');
  vi.advanceTimersByTime(31 * 60_000);
  expect(pendingKey('old')).not.toBe(first);
});

it('keeps the key only while the server may have acted on the request', async () => {
  for (const failure of [refused(0, 'network'), refused(503), refused(401), refused(429),
    refused(200, 'invalid_response'), new TypeError('boom')]) {
    expect(uncertain(failure)).toBe(true);
  }
  for (const status of [400, 404, 409, 412, 422]) expect(uncertain(refused(status))).toBe(false);

  const seen: string[] = [];
  const send = (failure: Error) => once('c', (key) => {
    seen.push(key);
    return Promise.reject(failure);
  });
  await expect(send(refused(0, 'network'))).rejects.toThrow();
  await expect(send(refused(422))).rejects.toThrow();
  await expect(once('c', (key) => Promise.resolve(key))).resolves.not.toBe(seen[0]);
  expect(seen[1]).toBe(seen[0]);
});

it('still reconciles a retry when the browser gives no storage', () => {
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
    throw new DOMException('blocked');
  });
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
    throw new DOMException('blocked');
  });
  const first = pendingKey('private-window');
  expect(pendingKey('private-window')).toBe(first);
});
