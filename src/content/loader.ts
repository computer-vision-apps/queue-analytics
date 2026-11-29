import type { ContentModel } from './types';
import { parseStrictJson } from './strictJson';
import { validateContent } from './validate';
import bundledRaw from '../../public/queue-analytics.model.json';

let bundled: ContentModel | undefined;

/** The last-known-good copy compiled into the app from the very same public/queue-analytics.model.json. */
export function bundledContent(): ContentModel {
  bundled ??= validateContent(bundledRaw);
  return bundled;
}

/** Fetch, strictly parse and validate the content file. Rejects on any problem; callers keep the bundled copy. */
export async function loadContent(
  url: string,
  fetchImpl: typeof fetch = fetch,
  signal?: AbortSignal,
): Promise<ContentModel> {
  const response = await fetchImpl(url, { cache: 'no-cache', signal });
  if (!response.ok) throw new Error(`content request failed with status ${response.status}`);
  return validateContent(parseStrictJson(await response.text()));
}
