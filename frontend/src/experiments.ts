/**
 * Pure data shaping for the Experiments page: the V3 forward research accounts
 * (GET /api/v3/experiments) and the evidence comparison (GET /api/v3/comparison).
 *
 * Same rules as the rest of the dashboard: nothing is estimated or filled in. Missing, non-finite or
 * placeholder input becomes null, which the UI renders as unavailable ("—"). Numbers of different
 * evidence types are never combined: each comparison cell is shaped from its own object only.
 */
import type { ExperimentOutage, ExperimentPosition, ExperimentTrade } from './api';
import { reportsErrors } from './derive';
import {
  formatHours,
  formatInt,
  formatMoney,
  formatNumber,
  formatPct,
  formatSignedMoney,
  formatSignedPct,
  isFiniteNumber,
  type Level,
} from './format';
import { verdictLevel } from './labels';

const MINUS = '−';

export const DEFAULT_EXPERIMENT_NOTE =
  'Experimental research accounts — simulated fills, 100 USDT virtual each. NOT production validation; never promotes a strategy automatically.';

/** Banner text: the API's own `note` when it sends one, otherwise the fixed disclaimer. */
export function bannerText(note: unknown): string {
  return str(note) ?? DEFAULT_EXPERIMENT_NOTE;
}

function str(v: unknown): string | null {
  return typeof v === 'string' && v.trim() ? v.trim() : null;
}

function num(v: unknown): number | null {
  return isFiniteNumber(v) ? v : null;
}

function nonNegative(v: unknown): number | null {
  return isFiniteNumber(v) && v >= 0 ? v : null;
}

function isObj(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v);
}

function strings(v: unknown): string[] | null {
  if (!Array.isArray(v)) return null;
  return v.map((x) => (typeof x === 'string' ? x : JSON.stringify(x)));
}

// ---------------------------------------------------------------- account status

export type ExperimentStatusKind = 'running' | 'stale' | 'halted' | 'not_started' | 'unknown';

export interface ExperimentStatusInfo {
  kind: ExperimentStatusKind;
  level: Level;
  label: string;
  /** Tooltip text. */
  detail: string;
}

const STATUS: Record<Exclude<ExperimentStatusKind, 'unknown'>, Omit<ExperimentStatusInfo, 'kind'>> = {
  running: {
    level: 'ok',
    label: 'running',
    detail: 'Heartbeat within the last 10 minutes; no risk halt and no kill switch.',
  },
  stale: {
    level: 'warn',
    label: 'stale',
    detail: 'No heartbeat for over 10 minutes (or none recorded): the account may be down.',
  },
  halted: {
    level: 'error',
    label: 'halted',
    detail: 'A risk halt or the kill switch blocks new entries for this account.',
  },
  not_started: {
    level: 'info',
    label: 'not started',
    detail: 'No start is recorded in the forward ledger yet.',
  },
};

/** Status badge of an experiment account. Anything unrecognised is "unknown", never "running". */
export function experimentStatus(v: unknown): ExperimentStatusInfo {
  const n = typeof v === 'string' ? v.trim().toLowerCase().replace(/[\s-]+/g, '_') : '';
  if (n === 'running' || n === 'stale' || n === 'halted' || n === 'not_started') return { kind: n, ...STATUS[n] };
  const raw = str(v);
  return {
    kind: 'unknown',
    level: 'unknown',
    label: raw ?? 'status unavailable',
    detail: `The API did not report a recognised status (${raw === null ? 'missing' : JSON.stringify(raw)}).`,
  };
}

/**
 * True when the forward ledger records a start. The backend reports `days_elapsed: 0` and trade
 * aggregates of 0 for an account that has not started; those are placeholders, not observations.
 */
export function hasStarted(a: { started_at?: unknown; status?: unknown }): boolean {
  return str(a.started_at) !== null && experimentStatus(a.status).kind !== 'not_started';
}

// ---------------------------------------------------------------- minimum observation period

export interface ObservationProgress {
  elapsed: number | null;
  remaining: number | null;
  /** Minimum observation period in days as implied by the API (elapsed + remaining); null once reached. */
  minimum: number | null;
  /** 0–1 (1 once the minimum is reached); null when unavailable. */
  fraction: number | null;
  reached: boolean | null;
}

