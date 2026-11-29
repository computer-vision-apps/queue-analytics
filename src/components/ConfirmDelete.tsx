import { useState, type ReactNode } from 'react';
import { useContent } from '../content/context';
import { errorText } from '../lib/errorText';
import { StatusMessage } from './StatusMessage';

interface Props {
  /** Text of the button that starts the deletion. Also the accessible name of the confirmation group. */
  readonly open: string;
  /** What will be lost, in plain words, shown when the user is asked to confirm. */
  readonly warning: string;
  /** Performs the deletion. Nothing is deleted until the user confirms. */
  readonly onConfirm: () => Promise<unknown>;
  readonly onDeleted: () => void;
}

/** A destructive action that asks first. The first click only asks; the second click deletes. */
export function ConfirmDelete({ open, warning, onConfirm, onDeleted }: Props): ReactNode {
  const { t, has } = useContent();
  const [asking, setAsking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const confirm = (): void => {
    setProblem(null);
    onConfirm().then(
      () => {
        setAsking(false);
        onDeleted();
      },
      (failure: unknown) => setProblem(errorText(t, has, failure)),
    );
  };

  if (!asking) {
    return (
      <button type="button" onClick={() => setAsking(true)}>
        {open}
      </button>
    );
  }
  return (
    <div className="confirm" role="group" aria-label={open}>
      <p>{warning}</p>
      {problem ? <StatusMessage kind="error">{problem}</StatusMessage> : null}
      <button type="button" className="danger" onClick={confirm}>{t('common.deleteYes')}</button>
      <button type="button" onClick={() => { setAsking(false); setProblem(null); }}>{t('common.deleteNo')}</button>
    </div>
  );
}
