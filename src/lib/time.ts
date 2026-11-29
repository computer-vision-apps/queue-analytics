/** Time display. Instants are UTC on the wire; the viewer sees them in the source's own time zone. */

const EMPTY = '—';

function zoneOrUndefined(timeZone: string): string | undefined {
  try {
    new Intl.DateTimeFormat('en', { timeZone });
    return timeZone;
  } catch {
    return undefined; // an unknown zone must not break the page: fall back to the viewer's own
  }
}

export function formatClock(iso: string | null | undefined, timeZone: string, locale: string): string {
  if (!iso) return EMPTY;
  const moment = new Date(iso);
  if (Number.isNaN(moment.getTime())) return EMPTY;
  return new Intl.DateTimeFormat(locale, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    timeZoneName: 'short', // times are shown in the source's zone, which may not be the viewer's: always name it
    timeZone: zoneOrUndefined(timeZone),
  }).format(moment);
}

export function formatDateTime(iso: string | null | undefined, timeZone: string, locale: string): string {
  if (!iso) return EMPTY;
  const moment = new Date(iso);
  if (Number.isNaN(moment.getTime())) return EMPTY;
  return new Intl.DateTimeFormat(locale, {
    dateStyle: 'medium',
    timeStyle: 'long', // 'long' adds the zone name
    timeZone: zoneOrUndefined(timeZone),
  }).format(moment);
}

/** Seconds of media time as m:ss. */
export function formatMediaTime(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

export const viewerTimeZone = (): string => {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone;
  } catch {
    return 'UTC';
  }
};