const NO_PROGRESS: ObservationProgress = { elapsed: null, remaining: null, minimum: null, fraction: null, reached: null };

/**
 * Progress through the pre-registered minimum observation period (90 days for the V3 accounts).
 * Derived only from the API's own `days_elapsed` and `days_remaining_to_minimum`, so it always agrees
 * with the backend; unavailable before the account has started.
 */
export function observationProgress(a: {
  started_at?: unknown;
  status?: unknown;
  days_elapsed?: unknown;
  days_remaining_to_minimum?: unknown;
}): ObservationProgress {
  if (!hasStarted(a)) return { ...NO_PROGRESS };
  const elapsed = nonNegative(a.days_elapsed);
  const remaining = nonNegative(a.days_remaining_to_minimum);
  if (remaining === null) return { ...NO_PROGRESS, elapsed };
  if (remaining === 0) return { elapsed, remaining, minimum: null, fraction: 1, reached: true };
  if (elapsed === null) return { elapsed, remaining, minimum: null, fraction: null, reached: false };
  const minimum = elapsed + remaining;
  return { elapsed, remaining, minimum, fraction: Math.min(1, elapsed / minimum), reached: false };
}

/** Days with one decimal: 12.5 -> "12.5 d". */
export function formatDays(v: unknown): string | null {
  const s = formatNumber(v, 1);
  return s === null ? null : `${s} d`;
}

/** "0.5 of 90 d", "95.0 d · minimum reached", or null when unavailable. */
export function progressText(p: ObservationProgress): string | null {
  if (p.reached === true) return p.elapsed === null ? 'minimum reached' : `${formatDays(p.elapsed)} · minimum reached`;
  if (p.elapsed === null || p.minimum === null) return null;
  const m = Math.round(p.minimum * 10) / 10;
  return `${formatNumber(p.elapsed, 1)} of ${formatNumber(m, Number.isInteger(m) ? 0 : 1)} d`;
}

// ---------------------------------------------------------------- verdicts

/** "INCONCLUSIVE - minimum observation period not reached" -> head "INCONCLUSIVE", rest "minimum …". */
export function splitVerdict(v: unknown): { head: string; rest: string | null } | null {
  const s = str(v);
  if (s === null) return null;
  const m = /^(.*?)\s+[-–—]\s+(.*)$/.exec(s);
  if (!m || !m[1] || !m[2]) return { head: s, rest: null };
  return { head: m[1].trim(), rest: m[2].trim() || null };
}

/** Verdict colour from its leading word: PASS ok, FAIL error, INCONCLUSIVE warn, OBSERVED info. */
export function experimentVerdictLevel(v: unknown): Level {
  const parts = splitVerdict(v);
  if (parts === null) return 'unknown';
  if (parts.head.toUpperCase() === 'OBSERVED') return 'info';
  return verdictLevel(parts.head);
}

// ---------------------------------------------------------------- integrity

export interface Integrity {
  level: Level;
  label: string;
  issues: string[];
}

const RANK: Record<Level, number> = { ok: 0, info: 1, unknown: 2, warn: 3, error: 4 };

/**
 * Configuration / code integrity of an account. Warns when the frozen configuration or the strategy
 * code changed since the recorded start; the backend reports `config_intact: false` for an account
 * that has not started (no ledger entry to compare with), which is "not started", not a change.
 */
export function configIntegrity(a: {
  started_at?: unknown;
  status?: unknown;
  config_intact?: unknown;
  code_changed_since_start?: unknown;
  counts_as_production_validation?: unknown;
}): Integrity {
  const found: Array<{ level: Level; short: string; text: string }> = [];
  if (a.counts_as_production_validation !== false) {
    found.push({
      level: 'error',
      short: 'validation flag',
      text: `Expected counts_as_production_validation = false, got ${JSON.stringify(a.counts_as_production_validation ?? null)}.`,
    });
  }
  if (!hasStarted(a)) {
    found.push({
      level: 'unknown',
      short: 'not started',
      text: 'Integrity is checked against the start ledger once the account has started.',
    });
  } else {
    if (a.config_intact === false) {
      found.push({
        level: 'warn',
        short: 'config changed',
        text: 'Configuration changed since start: results after the change belong to a new version.',
      });
    } else if (a.config_intact !== true) {
      found.push({ level: 'unknown', short: 'config unverified', text: 'Config integrity not reported by the API.' });
    }
    if (a.code_changed_since_start === true) {
      found.push({
        level: 'warn',
        short: 'code changed',
        text: 'Strategy / risk code changed since start without a recorded code update.',
      });
    } else if (a.code_changed_since_start !== false) {
      found.push({ level: 'unknown', short: 'code unverified', text: 'Code-change check not reported by the API.' });
    }
  }
  if (found.length === 0) return { level: 'ok', label: 'intact', issues: [] };
  return {
    level: found.reduce<Level>((worst, f) => (RANK[f.level] > RANK[worst] ? f.level : worst), 'ok'),
    label: found.map((f) => f.short).join(' · '),
    issues: found.map((f) => f.text),
  };
}

