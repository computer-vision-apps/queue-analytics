import type { z } from 'zod';
import { errorBodySchema } from './schemas';

/** A failed request. `code` is the API's stable error code, or `network` / `invalid_response` for local failures. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly correlationId?: string,
  ) {
    super(message);
  }
}

export interface Versioned<T> {
  readonly value: T;
  readonly etag: string | null;
}

export interface Call {
  readonly method?: string;
  readonly body?: unknown;
  readonly headers?: Record<string, string>;
  readonly signal?: AbortSignal;
}

async function failure(response: Response): Promise<ApiError> {
  try {
    const parsed = errorBodySchema.safeParse(await response.json());
    if (parsed.success) {
      const { code, message, correlationId } = parsed.data.error;
      return new ApiError(response.status, code, message, correlationId);
    }
  } catch {
    /* fall through to the generic error */
  }
  return new ApiError(response.status, 'http_error', `request failed with status ${response.status}`);
}

const invalid = (status: number): ApiError =>
  new ApiError(status, 'invalid_response', 'the server sent an unexpected reply');

/** All HTTP lives here. Responses are validated against zod schemas before the rest of the app sees them. */
export function createTransport(fetchImpl: typeof fetch) {
  async function send(path: string, call: Call = {}): Promise<Response> {
    const hasBody = call.body !== undefined;
    let response: Response;
    try {
      response = await fetchImpl(path, {
        method: call.method ?? 'GET',
        headers: { ...(hasBody ? { 'Content-Type': 'application/json' } : {}), ...call.headers },
        body: hasBody ? JSON.stringify(call.body) : undefined,
        signal: call.signal,
        cache: 'no-store',
      });
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') throw error;
      throw new ApiError(0, 'network', 'the server could not be reached');
    }
    if (!response.ok) throw await failure(response);
    return response;
  }

  async function versioned<S extends z.ZodType>(
    schema: S,
    path: string,
    call: Call = {},
  ): Promise<Versioned<z.output<S>>> {
    const response = await send(path, call);
    const parsed = schema.safeParse(await response.json());
    if (!parsed.success) throw invalid(response.status);
    return { value: parsed.data, etag: response.headers.get('ETag') };
  }

  async function read<S extends z.ZodType>(schema: S, path: string, call: Call = {}): Promise<z.output<S>> {
    return (await versioned(schema, path, call)).value;
  }

  return { send, read, versioned };
}
