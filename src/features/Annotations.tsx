import { useState, type FormEvent, type ReactNode } from 'react';
import { api } from '../api/client';
import { outcomeSchema, type AnnotationItem } from '../api/schemas';
import { StatusMessage } from '../components/StatusMessage';
import { useContent } from '../content/context';
import { errorText } from '../lib/errorText';
import { useResource } from '../lib/useResource';
import { GroundTruthLengths } from './GroundTruthLengths';
import { ResourceState } from './ResourceState';

type DraftEvent = { readonly seconds: number; readonly outcome: 'ENTERED_QUEUE' | 'LEFT_UNSERVED' | 'REACHED_SERVICE' };

export function Annotations({ id }: { readonly id: string }): ReactNode {
  const { t, has } = useContent();
  const resource = useResource((signal) => api.annotations(id, signal), id);
  const comparison = useResource((signal) => api.comparison(id, signal), id);
  const observations = useResource((signal) => api.events(id, signal), id);
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  const [edit, setEdit] = useState<AnnotationItem>();
  const [draft, setDraft] = useState<DraftEvent>();
  const [draftKey, setDraftKey] = useState(0);
  const [reset, setReset] = useState(0);
  const [blind, setBlind] = useState(false);
  const [reviewer, setReviewer] = useState('');
  const pickEvent = (seconds: number, outcome: DraftEvent['outcome']): void => {
    setEdit(undefined);
    setDraft({ seconds, outcome });
    setDraftKey((k) => k + 1);
  };
  const submit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const parsed = outcomeSchema.safeParse(data.get('outcome'));
    const reason = data.get('reason');
    if (!parsed.success || typeof reason !== 'string') return;
    setProblem('');
    setBusy(true);
    const cleanActor = reviewer.trim();
    const payload = {
      mediaSeconds: Number(data.get('time')),
      outcome: parsed.data,
      reason,
      ...(cleanActor ? { actor: cleanActor } : {}),
    };
    void api.annotate(id, payload, edit).then(() => {
      resource.reload();
      setEdit(undefined);
      setDraft(undefined);
      setReset((value) => value + 1);
    }, (failure: unknown) => setProblem(errorText(t, has, failure))).finally(() => setBusy(false));
  };
  return <section className="surface">
    <h2>{t('adjust.title')}</h2>
    <p>{t('adjust.explainer')}</p>
    <ReviewModeBar blind={blind} reviewer={reviewer} exportHref={api.blindExportUrl(id)}
      onToggleBlind={setBlind} onReviewer={setReviewer} />
    {blind ? <p className="notice">{t('adjust.blindNotice')}</p> : <>
      <ResourceState resource={comparison} /><ResourceState resource={observations} />
      <div className="comparison">
        <EventList title={t('eval.truth')} events={comparison.data?.events} />
        <EventList title={t('eval.counter')} events={observations.data?.items} />
      </div>
    </>}
    <AnnotationForm key={[edit?.id, edit?.version, draftKey, reset].join(':')}
      edit={edit} draft={draft} busy={busy} problem={problem} onSubmit={submit} onCancel={() => setEdit(undefined)} />
    <ResourceState resource={resource} />
    <AnnotationHistory items={resource.data} onEdit={setEdit} />
    <GroundTruthLengths id={id} annotator={reviewer} onPickEvent={pickEvent} />
  </section>;
}

function ReviewModeBar({ blind, reviewer, exportHref, onToggleBlind, onReviewer }: {
  readonly blind: boolean; readonly reviewer: string; readonly exportHref: string;
  readonly onToggleBlind: (next: boolean) => void; readonly onReviewer: (name: string) => void;
}): ReactNode {
  const { t } = useContent();
  return <>
    <div className="actions">
      <label className="inline-toggle"><input type="checkbox" checked={blind}
        onChange={(e) => onToggleBlind(e.currentTarget.checked)} />
        <span>{t('adjust.blindMode')}</span></label>
      <a className="download" href={exportHref} download>{t('adjust.blindExport')}</a>
    </div>
    <label>{t('adjust.reviewer')}
      <input type="text" maxLength={80} value={reviewer} onChange={(e) => onReviewer(e.currentTarget.value)} />
    </label>
  </>;
}

function AnnotationForm({ edit, draft, busy, problem, onSubmit, onCancel }: {
  readonly edit?: AnnotationItem; readonly draft?: DraftEvent; readonly busy: boolean;
  readonly problem: string; readonly onSubmit: (e: FormEvent<HTMLFormElement>) => void; readonly onCancel: () => void;
}): ReactNode {
  const { t } = useContent();
  const initialTime = edit ? edit.mediaSeconds : draft?.seconds;
  const initialOutcome = edit ? edit.outcome : draft?.outcome;
  return <form onSubmit={onSubmit}>
    <div className="form-grid">
      <label>{t('history.clipTime')}<input type="number" name="time" min="0" max="1800" step=".01"
        defaultValue={initialTime} required /></label>
      <label>{t('adjust.outcome')}<select name="outcome" defaultValue={initialOutcome}>
        {outcomeSchema.options.map((outcome) => <option key={outcome} value={outcome}>
          {t(`events.${outcome}`)}</option>)}
      </select></label>
      <label>{t('adjust.reason')}<textarea name="reason" maxLength={300} required defaultValue={edit?.reason} /></label>
    </div>
    <button className="primary" type="submit" disabled={busy}>{t(edit ? 'adjust.revise' : 'adjust.save')}</button>
    {edit ? <button type="button" onClick={onCancel}>{t('common.cancel')}</button> : null}
    {problem ? <StatusMessage kind="error">{problem}</StatusMessage> : null}
  </form>;
}

function EventList({ title, events }: {
  readonly title: string;
  readonly events?: readonly { mediaSeconds: number; outcome: string }[];
}): ReactNode {
  const { t, formatNumber } = useContent();
  return <div>
    <h3>{title}</h3>
    {events?.length === 0 ? <p>{t('events.empty')}</p> : null}
    <ol>{events?.map((event, index) => <li key={index}>{t('events.entry',
      { seconds: formatNumber(Math.round(event.mediaSeconds * 100) / 100), outcome: t(`events.${event.outcome}`) })}</li>)}</ol>
  </div>;
}

function AnnotationHistory({ items, onEdit }: {
  readonly items?: readonly AnnotationItem[]; readonly onEdit: (item: AnnotationItem) => void;
}): ReactNode {
  const { t, formatNumber } = useContent();
  const latest = new Map(items?.map((item) => [item.id, item.version]));
  return <>
    {items?.length === 0 ? <p>{t('adjust.empty')}</p> : null}
    <ul>{items?.map((item) => <li key={`${item.id}:${item.version}`}>
      {t('adjust.entry', { seconds: formatNumber(item.mediaSeconds), outcome: t(`events.${item.outcome}`),
        version: item.version, reason: item.reason })}
      {latest.get(item.id) === item.version ? <button type="button" onClick={() => onEdit(item)}>
        {t('adjust.edit')}</button> : null}
    </li>)}</ul>
  </>;
}