// ---------------------------------------------------------------- account view

/**
 * Trade-derived aggregates (closed trades, wins / losses, win rate, profit factor, expectancy, realized
 * P&L and drawdown, fees) are shown only for a started account whose response lists no errors: the
 * backend computes them from an empty trade list (0 / 0.0) when the account has not started or its trade
 * database is missing or unreadable, so they would otherwise read as real zeros.
 */
export function tradeStatsUsable(a: { started_at?: unknown; status?: unknown; errors?: unknown }): boolean {
  return hasStarted(a) && !reportsErrors(a.errors);
}

export const NOT_MEANINGFUL_TEXT = 'n < 30 trades: not statistically meaningful';

/** Small-sample warning; shown unless the API explicitly says the sample is meaningful. */
export function significanceNote(v: unknown): string | null {
  if (v === true) return null;
  if (v === false) return NOT_MEANINGFUL_TEXT;
  return 'sample-size flag not reported: treat as not statistically meaningful';
}

export interface StrategyView {
  id: string | null;
  family: string | null;
  tf: string | null;
  /** [] = any regime; null = not reported. */
  regimes: string[] | null;
  params: unknown;
}

export function strategyViews(v: unknown): StrategyView[] | null {
  if (!Array.isArray(v)) return null;
  return v.map((s) => {
    const o = isObj(s) ? s : {};
    return {
      id: str(o.id),
      family: str(o.family),
      tf: str(o.tf),
      regimes: Array.isArray(o.allowed_regimes) ? o.allowed_regimes.map(String) : null,
      params: o.params ?? null,
    };
  });
}

export interface AccountView {
  id: string | null;
  status: ExperimentStatusInfo;
  started: boolean;
  startedAt: string | null;
  virtualBalance: number | null;
  configHash: string | null;
  strategies: StrategyView[] | null;
  progress: ObservationProgress;
  statsUsable: boolean;
  closedTrades: number | null;
  wins: number | null;
  losses: number | null;
  winRate: number | null;
  profitFactor: number | null;
  expectancyUsdt: number | null;
  realizedUsdt: number | null;
  realizedReturn: number | null;
  maxDrawdownRealized: number | null;
  feesUsdt: number | null;
  significance: string | null;
  openPositions: ExperimentPosition[] | null;
  recentTrades: ExperimentTrade[] | null;
  equity: number | null;
  unrealizedUsdt: number | null;
  maxDrawdownSampled: number | null;
  heartbeatAgeS: number | null;
  downtimeHours: number | null;
  uptimeFraction: number | null;
  outages: ExperimentOutage[] | null;
  halts: string[] | null;
  killSwitch: boolean | null;
  processBlocks: string[] | null;
  verdict: string | null;
  integrity: Integrity;
  errors: string[];
}

