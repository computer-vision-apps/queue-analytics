import { afterEach, expect, it, vi } from 'vitest';
import { createApi } from '../api/client';
import { error, json, summary } from '../test/queueFixtures';
import { followSummary } from './followSummary';

class Stream extends EventTarget {
  close = vi.fn();

  emit(data: unknown): void {
    this.dispatchEvent(new MessageEvent('summary', { data: JSON.stringify(data) }));
  }

  fail(): void {
    this.dispatchEvent(new Event('error'));
  }
}

const live = { ...summary, status: 'RUNNING' as const, freshness: 'live' as const };

afterEach(() => vi.useRealTimers());

it('[OV-03] reports reconnecting then polls after repeated errors and stops on final', async () => {
  vi.useFakeTimers();
  const stream = new Stream();
  const onSummary = vi.fn();
  const onConnection = vi.fn();
  const onError = vi.fn();
  const request = vi.fn<typeof fetch>().mockResolvedValueOnce(json(live)).mockResolvedValueOnce(json(summary));
  const factory = vi.fn(() => stream);
  const stop = followSummary(createApi(request), live.id, factory, { onSummary, onConnection, onError });

  await vi.advanceTimersByTimeAsync(0);
  expect(onConnection).toHaveBeenCalledWith('connecting');
  stream.dispatchEvent(new Event('open'));
  expect(onConnection).toHaveBeenCalledWith('live');
  stream.emit({ invalid: 'summary' });
  stream.emit(live);
  expect(onSummary).toHaveBeenCalledTimes(2);
  stream.fail();
  expect(onConnection).toHaveBeenLastCalledWith('reconnecting');
  stream.fail();
  stream.fail();
  expect(onConnection).toHaveBeenLastCalledWith('polling');
  await vi.advanceTimersByTimeAsync(2000);
  expect(onConnection).toHaveBeenLastCalledWith('closed');
  expect(onSummary).toHaveBeenLastCalledWith(summary);
  await vi.advanceTimersByTimeAsync(4000);
  expect(request).toHaveBeenCalledTimes(2);
  stop();
  expect(stream.close).toHaveBeenCalled();
});

it('[OV-03] passes an initial API failure to the page without opening a stream', async () => {
  const source = vi.fn(() => new Stream());
  const onError = vi.fn();
  const request = vi.fn<typeof fetch>().mockResolvedValueOnce(error('storage_unavailable'));
  const stop = followSummary(createApi(request), live.id, source, { onSummary: vi.fn(), onConnection: vi.fn(), onError });
  await vi.waitFor(() => expect(onError).toHaveBeenCalledWith(expect.objectContaining({ code: 'storage_unavailable' })));
  expect(source).not.toHaveBeenCalled();
  stop();
});
