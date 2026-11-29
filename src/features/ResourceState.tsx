import type { ReactNode } from 'react';
import { StatusMessage } from '../components/StatusMessage';
import { useContent } from '../content/context';
import { errorText } from '../lib/errorText';
import type { Resource } from '../lib/useResource';

export function ResourceState({ resource }: { readonly resource: Resource<unknown> }): ReactNode {
  const { t, has } = useContent();
  if (resource.loading) return <StatusMessage kind="info">{t('common.loading')}</StatusMessage>;
  if (!resource.error) return null;
  return <StatusMessage kind="error">
    <span>{errorText(t, has, resource.error)}</span>
    <button type="button" onClick={resource.reload}>{t('common.retry')}</button>
  </StatusMessage>;
}
