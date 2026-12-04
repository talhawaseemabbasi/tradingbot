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
  parseUtc,
  type Level,
} from './format';
import { evidenceInfo, verdictLevel } from './labels';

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

/**
 * Verdict colour from its leading word: PASS ok, FAIL error, INCONCLUSIVE / NOT VALIDATED warn,
 * OBSERVED info.
 */
export function experimentVerdictLevel(v: unknown): Level {
  const parts = splitVerdict(v);
  if (parts === null) return 'unknown';
  const head = parts.head.toUpperCase();
  if (head === 'OBSERVED') return 'info';
  if (head === 'NOT VALIDATED') return 'warn';
  return verdictLevel(parts.head);
}

// ---------------------------------------------------------------- financial validation status

export type ValidationKind = 'not_started' | 'collecting' | 'futility' | 'ready' | 'confirmatory_done' | 'unknown';

export interface ValidationInfo {
  kind: ValidationKind;
  /** The API's code as received (trimmed), or null. */
  code: string | null;
  level: Level;
  label: string;
  /** Tooltip text. */
  detail: string;
}

const VALIDATION: Record<string, Omit<ValidationInfo, 'code'>> = {
  NOT_STARTED: {
    kind: 'not_started',
    level: 'unknown',
    label: 'not started',
    detail: 'No forward evidence yet: the account has not started.',
  },
  COLLECTING: {
    kind: 'collecting',
    level: 'info',
    label: 'collecting evidence',
    detail:
      'NOT VALIDATED. Forward evidence is still being collected toward the pre-registered checkpoints (>= 90 days and 200 closed trades for the single confirmatory test).',
  },
  FUTILITY: {
    kind: 'futility',
    level: 'error',
    label: 'futility flag',
    detail:
      'Evidence of negative expectancy at a futility look (non-binding; the owner decides on retirement). Not validated.',
  },
  READY_FOR_CONFIRMATORY_TEST: {
    kind: 'ready',
    level: 'warn',
    label: 'confirmatory test due',
    detail: 'The trades_200 checkpoint is reached: the single pre-registered confirmatory test is due. Not validated yet.',
  },
  CONFIRMATORY_TEST_DONE: {
    kind: 'confirmatory_done',
    level: 'info',
    label: 'confirmatory test recorded',
    detail:
      'The confirmatory test is recorded; the financial acceptance criteria still apply. Even a forward PASS is experimental paper evidence only, never approved validation.',
  },
};

/**
 * Badge for `validation_status`. Nothing maps to "ok": an experiment account never counts as
 * approved validation, whatever its status. Unknown or missing codes are "unknown".
 */
export function validationStatus(v: unknown): ValidationInfo {
  const code = str(v);
  const key = code === null ? '' : code.toUpperCase().replace(/[\s-]+/g, '_');
  const known = VALIDATION[key];
  if (known) return { ...known, code };
  return {
    kind: 'unknown',
    code,
    level: 'unknown',
    label: code ?? 'validation status unavailable',
    detail: `The API did not report a recognised validation status (${code === null ? 'missing' : JSON.stringify(code)}).`,
  };
}

// ---------------------------------------------------------------- evidence label of an account

export const SIMULATED_LABEL = 'SIMULATED · experimental paper';
export const NOT_APPROVED_TEXT = 'not approved validation';

export interface AccountEvidence {
  text: string;
  /** False when the API contradicts the label (simulated: false, or another evidence value). */
  consistent: boolean;
  detail: string;
}

/**
 * The fixed "SIMULATED · experimental paper" label every account carries. It is flagged as
 * inconsistent when the API reports `simulated: false` or an evidence value other than experimental paper.
 */