/** Display view of one account from GET /api/v3/experiments (tolerates a malformed entry). */
export function accountView(raw: unknown): AccountView {
  const a = isObj(raw) ? raw : {};
  const usable = tradeStatsUsable(a);
  const trade = (v: unknown): number | null => (usable ? num(v) : null);
  return {
    id: str(a.experiment_id),
    status: experimentStatus(a.status),
    started: hasStarted(a),
    startedAt: str(a.started_at),
    virtualBalance: num(a.virtual_balance_usdt),
    configHash: str(a.config_hash),
    strategies: strategyViews(a.strategies),
    progress: observationProgress(a),
    statsUsable: usable,
    closedTrades: trade(a.closed_trades),
    wins: trade(a.wins),
    losses: trade(a.losses),
    winRate: trade(a.win_rate),
    profitFactor: trade(a.profit_factor),
    expectancyUsdt: trade(a.expectancy_usdt),
    realizedUsdt: trade(a.realized_usdt),
    realizedReturn: trade(a.realized_return),
    maxDrawdownRealized: trade(a.max_drawdown_realized),
    feesUsdt: trade(a.fees_usdt),
    significance: significanceNote(a.statistically_meaningful),
    openPositions: Array.isArray(a.open_positions) ? (a.open_positions as ExperimentPosition[]) : null,
    recentTrades: Array.isArray(a.recent_trades) ? (a.recent_trades as ExperimentTrade[]) : null,
    equity: num(a.equity),
    unrealizedUsdt: num(a.unrealized_usdt),
    maxDrawdownSampled: num(a.max_drawdown_sampled),
    heartbeatAgeS: num(a.heartbeat_age_s),
    downtimeHours: num(a.downtime_hours),
    uptimeFraction: num(a.uptime_fraction),
    outages: Array.isArray(a.outages) ? (a.outages as ExperimentOutage[]) : null,
    halts: strings(a.halts),
    killSwitch: typeof a.kill_switch === 'boolean' ? a.kill_switch : null,
    processBlocks: strings(a.process_blocks),
    verdict: str(a.verdict),
    integrity: configIntegrity(a),
    errors: strings(a.errors) ?? [],
  };
}

/** `errors` of each account by experiment id, to mark the comparison's paper cells consistently. */
export function errorsByExperiment(experiments: unknown): Map<string, unknown> {
  const out = new Map<string, unknown>();
  if (!Array.isArray(experiments)) return out;
  for (const e of experiments) {
    const id = isObj(e) ? str(e.experiment_id) : null;
    if (id !== null && isObj(e)) out.set(id, e.errors);
  }
  return out;
}

// ---------------------------------------------------------------- evidence comparison

/** Evidence types the backend defines (backend/trademind/api/v3.py), weakest to strongest. */
export const KNOWN_EVIDENCE_KEYS = [
  'historical_backtest',
  'locked_holdout',
  'experimental_shadow',
  'experimental_paper',
  'approved_prospective_paper',
  'real_money',
] as const;

const ROW_META_KEYS = new Set(['candidate', 'name']);

export interface EvidenceColumn {
  key: string;
  /** Column header: the API's label, or the raw key when the API sent none. */
  label: string;
  fromApi: boolean;
}

/**
 * One column per evidence type, in the order of the API's `labels` map, headed by the API's own
 * label. An evidence cell found in the rows whose type is missing from `labels` is still shown
 * (headed by its raw key) rather than silently dropped.
 */
export function evidenceColumns(labels: unknown, rows: unknown): EvidenceColumn[] {
  const cols: EvidenceColumn[] = [];
  const seen = new Set<string>();
  if (isObj(labels)) {
    for (const [key, v] of Object.entries(labels)) {
      if (ROW_META_KEYS.has(key)) continue;
      const label = str(v);
      cols.push({ key, label: label ?? key, fromApi: label !== null });
      seen.add(key);
    }
  }
  if (Array.isArray(rows)) {
    for (const r of rows) {
      if (!isObj(r)) continue;
      for (const [key, v] of Object.entries(r)) {
        if (ROW_META_KEYS.has(key) || seen.has(key) || !isObj(v) || !('available' in v)) continue;
        cols.push({ key, label: key, fromApi: false });
        seen.add(key);
      }
    }
  }
  return cols;
}

export type EvidenceCellView =
  | { available: true; data: Record<string, unknown> }
  | { available: false; status: string | null; reason: string };

/** A cell's metrics are shown only when the API says `available: true`; otherwise "unavailable" + reason. */
export function evidenceCell(v: unknown): EvidenceCellView {
  if (!isObj(v)) return { available: false, status: null, reason: 'not reported by the API' };
  if (v.available === true) return { available: true, data: v };
  const status = str(v.status);
  if (v.available === false) return { available: false, status, reason: str(v.reason) ?? 'no reason given by the API' };
  return { available: false, status, reason: 'availability not reported by the API' };
}

/** Keys of a research `checks` map whose value is false (or the string "False"); null if not a map. */
export function failedChecks(checks: unknown): string[] | null {
  if (!isObj(checks)) return null;
  return Object.entries(checks)
    .filter(([, v]) => v === false || (typeof v === 'string' && v.trim().toLowerCase() === 'false'))
    .map(([k]) => k);
}

