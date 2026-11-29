import { ApiError } from '../api/client';
import type { Translate } from '../content/types';

/** A person-readable message for a failed request. The API's stable `code` picks the wording. */
export function errorText(t: Translate, has: (key: string) => boolean, error: unknown): string {
  if (!(error instanceof ApiError)) return t('error.generic');
  const key = `error.${error.code}`;
  const message = has(key) ? t(key) : t('error.generic');
  return error.correlationId ? `${message} ${t('error.reference', { id: error.correlationId })}` : message;
}
