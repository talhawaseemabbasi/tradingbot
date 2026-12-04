/**
 * Pure formatting / classification helpers.
 *
 * They never invent values: anything missing, of the wrong type or non-finite becomes `null`,
 * which the UI renders as "—" with an "unavailable" tooltip.
 */

export const NA_TITLE = 'unavailable';

export const HEARTBEAT_WARN_S = 180;
export const HEARTBEAT_ERROR_S = 600;
export const MODEL_AGE_WARN_H = 48;

export type Level = 'ok' | 'warn' | 'error' | 'unknown' | 'info';
export type Tone = 'gain' | 'loss' | 'flat';

const MINUS = '−';

export function isFiniteNumber(v: unknown): v is number {
  return typeof v === 'number' && Number.isFinite(v);
}

// ---------------------------------------------------------------- numbers

const formatters = new Map<string, Intl.NumberFormat>();

function formatter(minDigits: number, maxDigits: number): Intl.NumberFormat {
  const key = `${minDigits}:${maxDigits}`;
  let f = formatters.get(key);
  if (!f) {
    // Fixed locale so output is stable and identical for every operator.
    f = new Intl.NumberFormat('en-US', {
      minimumFractionDigits: minDigits,
      maximumFractionDigits: maxDigits,
    });
    formatters.set(key, f);
  }
  return f;
}

/** True when |v| rounds to zero at the given number of decimals (so no sign should be shown). */
export function isZeroAt(v: number, digits: number): boolean {
  return Math.abs(v) < 0.5 * 10 ** -digits;
}

function withSign(v: number, digits: number, body: string, forceSign: boolean): string {
  if (isZeroAt(v, digits)) return body;
  if (v < 0) return MINUS + body;
  return forceSign ? `+${body}` : body;
}

/** Fixed-decimals number with thousands separators, e.g. 1234.5 -> "1,234.50". */
export function formatNumber(v: unknown, digits = 2): string | null {
  if (!isFiniteNumber(v)) return null;
  return withSign(v, digits, formatter(digits, digits).format(Math.abs(v)), false);
}

/** Money in the stake currency, always 2 decimals. */
export function formatMoney(v: unknown): string | null {
  return formatNumber(v, 2);
}

/** Money with an explicit sign: "+12.34", "−12.34", or "0.00". */
export function formatSignedMoney(v: unknown): string | null {
  if (!isFiniteNumber(v)) return null;
  return withSign(v, 2, formatter(2, 2).format(Math.abs(v)), true);
}

/** A fraction rendered as a percentage with 2 decimals: 0.1234 -> "12.34%". */
export function formatPct(frac: unknown, digits = 2): string | null {
  if (!isFiniteNumber(frac)) return null;
  const pct = frac * 100;
  return `${withSign(pct, digits, formatter(digits, digits).format(Math.abs(pct)), false)}%`;
}

/** Signed percentage: 0.0123 -> "+1.23%", -0.05 -> "−5.00%". */
export function formatSignedPct(frac: unknown, digits = 2): string | null {
  if (!isFiniteNumber(frac)) return null;
  const pct = frac * 100;
  return `${withSign(pct, digits, formatter(digits, digits).format(Math.abs(pct)), true)}%`;
}

/** Quantities / rates: up to 8 decimals, trailing zeros dropped. */
export function formatQty(v: unknown): string | null {
  if (!isFiniteNumber(v)) return null;
  return withSign(v, 8, formatter(0, 8).format(Math.abs(v)), false);
}

/** Integer counts. Non-integers are rejected rather than silently rounded. */
export function formatInt(v: unknown): string | null {
  if (!isFiniteNumber(v) || !Number.isInteger(v)) return null;
  return formatNumber(v, 0);
}

/** Direction of a value as it is displayed (a value that rounds to 0 is "flat"). */
export function signTone(v: number, displayDigits: number): Tone {
  if (isZeroAt(v, displayDigits)) return 'flat';
  return v > 0 ? 'gain' : 'loss';
}

// ---------------------------------------------------------------- time

const HAS_TZ = /(Z|[+-]\d{2}(:?\d{2})?)$/i;

/**
 * Parse an API timestamp. The contract says all timestamps are ISO-8601 UTC; a timestamp
 * without an explicit offset is therefore interpreted as UTC (not browser-local time).
 * Returns null for anything that is not a recognisable ISO-like date string.
 */
export function parseUtc(value: unknown): Date | null {
  if (typeof value !== 'string') return null;
  let s = value.trim();
  if (!/^\d{4}-\d{2}-\d{2}/.test(s)) return null;
  if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}/.test(s)) s = s.replace(' ', 'T');
  s = s.replace(/(\.\d{3})\d+/, '$1'); // Python emits microseconds; JS Date keeps milliseconds
  if (/T\d{2}:\d{2}/.test(s) && !HAS_TZ.test(s)) s += 'Z';
  const ms = Date.parse(s);
  return Number.isNaN(ms) ? null : new Date(ms);
}