export type MetricKind =
  | 'int'
  | 'num2'
  | 'num4'
  | 'sig3'
  | 'pct'
  | 'signedPct'
  | 'money'
  | 'signedMoney'
  | 'hours'
  | 'days'
  | 'text'
  | 'code'
  | 'time'
  | 'verdict'
  | 'status';

export interface Metric {
  label: string;
  kind: MetricKind;
  value: unknown;
  /** Tooltip, e.g. why a value is withheld. */
  title?: string;
}

/** Number with `sig` significant digits (p-values): 0.10812 -> "0.108", 0.000412 -> "0.000412". */
export function formatSignificant(v: unknown, sig = 3): string | null {
  if (!isFiniteNumber(v)) return null;
  const s = v.toPrecision(sig);
  const out = s.includes('e') ? s : String(Number(s));
  return out.startsWith('-') ? MINUS + out.slice(1) : out;
}

/** Text for a metric value; null (rendered as unavailable) for anything missing. Never 0 for null. */
export function formatMetric(kind: MetricKind, v: unknown): string | null {
  switch (kind) {
    case 'int':
      return formatInt(v);
    case 'num2':
      return formatNumber(v, 2);
    case 'num4':
      return formatNumber(v, 4);
    case 'sig3':
      return formatSignificant(v, 3);
    case 'pct':
      return formatPct(v);
    case 'signedPct':
      return formatSignedPct(v);
    case 'money':
      return formatMoney(v);
    case 'signedMoney':
      return formatSignedMoney(v);
    case 'hours':
      return formatHours(v);
    case 'days':
      return formatDays(v);
    case 'text':
    case 'code':
    case 'time':
    case 'verdict':
    case 'status':
      return str(v);
  }
}

const WITHHELD =
  'unavailable: the account has not started or the API reported errors for it, so these trade aggregates are placeholders';

/**
 * Metrics shown in an available comparison cell, taken only from that cell's own object.
 * Returns null for an evidence type without a fixed layout (rendered generically).
 * `accountErrors` is the matching account's `errors` from /api/v3/experiments, if known.
 */
export function cellMetrics(key: string, d: Record<string, unknown>, accountErrors?: unknown): Metric[] | null {
  switch (key) {
    case 'historical_backtest':
      return [
        { label: 'Status', kind: 'verdict', value: d.status },
        { label: 'Trades', kind: 'int', value: d.trades },
        { label: 'Expectancy (R)', kind: 'num4', value: d.expectancy_r },
        { label: 'Holm p', kind: 'sig3', value: d.holm_p },
        { label: 'Profit factor', kind: 'num2', value: d.profit_factor },
      ];
    case 'experimental_shadow':
      return [
        { label: 'Shadow ID', kind: 'code', value: d.shadow_id },
        { label: 'Signals logged', kind: 'int', value: d.signals_logged },
      ];
    case 'experimental_paper': {
      const started = hasStarted(d);
      const usable = tradeStatsUsable({ started_at: d.started_at, status: d.status, errors: accountErrors });
      const trade = (label: string, kind: MetricKind, value: unknown): Metric =>
        usable ? { label, kind, value } : { label, kind, value: null, title: WITHHELD };
      return [
        { label: 'Account', kind: 'code', value: d.experiment_id },
        { label: 'Status', kind: 'status', value: d.status },
        { label: 'Started', kind: 'time', value: d.started_at },
        { label: 'Days elapsed', kind: 'days', value: started ? d.days_elapsed : null },
        { label: 'Days to minimum', kind: 'days', value: started ? d.days_remaining_to_minimum : null },
        trade('Closed trades', 'int', d.closed_trades),
        trade('Win rate', 'pct', d.win_rate),
        trade('Profit factor', 'num2', d.profit_factor),
        trade('Realized', 'signedMoney', d.realized_usdt),
        trade('Realized return', 'signedPct', d.realized_return),
        { label: 'Equity', kind: 'money', value: d.equity },
        { label: 'Max DD (sampled)', kind: 'pct', value: d.max_drawdown_sampled },
        { label: 'Downtime', kind: 'hours', value: d.downtime_hours },
        { label: 'Verdict', kind: 'verdict', value: d.verdict },
      ];
    }
    default:
      return null;
  }
}
