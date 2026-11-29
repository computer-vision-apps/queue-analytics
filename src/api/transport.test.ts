import { describe, expect, it, vi } from 'vitest';
import { z } from 'zod';
import { error, json } from '../test/queueFixtures';
import { createTransport } from './transport';

describe('loopback transport', () => {
  it('[SEC-02] keeps a known structured failure and correlation reference', async () => {
    const call = createTransport(vi.fn().mockResolvedValue(error('validation_failed', 422)));
    await expect(call.send('/test')).rejects.toMatchObject({ code: 'validation_failed', correlationId: 'ref-42' });
  });

  it('[SEC-02] sanitizes non-JSON and unexpected server responses', async () => {
    const request = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(new Response('error', { status: 500 }))
      .mockResolvedValueOnce(json({ user: 'wrong shape' }));
    const transport = createTransport(request);
    await expect(transport.send('/test')).rejects.toMatchObject({ code: 'http_error' });
    await expect(transport.read(z.number(), '/test')).rejects.toMatchObject({ code: 'invalid_response' });
  });

  it('[OV-03] preserves cancellation and emits a code for other network failures', async () => {
    const request = vi.fn<typeof fetch>()
      .mockRejectedValueOnce(new DOMException('stopped', 'AbortError'))
      .mockRejectedValueOnce(new Error('refused'));
    const { send } = createTransport(request);
    await expect(send('/test')).rejects.toMatchObject({ name: 'AbortError' });
    await expect(send('/test')).rejects.toMatchObject({ code: 'network' });
  });
});
