import { useState, type FormEvent, type ReactNode } from 'react';
import { api } from '../api/client';
import { outcomeSchema, type AnnotationItem } from '../api/schemas';
import { StatusMessage } from '../components/StatusMessage';
import { useContent } from '../content/context';
import { errorText } from '../lib/errorText';
import { useResource } from '../lib/useResource';
import { ResourceState } from './ResourceState';

const editKey = (edit: AnnotationItem | undefined, reset: number): string =>
  [edit?.id, edit?.version, reset].join(':');

export function Annotations({ id }: { readonly id: string }): ReactNode {
  const { t, has } = useContent();
  const resource = useResource((signal) => api.annotations(id, signal), id);
  const comparison = useResource((signal) => api.comparison(id, signal), id);
  const observations = useResource((signal) => api.events(id, signal), id);
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  const [edit, setEdit] = useState<AnnotationItem>();
  const [reset, setReset] = useState(0);
  const submit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const parsed = outcomeSchema.safeParse(data.get('outcome'));
    const reason = data.get('reason');
    if (!parsed.success || typeof reason !== 'string') return;
    setProblem('');
    setBusy(true);
    const payload = { mediaSeconds: Number(data.get('time')), outcome: parsed.data, reason };
    void api.annotate(id, payload, edit).then(() => {
      resource.reload();
      setEdit(undefined);
      setReset((value) => value + 1);
    }, (failure: unknown) => setProblem(errorText(t, has, failure))).finally(() => setBusy(false));
  };
  return <section className="surface">
    <h2>{t('adjust.title')}</h2>
    <p>{t('adjust.explainer')}</p>
    <ResourceState resource={comparison} /><ResourceState resource={observations} />
    <div className="comparison">
      <EventList title={t('eval.truth')} events={comparison.data?.events} />
      <EventList title={t('eval.counter')} events={observations.data?.items} />
    </div>
    <form onSubmit={submit} key={editKey(edit, reset)}>
      <div className="form-grid">
        <label>{t('history.clipTime')}<input type="number" name="time" min="0" max="1800" step=".01"
          defaultValue={edit?.mediaSeconds} required /></label>
        <label>{t('adjust.outcome')}<select name="outcome" defaultValue={edit?.outcome}>
          {outcomeSchema.options.map((outcome) => <option key={outcome} value={outcome}>
            {t(`events.${outcome}`)}</option>)}
        </select></label>
        <label>{t('adjust.reason')}<textarea name="reason" maxLength={300} required defaultValue={edit?.reason} /></label>
      </div>
      <button className="primary" type="submit" disabled={busy}>{t(edit ? 'adjust.revise' : 'adjust.save')}</button>
      {edit ? <button type="button" onClick={() => setEdit(undefined)}>{t('common.cancel')}</button> : null}
      {problem ? <StatusMessage kind="error">{problem}</StatusMessage> : null}
    </form>
    <ResourceState resource={resource} />
    <AnnotationHistory items={resource.data} onEdit={setEdit} />
  </section>;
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
