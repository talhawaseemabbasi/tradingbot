/**
 * Values derived arithmetically from API numbers. Each helper returns null unless every input
 * it needs is present and finite: a partial input never yields a partial (misleading) result.
 */
import { isFiniteNumber, parseUtc, type Level } from './format';

/** Sum of the values; null if any value is not a finite number. An empty list sums to 0. */
export function sumStrict(values: readonly unknown[]): number | null {
  let total = 0;
  for (const v of values) {
    if (!isFiniteNumber(v)) return null;
    total += v;
  }
  return total;
}

/** Capital committed to open positions: the sum of their stakes. */
export function allocatedCapital(positions: ReadonlyArray<{ stake_amount?: unknown }>): number | null {
  return sumStrict(positions.map((p) => p?.stake_amount));
}

/**
 * Capital not committed to open positions. The backend defines
 * equity = starting balance + realized P&L + unrealized P&L, so the wallet balance is
 * equity − unrealized, and the free part of it is that minus the open stakes.
 */
export function availableCapital(equity: unknown, unrealized: unknown, allocated: unknown): number | null {
  if (!isFiniteNumber(equity) || !isFiniteNumber(unrealized) || !isFiniteNumber(allocated)) return null;
  return equity - unrealized - allocated;
}

/** Net return as a fraction of the starting balance. */
export function totalReturn(netPnl: unknown, startingBalance: unknown): number | null {
  if (!isFiniteNumber(netPnl) || !isFiniteNumber(startingBalance) || startingBalance <= 0) return null;
  return netPnl / startingBalance;
}

/** Seconds between an API timestamp and `nowMs` (browser clock); null if unparseable. */
export function ageSeconds(ts: unknown, nowMs: number): number | null {
  const d = parseUtc(ts);
  if (!d || !Number.isFinite(nowMs)) return null;
  return (nowMs - d.getTime()) / 1000;
}

const TF_UNIT_S: Record<string, number> = { m: 60, h: 3600, d: 86400, w: 604800 };

/** Freqtrade timeframe ("5m", "1h", "4h", "1d", "1w") in seconds; null if unrecognised. */
export function timeframeSeconds(tf: unknown): number | null {
  if (typeof tf !== 'string') return null;
  const m = /^(\d+)\s*([mhdw])$/.exec(tf.trim());
  if (!m || !m[1] || !m[2]) return null;
  const n = Number(m[1]);
  const unit = TF_UNIT_S[m[2]];
  return n > 0 && unit !== undefined ? n * unit : null;
}

/** Split a data-freshness key "BTC/USDT 5m" into pair and timeframe. */
export function splitFreshnessKey(key: string): { pair: string; tf: string | null } {
  const i = key.trim().lastIndexOf(' ');
  if (i <= 0) return { pair: key.trim(), tf: null };
  return { pair: key.slice(0, i).trim(), tf: key.slice(i + 1).trim() || null };
}

/** Candles of age after which data counts as stale (same rule as the backend data-quality check). */
export const STALE_CANDLES = 2;

/** Data freshness: ok within 2 candles of the timeframe, warn beyond; unknown if either input is missing. */
export function freshnessLevel(staleHours: unknown, tf: unknown): Level {
  const tfS = timeframeSeconds(tf);
  if (!isFiniteNumber(staleHours) || tfS === null) return 'unknown';
  return staleHours * 3600 > STALE_CANDLES * tfS ? 'warn' : 'ok';
}

/**
 * V2 responses list why values are missing in `errors`. When that list is non-empty, aggregates
 * the backend computed over an empty input (e.g. 0 trades, net 0.00 because Freqtrade was
 * unreachable) are not trustworthy and must be shown as unavailable, not as zero.
 */
export function reportsErrors(errors: unknown): boolean {
  return Array.isArray(errors) && errors.length > 0;
}
