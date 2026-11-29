import { describe, expect, it } from 'vitest';
import { formatClock, formatDateTime, formatMediaTime, viewerTimeZone } from './time';

describe('time formatting', () => {
  it('[OV-04] shows an instant in the requested time zone and names the zone', () => {
    expect(formatClock('2026-11-10T18:30:05.000Z', 'America/Chicago', 'en-US')).toBe('12:30:05 PM CST');
    expect(formatClock('2026-11-10T18:30:05.000Z', 'UTC', 'en-US')).toBe('06:30:05 PM UTC');
    expect(formatDateTime('2026-11-10T18:30:05.000Z', 'America/Chicago', 'en-US')).toMatch(/12:30:05 PM CST$/);
  });

  it('shows a dash for a missing or unparseable instant rather than a made-up time', () => {
    expect(formatClock(null, 'UTC', 'en')).toBe('—');
    expect(formatClock(undefined, 'UTC', 'en')).toBe('—');
    expect(formatClock('not a date', 'UTC', 'en')).toBe('—');
    expect(formatDateTime('', 'UTC', 'en')).toBe('—');
    expect(formatDateTime('nope', 'UTC', 'en')).toBe('—');
  });

  it('survives an unknown time zone by using the viewer zone', () => {
    expect(formatClock('2026-11-10T18:30:05.000Z', 'Mars/Olympus', 'en-US')).toMatch(/\d{2}:\d{2}:\d{2}/);
  });

  it('formats a date and time', () => {
    expect(formatDateTime('2026-11-10T18:30:05.000Z', 'UTC', 'en-US')).toContain('Nov 10, 2026');
  });

  it('formats media time as minutes and seconds', () => {
    expect(formatMediaTime(0)).toBe('0:00');
    expect(formatMediaTime(65.9)).toBe('1:05');
    expect(formatMediaTime(-4)).toBe('0:00');
  });

  it('reports a zone for the viewer', () => {
    expect(viewerTimeZone().length).toBeGreaterThan(0);
  });
});
