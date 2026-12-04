import { describe, expect, it } from 'vitest';
import {
  ageSeconds,
  allocatedCapital,
  availableCapital,
  freshnessLevel,
  reportsErrors,
  splitFreshnessKey,
  sumStrict,
  timeframeSeconds,
  totalReturn,
} from './derive';

describe('derived capital figures', () => {
  it('sums strictly: any missing value makes the total unavailable', () => {
    expect(sumStrict([1, 2, 3.5])).toBe(6.5);
    expect(sumStrict([])).toBe(0);
    expect(sumStrict([1, null, 3])).toBeNull();
    expect(sumStrict([1, Number.NaN])).toBeNull();
  });

  it('allocated capital is the sum of open stakes', () => {
    expect(allocatedCapital([{ stake_amount: 10 }, { stake_amount: 15.5 }])).toBe(25.5);
    expect(allocatedCapital([])).toBe(0);
    expect(allocatedCapital([{ stake_amount: 10 }, { stake_amount: null }])).toBeNull();
  });

  it('available capital = equity − unrealized − allocated, only with every input', () => {
    expect(availableCapital(1010, 10, 300)).toBe(700);
    expect(availableCapital(null, 10, 300)).toBeNull();
    expect(availableCapital(1010, null, 300)).toBeNull();
    expect(availableCapital(1010, 10, null)).toBeNull();
  });

  it('total return needs a positive starting balance', () => {
    expect(totalReturn(50, 1000)).toBe(0.05);
    expect(totalReturn(-20, 1000)).toBe(-0.02);
    expect(totalReturn(50, 0)).toBeNull();
    expect(totalReturn(null, 1000)).toBeNull();
  });

  it('treats a non-empty errors list as "aggregates unreliable"', () => {
    expect(reportsErrors(['freqtrade trades: ConnectError'])).toBe(true);
    expect(reportsErrors([])).toBe(false);
    expect(reportsErrors(null)).toBe(false);
    expect(reportsErrors(undefined)).toBe(false);
  });
});

describe('time / freshness', () => {
  it('computes ages from API timestamps', () => {
    const now = Date.UTC(2026, 11, 4, 12, 0, 0);
    expect(ageSeconds('2026-12-04T11:59:00Z', now)).toBe(60);
    expect(ageSeconds('2026-12-04T11:59:00', now)).toBe(60); // offset-less = UTC
    expect(ageSeconds('garbage', now)).toBeNull();
    expect(ageSeconds(null, now)).toBeNull();
  });

  it('parses Freqtrade timeframes', () => {
    expect(timeframeSeconds('5m')).toBe(300);
    expect(timeframeSeconds('15m')).toBe(900);
    expect(timeframeSeconds('1h')).toBe(3600);
    expect(timeframeSeconds('4h')).toBe(14400);
    expect(timeframeSeconds('1d')).toBe(86400);
    expect(timeframeSeconds('0m')).toBeNull();
    expect(timeframeSeconds('1y')).toBeNull();
    expect(timeframeSeconds(null)).toBeNull();
  });

  it('splits data-freshness keys', () => {
    expect(splitFreshnessKey('BTC/USDT 5m')).toEqual({ pair: 'BTC/USDT', tf: '5m' });
    expect(splitFreshnessKey('BTC/USDT')).toEqual({ pair: 'BTC/USDT', tf: null });
  });

  it('flags data older than 2 candles of its timeframe', () => {
    expect(freshnessLevel(0.1, '5m')).toBe('ok'); // 6 min <= 10 min
    expect(freshnessLevel(0.2, '5m')).toBe('warn'); // 12 min > 10 min
    expect(freshnessLevel(2, '1h')).toBe('ok');
    expect(freshnessLevel(2.01, '1h')).toBe('warn');
    expect(freshnessLevel(null, '1h')).toBe('unknown');
    expect(freshnessLevel(1, 'weird')).toBe('unknown');
  });
});
