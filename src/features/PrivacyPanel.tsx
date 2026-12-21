import type { ReactNode } from 'react';
import type { AppMeta } from '../api/schemas';
import { useContent } from '../content/context';
import { wholeMinutes } from '../lib/uploadPermission';

/** Says only what the server's settings confirm about where data goes and how long it stays. */
export function PrivacyPanel({ meta }: { readonly meta: AppMeta | undefined }): ReactNode {
  const { t } = useContent();
  return <section className="surface privacy">
    <h2>{t('help.privacy.title')}</h2>
    {meta ? <StoragePolicy meta={meta} /> : <p>{t('help.privacy.unknown')}</p>}
    <p>{t('help.privacy.body')}</p>
    <h2>{t('help.limits.title')}</h2><p>{t('help.limits.body')}</p>
  </section>;
}

function StoragePolicy({ meta }: { readonly meta: AppMeta }): ReactNode {
  const { t } = useContent();
  const minutes = wholeMinutes(meta.uploadTtlSeconds);
  const days = Math.max(1, Math.round(meta.runRetentionSeconds / 86_400));
  return <>
    <p>{meta.mode === 'demo'
      ? t('help.privacy.demo', { minutes: wholeMinutes(meta.runRetentionSeconds) })
      : t('help.privacy.local', { days })}</p>
    <p>{meta.uploadsEnabled ? t('help.privacy.uploads', { minutes }) : t('help.privacy.uploadsOff')}</p>
  </>;
}
