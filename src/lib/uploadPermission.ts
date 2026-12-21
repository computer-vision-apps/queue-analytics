import type { AppMeta } from '../api/schemas';
import type { Resource } from './useResource';

/** What the page may do with a file, decided only from server settings it has actually received. */
export type UploadPermission =
  | { readonly state: 'checking' | 'unverified' | 'off' }
  | { readonly state: 'allowed'; readonly destination: string; readonly minutes: number; readonly demo: boolean };

export const wholeMinutes = (seconds: number): number => Math.max(1, Math.round(seconds / 60));

export function uploadPermission(meta: Resource<AppMeta>, destination: string): UploadPermission {
  if (meta.data === undefined) return { state: meta.error ? 'unverified' : 'checking' };
  if (!meta.data.uploadsEnabled) return { state: 'off' };
  const { uploadTtlSeconds, mode } = meta.data;
  return { state: 'allowed', destination, minutes: wholeMinutes(uploadTtlSeconds), demo: mode === 'demo' };
}