/** Unix timestamp (seconds, or milliseconds if it is clearly too large to be seconds). */
export function fromUnix(v: unknown): Date | null {
  if (!isFiniteNumber(v)) return null;
  const ms = Math.abs(v) >= 1e12 ? v : v * 1000;
  const d = new Date(ms);
  return Number.isNaN(d.getTime()) ? null : d;
}

const pad = (n: number, w = 2): string => String(n).padStart(w, '0');

/** Browser-local time, "YYYY-MM-DD HH:mm:ss". */
export function formatLocal(d: Date): string {
  return (
    `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ` +
    `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
  );
}

/** UTC, "YYYY-MM-DD HH:mm:ss UTC" (used for title attributes). */
export function formatUtc(d: Date): string {
  return `${d.toISOString().slice(0, 19).replace('T', ' ')} UTC`;
}

/** Human duration from seconds: "42 s", "3 m 05 s", "2 h 07 m", "3 d 4 h". */
export function formatDuration(seconds: unknown): string | null {
  if (!isFiniteNumber(seconds)) return null;
  const neg = seconds < 0;
  const s = Math.round(Math.abs(seconds));
  let out: string;
  if (s < 60) out = `${s} s`;
  else if (s < 3600) out = `${Math.floor(s / 60)} m ${pad(s % 60)} s`;
  else if (s < 86400) out = `${Math.floor(s / 3600)} h ${pad(Math.floor((s % 3600) / 60))} m`;
  else out = `${Math.floor(s / 86400)} d ${Math.floor((s % 86400) / 3600)} h`;
  return neg ? `${MINUS}${out}` : out;
}

export function formatHours(h: unknown): string | null {
  if (!isFiniteNumber(h)) return null;
  return `${formatNumber(h, 1)} h`;
}

// ---------------------------------------------------------------- status classification

/** Heartbeat freshness: warn above 180 s, error above 600 s. */
export function heartbeatLevel(ageSeconds: unknown): Level {
  if (!isFiniteNumber(ageSeconds)) return 'unknown';
  if (ageSeconds > HEARTBEAT_ERROR_S) return 'error';
  if (ageSeconds > HEARTBEAT_WARN_S) return 'warn';
  return 'ok';
}

/** Model age: warn above 48 h; error above the configured max_model_age_hours when known. */
export function modelAgeLevel(hours: unknown, maxHours?: unknown): Level {
  if (!isFiniteNumber(hours)) return 'unknown';
  if (isFiniteNumber(maxHours) && hours > maxHours) return 'error';
  if (hours > MODEL_AGE_WARN_H) return 'warn';
  return 'ok';
}

export function severityLevel(sev: unknown): Level {
  switch (typeof sev === 'string' ? sev.toLowerCase() : '') {
    case 'critical':
      return 'error';
    case 'warning':
      return 'warn';
    case 'info':
      return 'info';
    default:
      return 'unknown';
  }
}

/** Booleans stored as SQLite integers come back as 0/1; anything else is "unknown". */
export function flag(v: unknown): boolean | null {
  if (v === true || v === 1) return true;
  if (v === false || v === 0) return false;
  return null;
}

/**
 * Kill switch semantics (backend `risk/killswitch.py`): the switch is a file whose *presence*
 * blocks new entries. The API returns its JSON object when present and `null` when absent.
 * A missing field (undefined) is "unknown", never "clear".
 */
export function killSwitchState(v: unknown): 'engaged' | 'clear' | 'unknown' {
  if (v === null) return 'clear';
  if (typeof v === 'object') return 'engaged'; // any present object (even unexpected) fails closed
  return 'unknown';
}

/** Normalise a "reasons" field (list, single string, or something unexpected) for display. */
export function reasonList(v: unknown): string[] | null {
  if (v === null || v === undefined) return null;
  if (Array.isArray(v)) return v.map((x) => (typeof x === 'string' ? x : JSON.stringify(x)));
  if (typeof v === 'string') return [v];
  return [JSON.stringify(v)];
}

// ---------------------------------------------------------------- trading mode

export type KnownMode = 'paper' | 'live';

export type ModeResolution =
  | { kind: KnownMode }
  | { kind: 'conflict'; values: string[] }
  | { kind: 'unknown'; reason: string; lastKnown?: KnownMode | null };

/**
 * Combine the `mode` field of every response. All must agree on "paper" or "live";
 * disagreement is a conflict and any other value is unknown. Nothing is assumed.
 */
export function resolveMode(values: readonly unknown[]): ModeResolution {
  if (values.length === 0) return { kind: 'unknown', reason: 'no response from the API yet' };
  const distinct = Array.from(
    new Set(values.map((v) => (typeof v === 'string' ? v.trim().toLowerCase() : '(missing)'))),
  );
  if (distinct.length > 1) return { kind: 'conflict', values: distinct };
  const only = distinct[0];
  if (only === 'paper' || only === 'live') return { kind: only };
  return { kind: 'unknown', reason: `API reported an unrecognised mode value: ${JSON.stringify(only)}` };
}
