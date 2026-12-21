import { useState, type ReactNode } from 'react';
import { api } from '../api/client';
import { StatusMessage } from '../components/StatusMessage';
import { useContent } from '../content/context';
import { errorText } from '../lib/errorText';
import type { UploadPermission } from '../lib/uploadPermission';

interface Props {
  readonly permission: UploadPermission;
  readonly recheck: () => void;
  readonly onSelect: (clipId: string) => void;
}

/** The file input exists only once the server has confirmed that it accepts uploads. */
export function UploadField({ permission, recheck, onSelect }: Props): ReactNode {
  const { t } = useContent();
  switch (permission.state) {
    case 'checking': return <StatusMessage kind="info">{t('calibration.uploadChecking')}</StatusMessage>;
    case 'unverified': return <StatusMessage kind="error">
      <span>{t('calibration.uploadUnverified')}</span>{' '}
      <button type="button" onClick={recheck}>{t('calibration.uploadRecheck')}</button>
    </StatusMessage>;
    case 'off': return <p className="upload-field">{t('calibration.uploadOff')}</p>;
    case 'allowed': return <Picker permission={permission} onSelect={onSelect} />;
  }
}

function Picker({ permission, onSelect }: {
  readonly permission: Extract<UploadPermission, { state: 'allowed' }>; readonly onSelect: (clipId: string) => void;
}): ReactNode {
  const { t, has } = useContent();
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState('');
  const handleUpload = (file: File | undefined): void => {
    if (!file) return;
    setUploading(true);
    setUploadError('');
    void api.uploadVideo(file).then((clip) => onSelect(clip.id),
      (failure: unknown) => setUploadError(errorText(t, has, failure))).finally(() => setUploading(false));
  };
  const { destination, minutes, demo } = permission;
  return <div className="upload-field">
    <p id="upload-notice">
      {t('calibration.uploadNotice', { destination, minutes })} {demo ? t('calibration.uploadNoticeDemo') : null}
    </p>
    <label>{t('calibration.upload')}
      <input type="file" accept=".mp4,.webm,video/mp4,video/webm" disabled={uploading}
        aria-describedby="upload-notice"
        onChange={(e) => { handleUpload(e.currentTarget.files?.[0]); e.currentTarget.value = ''; }} />
    </label>
    {uploading ? <StatusMessage kind="info">{t('calibration.uploading')}</StatusMessage> : null}
    {uploadError ? <StatusMessage kind="error">{uploadError}</StatusMessage> : null}
  </div>;
}