export function accountEvidence(a: { simulated?: unknown; evidence?: unknown }): AccountEvidence {
  const consistent = evidenceInfo(a.evidence).kind === 'experimental' && a.simulated !== false;
  return {
    text: SIMULATED_LABEL,
    consistent,
    detail: consistent
      ? 'Simulated fills on a virtual balance (Freqtrade dry run). Experimental paper trading: not approved validation and never promotes a strategy.'
      : `The API reported simulated=${JSON.stringify(a.simulated ?? null)} and evidence=${JSON.stringify(a.evidence ?? null)}; expected simulated=true and evidence "experimental paper".`,
  };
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
 * database is missing or unreadable, so they would otherwise read as real zeros. The same applies to the
 * balances (the backend reports total equity = virtual balance + 0 + 0 before the start).
 */
export function tradeStatsUsable(a: { started_at?: unknown; status?: unknown; errors?: unknown }): boolean {
  return hasStarted(a) && !reportsErrors(a.errors);
}

/** Short reasons (shown next to each withheld value); the page explains the placeholders once. */
export const NOT_STARTED_REASON = 'account has not started';
export const ERRORS_REASON = 'withheld: the API reported errors for this account';
export const NO_REASON = 'not reported by the API (no reason given)';

/** Why observed values of an account are withheld, or null when they can be shown. */
export function withheldReason(a: { started_at?: unknown; status?: unknown; errors?: unknown }): string | null {
  if (!hasStarted(a)) return NOT_STARTED_REASON;
  if (reportsErrors(a.errors)) return ERRORS_REASON;
  return null;
}

/** The API's `unavailable` map (metric -> reason), keeping only non-empty string reasons. */
export function apiReasons(v: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (!isObj(v)) return out;
  for (const [k, r] of Object.entries(v)) {
    const s = str(r);
    if (s !== null) out[k] = s;
  }
  return out;
}

/** The API's `statistically_meaningful` flag (n >= the protocol minimum, currently 200 closed trades) is false. */
export const NOT_MEANINGFUL_TEXT = 'sample below the protocol minimum: not statistically meaningful';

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

export interface CheckpointView {
  id: string | null;
  /** As received: an ISO time for dated checkpoints, a text such as "at 30 closed trades (0/30)" otherwise. */
  due: string | null;
  /** `due` parsed as a time, or null when it is a trade-count condition (or unparseable). */
  dueTime: Date | null;
  kind: string | null;
  reached: boolean | null;
}

export function checkpointView(v: unknown): CheckpointView | null {
  if (!isObj(v)) return null;
  const due = str(v.due);
  return {
    id: str(v.id),
    due,
    dueTime: parseUtc(due),
    kind: str(v.kind),
    reached: typeof v.reached === 'boolean' ? v.reached : null,
  };
}

export interface RegimeEntry {
  pair: string;
  regime: string | null;
}

/** Latest regime per pair, sorted by pair; null when not reported. */
export function regimeList(v: unknown): RegimeEntry[] | null {
  if (!isObj(v)) return null;
  return Object.entries(v)
    .map(([pair, r]) => ({ pair, regime: str(r) }))
    .sort((a, b) => a.pair.localeCompare(b.pair));
}

export interface ExecutionQualityView {
  basis: string | null;
  entriesMeasured: number | null;
  entrySlippageBp: number | null;
  exitsMeasured: number | null;
  exitSlippageBp: number | null;
  /** Closed trades per exit reason, most frequent first; null when not reported. */
  exitReasons: Array<{ reason: string; count: number | null }> | null;
}

export function executionQualityView(v: unknown): ExecutionQualityView | null {
  if (!isObj(v)) return null;
  return {
    basis: str(v.basis),
    entriesMeasured: num(v.entries_measured),
    entrySlippageBp: num(v.entry_slippage_bp_mean),
    exitsMeasured: num(v.exits_measured),
    exitSlippageBp: num(v.exit_slippage_bp_mean),
    exitReasons: isObj(v.exit_reasons)
      ? Object.entries(v.exit_reasons)
          .map(([reason, c]) => ({ reason, count: num(c) }))
          .sort((a, b) => (b.count ?? -1) - (a.count ?? -1) || a.reason.localeCompare(b.reason))
      : null,
  };
}

/** Why a slippage mean is null: the API's measured count of 0 means "nothing measured yet". */
export function slippageReason(measured: number | null, what: 'entries' | 'exits'): string {
  return measured === 0 ? `no ${what} measured yet` : NO_REASON;
}

export const TIME_TO_EVIDENCE_LABEL = 'ESTIMATE from historical trade frequency, not a result';

export interface TimeToEvidenceView {
  tradesPerMonth: number | null;
  monthsTo30: number | null;
  monthsTo200: number | null;
  assumption: string | null;
}

/** The API's own time-to-evidence estimate; null when the API sends none (never estimated here). */
export function timeToEvidenceView(v: unknown): TimeToEvidenceView | null {
  if (!isObj(v)) return null;
  return {
    tradesPerMonth: num(v.expected_trades_per_month),
    monthsTo30: num(v.months_to_30_trades),
    monthsTo200: num(v.months_to_200_trades),
    assumption: str(v.assumption),
  };
}

/** Metric keys whose value is withheld for a not-started account or one whose response lists errors. */
export const OBSERVED_KEYS = [
  'closed_trades',
  'wins',
  'losses',
  'win_rate',
  'profit_factor',
  'expectancy_usdt',
  'realized_usdt',
  'realized_return',
  'fees_usdt',
  'per_trade_sharpe',
  'total_equity_usdt',
  'tradable_equity_usdt',
  'available_usdt',
  'reserved_usdt',
  'in_positions_usdt',
  'net_pnl_usdt',
  'net_return',
  'unrealized_usdt',
  'max_drawdown',
  'daily_sharpe_annualized',
  'exposure_fraction',
  'decision_coverage',
  'candles_expected',
  'candles_evaluated',
] as const;

export type ObservedKey = (typeof OBSERVED_KEYS)[number];

export interface AccountView {
  id: string | null;
  /** Human strategy name from the API. */
  label: string | null;
  version: string | null;
  evidence: AccountEvidence;
  status: ExperimentStatusInfo;
  validation: ValidationInfo;
  started: boolean;
  startedAt: string | null;
  /** Starting capital (configuration, shown even before the start). */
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
  feesUsdt: number | null;
  perTradeSharpe: number | null;
  significance: string | null;
  openPositions: ExperimentPosition[] | null;
  recentTrades: ExperimentTrade[] | null;
  /** TOTAL equity including the reserve (`total_equity_usdt`, or `equity` from older responses). */
  totalEquity: number | null;
  tradableEquity: number | null;
  availableUsdt: number | null;
  reservedUsdt: number | null;
  reservedNote: string | null;
  inPositionsUsdt: number | null;
  netPnlUsdt: number | null;
  netReturn: number | null;
  unrealizedUsdt: number | null;
  /** Max drawdown of sampled total equity (`max_drawdown`, or `max_drawdown_sampled` from older responses). */
  maxDrawdown: number | null;
  dailySharpe: number | null;
  exposureFraction: number | null;
  decisionCoverage: number | null;
  candlesExpected: number | null;
  candlesEvaluated: number | null;
  coverageBasis: string | null;
  heartbeatAgeS: number | null;
  downtimeHours: number | null;
  uptimeFraction: number | null;
  outages: ExperimentOutage[] | null;
  halts: string[] | null;
  killSwitch: boolean | null;
  processBlocks: string[] | null;
  regime: RegimeEntry[] | null;
  executionQuality: ExecutionQualityView | null;
  nextCheckpoint: CheckpointView | null;
  checkpoints: CheckpointView[] | null;
  timeToEvidence: TimeToEvidenceView | null;
  verdict: string | null;
  integrity: Integrity;
  errors: string[];
  /** Why each null metric is unavailable, keyed by the API field name (e.g. `win_rate`). */
  reasons: Record<string, string>;
}

/** Display view of one account from GET /api/v3/experiments (tolerates a malformed entry). */
export function accountView(raw: unknown): AccountView {
  const a = isObj(raw) ? raw : {};
  const usable = tradeStatsUsable(a);
  const started = hasStarted(a);
  const withheld = withheldReason(a);
  const fromApi = apiReasons(a.unavailable);
  const reasons: Record<string, string> = {};
  const fallback = (key: string, extra?: string): string =>
    fromApi[key] ?? (!started ? NOT_STARTED_REASON : extra ?? NO_REASON);
  /** An observed value: withheld (with its reason) unless the account has started and lists no errors. */
  const observed = (key: ObservedKey, value: unknown, extra?: string): number | null => {
    if (withheld !== null) {
      reasons[key] = withheld;
      return null;
    }
    const v = num(value);
    if (v === null) reasons[key] = fallback(key, extra);
    return v;
  };
  /** A value the backend itself reports as null when it is unknown. */
  const plain = (key: string, value: unknown): number | null => {
    const v = num(value);
    if (v === null) reasons[key] = fallback(key);
    return v;
  };

  const progress = observationProgress(a);
  if (progress.elapsed === null) reasons.days_elapsed = fallback('days_elapsed');
  const candlesExpected = observed('candles_expected', a.candles_expected);
  const coverageExtra = candlesExpected === 0 ? 'no execution candle has closed since the start yet' : undefined;
  const virtualBalance = num(a.virtual_balance_usdt);
  if (virtualBalance === null) reasons.virtual_balance_usdt = fromApi.virtual_balance_usdt ?? NO_REASON;
  const checkpoints = Array.isArray(a.checkpoints)
    ? a.checkpoints.map(checkpointView).filter((c): c is CheckpointView => c !== null)
    : null;

  return {
    id: str(a.experiment_id),
    label: str(a.label),
    version: str(a.version),
    evidence: accountEvidence(a),
    status: experimentStatus(a.status),
    validation: validationStatus(a.validation_status),
    started,
    startedAt: str(a.started_at),
    virtualBalance,
    configHash: str(a.config_hash),
    strategies: strategyViews(a.strategies),
    progress,
    statsUsable: usable,
    closedTrades: observed('closed_trades', a.closed_trades),
    wins: observed('wins', a.wins),
    losses: observed('losses', a.losses),
    winRate: observed('win_rate', a.win_rate),
    profitFactor: observed('profit_factor', a.profit_factor),
    expectancyUsdt: observed('expectancy_usdt', a.expectancy_usdt),
    realizedUsdt: observed('realized_usdt', a.realized_usdt),
    realizedReturn: observed('realized_return', a.realized_return),
    feesUsdt: observed('fees_usdt', a.fees_usdt),
    perTradeSharpe: observed('per_trade_sharpe', a.per_trade_sharpe),
    significance: significanceNote(a.statistically_meaningful),
    openPositions: Array.isArray(a.open_positions) ? (a.open_positions as ExperimentPosition[]) : null,
    recentTrades: Array.isArray(a.recent_trades) ? (a.recent_trades as ExperimentTrade[]) : null,
    totalEquity: observed('total_equity_usdt', a.total_equity_usdt ?? a.equity),
    tradableEquity: observed('tradable_equity_usdt', a.tradable_equity_usdt),
    availableUsdt: observed('available_usdt', a.available_usdt),
    reservedUsdt: observed('reserved_usdt', a.reserved_usdt),
    reservedNote: str(a.reserved_note),
    inPositionsUsdt: observed('in_positions_usdt', a.in_positions_usdt),
    netPnlUsdt: observed('net_pnl_usdt', a.net_pnl_usdt),
    netReturn: observed('net_return', a.net_return),
    unrealizedUsdt: observed('unrealized_usdt', a.unrealized_usdt),
    maxDrawdown: observed('max_drawdown', a.max_drawdown ?? a.max_drawdown_sampled, 'no equity samples yet'),
    dailySharpe: observed('daily_sharpe_annualized', a.daily_sharpe_annualized),
    exposureFraction: observed('exposure_fraction', a.exposure_fraction),
    decisionCoverage: observed('decision_coverage', a.decision_coverage, coverageExtra),
    candlesExpected,
    candlesEvaluated: observed('candles_evaluated', a.candles_evaluated),
    coverageBasis: str(a.coverage_basis),
    heartbeatAgeS: plain('heartbeat_age_s', a.heartbeat_age_s),
    downtimeHours: plain('downtime_hours', a.downtime_hours),
    uptimeFraction: plain('uptime_fraction', a.uptime_fraction),
    outages: Array.isArray(a.outages) ? (a.outages as ExperimentOutage[]) : null,
    halts: strings(a.halts),
    killSwitch: typeof a.kill_switch === 'boolean' ? a.kill_switch : null,
    processBlocks: strings(a.process_blocks),
    regime: regimeList(a.regime),
    executionQuality: usable ? executionQualityView(a.execution_quality) : null,
    nextCheckpoint: checkpointView(a.next_checkpoint),
    checkpoints,
    timeToEvidence: timeToEvidenceView(a.time_to_evidence),
    verdict: str(a.verdict),
    integrity: configIntegrity(a),
    errors: strings(a.errors) ?? [],
    reasons,
  };
}

/** Reason a metric of the account is unavailable (keyed by API field name), or null. */
export function reasonFor(a: { reasons: Record<string, string> }, key: string): string | null {
  return a.reasons[key] ?? null;
}

// ---------------------------------------------------------------- display values

export const UNAVAILABLE_TEXT = 'unavailable';

export interface DisplayValue {
  /** Formatted value, or "unavailable". Never "0" for a missing value. */
  text: string;
  unavailable: boolean;
  /** Why it is unavailable (from the API's `unavailable` map or the account state); null if shown. */
  reason: string | null;
}

/** Formatted metric, or "unavailable" plus its reason. Never computes or estimates a missing value. */
export function displayMetric(kind: MetricKind, value: unknown, reason?: string | null): DisplayValue {
  const s = formatMetric(kind, value);
  if (s === null) return { text: UNAVAILABLE_TEXT, unavailable: true, reason: reason ?? null };
  return { text: s, unavailable: false, reason: null };
}

export const DEFAULT_RESERVED_NOTE =
  'Held back by the bot for fees / rounding. Part of total equity, not a loss.';

export interface BalanceView {
  /** Virtual starting capital. */
  starting: DisplayValue;
  /** TOTAL equity, including the reserve. */
  total: DisplayValue;
  available: DisplayValue;
  reserved: DisplayValue;
  inPositions: DisplayValue;
  /** The API's `reserved_note`, or a fixed explanation that the reserve is not a loss. */
  reservedNote: string;
}

/**
 * Balance lines of an account, all from the API: total equity is shown as reported (it already
 * includes the reserve), and the reserve is shown separately with its note so it is not read as a loss.
 */
export function balanceView(a: AccountView): BalanceView {
  const money = (v: number | null, key: string): DisplayValue => displayMetric('money', v, reasonFor(a, key));
  return {
    starting: money(a.virtualBalance, 'virtual_balance_usdt'),
    total: money(a.totalEquity, 'total_equity_usdt'),
    available: money(a.availableUsdt, 'available_usdt'),
    reserved: money(a.reservedUsdt, 'reserved_usdt'),
    inPositions: money(a.inPositionsUsdt, 'in_positions_usdt'),
    reservedNote: a.reservedNote ?? DEFAULT_RESERVED_NOTE,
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
  'exchange_testnet',
  'real_money',
] as const;

const ROW_META_KEYS = new Set(['candidate', 'name']);

export interface EvidenceColumn {
  key: string;
  /**
   * Column header: the API's label; without one, the dashboard's category name for a known evidence
   * type (e.g. "Exchange testnet"), or the raw key.
   */
  label: string;
  fromApi: boolean;
}

function fallbackColumnLabel(key: string): string {
  const info = evidenceInfo(key);
  return info.kind === 'unknown' ? key : info.short;
}

/**
 * One column per evidence type, in the order of the API's `labels` map, headed by the API's own
 * label. An evidence cell found in the rows whose type is missing from `labels` is still shown
 * (headed by its category name or raw key) rather than silently dropped.
 */
export function evidenceColumns(labels: unknown, rows: unknown): EvidenceColumn[] {
  const cols: EvidenceColumn[] = [];
  const seen = new Set<string>();
  if (isObj(labels)) {
    for (const [key, v] of Object.entries(labels)) {
      if (ROW_META_KEYS.has(key)) continue;
      const label = str(v);
      cols.push({ key, label: label ?? fallbackColumnLabel(key), fromApi: label !== null });
      seen.add(key);
    }
  }
  if (Array.isArray(rows)) {
    for (const r of rows) {
      if (!isObj(r)) continue;
      for (const [key, v] of Object.entries(r)) {
        if (ROW_META_KEYS.has(key) || seen.has(key) || !isObj(v) || !('available' in v)) continue;
        cols.push({ key, label: fallbackColumnLabel(key), fromApi: false });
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
  | 'status'
  | 'validation'
  | 'yesno';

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
    case 'yesno':
      return v === true ? 'yes' : v === false ? 'no' : null;
    case 'text':
    case 'code':
    case 'time':
    case 'verdict':
    case 'status':
    case 'validation':
      return str(v);
  }
}

/**
 * Metrics shown in an available comparison cell, taken only from that cell's own object.
 * Returns null for an evidence type without a fixed layout (rendered generically).
 * `accountErrors` is the matching account's `errors` from /api/v3/experiments, if known.
 * A null value carries its reason in `title` (the cell's own `unavailable` map, or why it is withheld).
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
      const withheld = withheldReason({ started_at: d.started_at, status: d.status, errors: accountErrors });
      const why = apiReasons(d.unavailable);
      const obs = (label: string, kind: MetricKind, field: string): Metric =>
        withheld !== null
          ? { label, kind, value: null, title: withheld }
          : { label, kind, value: d[field], title: why[field] };
      return [
        { label: 'Account', kind: 'code', value: d.experiment_id },
        { label: 'Status', kind: 'status', value: d.status },
        { label: 'Validation', kind: 'validation', value: d.validation_status },
        { label: 'Started', kind: 'time', value: d.started_at, title: started ? undefined : NOT_STARTED_REASON },
        {
          label: 'Days elapsed',
          kind: 'days',
          value: started ? d.days_elapsed : null,
          title: started ? undefined : NOT_STARTED_REASON,
        },
        {
          label: 'Days to minimum',
          kind: 'days',
          value: started ? d.days_remaining_to_minimum : null,
          title: started ? undefined : NOT_STARTED_REASON,
        },
        obs('Closed trades', 'int', 'closed_trades'),
        obs('Win rate', 'pct', 'win_rate'),
        obs('Profit factor', 'num2', 'profit_factor'),
        obs('Net P&L', 'signedMoney', 'net_pnl_usdt'),
        obs('Net return', 'signedPct', 'net_return'),
        obs('Total equity', 'money', 'equity'),
        obs('Max drawdown', 'pct', 'max_drawdown'),
        { label: 'Downtime', kind: 'hours', value: d.downtime_hours, title: started ? why.downtime_hours : NOT_STARTED_REASON },
        { label: 'Verdict', kind: 'verdict', value: d.verdict },
      ];
    }
    case 'exchange_testnet':
      return [
        { label: 'All passed', kind: 'yesno', value: d.all_passed },
        { label: 'Finished', kind: 'time', value: d.finished_at },
        { label: 'Scope', kind: 'text', value: d.scope },
      ];
    default:
      return null;
  }
}
