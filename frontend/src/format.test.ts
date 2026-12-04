import { describe, expect, it } from 'vitest';
import {
  flag,
  formatDuration,
  formatInt,
  formatLocal,
  formatMoney,
  formatPct,
  formatQty,
  formatSignedMoney,
  formatSignedPct,
  formatUtc,
  fromUnix,
  heartbeatLevel,
  killSwitchState,
  modelAgeLevel,
  parseUtc,
  reasonList,
  resolveMode,
  severityLevel,
  signTone,
} from './format';

const M = '−';

describe('money / numbers', () => {
  it('formats money to 2 decimals with grouping', () => {
    expect(formatMoney(1234.5)).toBe('1,234.50');
    expect(formatMoney(0)).toBe('0.00');
    expect(formatMoney(-12.345)).toBe(`${M}12.35`);
  });

  it('never invents a value for missing / non-finite input', () => {
    for (const v of [null, undefined, Number.NaN, Number.POSITIVE_INFINITY, '12', {}]) {
      expect(formatMoney(v)).toBeNull();
      expect(formatSignedMoney(v)).toBeNull();
      expect(formatPct(v)).toBeNull();
    }
  });

  it('signs P&L explicitly and does not show a sign for values that round to zero', () => {
    expect(formatSignedMoney(12.3)).toBe('+12.30');
    expect(formatSignedMoney(-12.3)).toBe(`${M}12.30`);
    expect(formatSignedMoney(-0.004)).toBe('0.00');
    expect(formatSignedMoney(0.004)).toBe('0.00');
    expect(signTone(-0.004, 2)).toBe('flat');
    expect(signTone(-0.006, 2)).toBe('loss');
    expect(signTone(0.006, 2)).toBe('gain');
  });

  it('formats fractions as percentages with 2 decimals', () => {
    expect(formatPct(0.1234)).toBe('12.34%');
    expect(formatPct(0.005)).toBe('0.50%');
    expect(formatPct(0)).toBe('0.00%');
    expect(formatSignedPct(-0.05)).toBe(`${M}5.00%`);
    expect(formatSignedPct(0.0123)).toBe('+1.23%');
  });

  it('formats quantities and integers', () => {
    expect(formatQty(0.00012345)).toBe('0.00012345');
    expect(formatQty(43210.5)).toBe('43,210.5');
    expect(formatInt(3)).toBe('3');
    expect(formatInt(2.5)).toBeNull();
  });
});

describe('timestamps', () => {
  it('parses ISO-8601 UTC variants', () => {
    const want = Date.UTC(2026, 11, 4, 12, 30, 15);
    expect(parseUtc('2026-12-04T12:30:15Z')?.getTime()).toBe(want);
    expect(parseUtc('2026-12-04T12:30:15+00:00')?.getTime()).toBe(want);
    expect(parseUtc('2026-12-04T13:30:15+01:00')?.getTime()).toBe(want);
    // Python microseconds, and offset-less values (contract: UTC) are read as UTC, not local time.
    expect(parseUtc('2026-12-04T12:30:15.123456+00:00')?.getTime()).toBe(want + 123);
    expect(parseUtc('2026-12-04T12:30:15')?.getTime()).toBe(want);
    expect(parseUtc('2026-12-04 12:30:15')?.getTime()).toBe(want);
  });

  it('rejects non-timestamps', () => {
    for (const v of ['', 'yesterday', '12:30', null, undefined, 1733315415, '2026-13-45T99:00:00Z']) {
      expect(parseUtc(v)).toBeNull();
    }
  });

  it('formats UTC for titles and local time for display', () => {
    const d = new Date(Date.UTC(2026, 0, 2, 3, 4, 5));
    expect(formatUtc(d)).toBe('2026-01-02 03:04:05 UTC');
    expect(formatLocal(d)).toMatch(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/);
    expect(formatLocal(d)).toBe(
      `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ` +
        `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}:${String(d.getSeconds()).padStart(2, '0')}`,
    );
  });

  it('converts unix seconds and milliseconds', () => {
    expect(fromUnix(1733315415)?.toISOString()).toBe('2024-12-04T12:30:15.000Z');
    expect(fromUnix(1733315415000)?.toISOString()).toBe('2024-12-04T12:30:15.000Z');
    expect(fromUnix(null)).toBeNull();
  });

  it('formats durations', () => {
    expect(formatDuration(42)).toBe('42 s');
    expect(formatDuration(185)).toBe('3 m 05 s');
    expect(formatDuration(7620)).toBe('2 h 07 m');
    expect(formatDuration(3 * 86400 + 4 * 3600)).toBe('3 d 4 h');
    expect(formatDuration(null)).toBeNull();
  });
});

describe('status thresholds', () => {
  it('heartbeat: warn above 180 s, error above 600 s', () => {
    expect(heartbeatLevel(0)).toBe('ok');
    expect(heartbeatLevel(180)).toBe('ok');
    expect(heartbeatLevel(181)).toBe('warn');
    expect(heartbeatLevel(600)).toBe('warn');
    expect(heartbeatLevel(601)).toBe('error');
    expect(heartbeatLevel(null)).toBe('unknown');
  });

  it('model age: warn above 48 h, error above configured max', () => {
    expect(modelAgeLevel(10)).toBe('ok');
    expect(modelAgeLevel(48)).toBe('ok');
    expect(modelAgeLevel(48.1)).toBe('warn');
    expect(modelAgeLevel(73, 72)).toBe('error');
    expect(modelAgeLevel(undefined, 72)).toBe('unknown');
  });

  it('maps severities, flags, kill switch and reasons', () => {
    expect(severityLevel('critical')).toBe('error');
    expect(severityLevel('warning')).toBe('warn');
    expect(severityLevel('info')).toBe('info');
    expect(severityLevel('weird')).toBe('unknown');
    expect(flag(1)).toBe(true);
    expect(flag(0)).toBe(false);
    expect(flag(null)).toBeNull();
    expect(killSwitchState(null)).toBe('clear');
    expect(killSwitchState({ engaged: true, reason: 'manual' })).toBe('engaged');
    expect(killSwitchState(undefined)).toBe('unknown');
    expect(reasonList(['a', 'b'])).toEqual(['a', 'b']);
    expect(reasonList('x')).toEqual(['x']);
    expect(reasonList(null)).toBeNull();
  });
});

describe('mode resolution', () => {
  it('requires every response to agree', () => {
    expect(resolveMode(['paper', 'paper'])).toEqual({ kind: 'paper' });
    expect(resolveMode(['live'])).toEqual({ kind: 'live' });
    expect(resolveMode(['paper', 'live'])).toEqual({ kind: 'conflict', values: ['paper', 'live'] });
    expect(resolveMode(['paper', undefined]).kind).toBe('conflict');
    expect(resolveMode(['demo']).kind).toBe('unknown');
    expect(resolveMode([]).kind).toBe('unknown');
  });
});
