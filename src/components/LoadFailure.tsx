import type { ReactNode } from 'react';
import { useContent } from '../content/context';
import { errorText } from '../lib/errorText';
import { StatusMessage } from './StatusMessage';

interface Props {
  readonly error: unknown;
  readonly onRetry: () => void;
}

/** The standard "this could not be loaded" banner with a retry button. Renders nothing when there is no error. */
export function LoadFailure({ error, onRetry }: Props): ReactNode {
  const { t, has } = useContent();
  if (!error) return null;
  return (
    <StatusMessage kind="error" action={{ label: t('common.retry'), onClick: onRetry }}>
      {errorText(t, has, error)}
    </StatusMessage>
  );
}
