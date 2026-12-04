/**
 * Typed, READ-ONLY client for the TradeMind monitoring API (docs/API_CONTRACT.md: the v1 table and the
 * "V2 endpoints" section; V3 research-experiment endpoints in backend/trademind/api/v3.py).
 *
 * Only GET requests exist here, by design. The backend exposes no write endpoints, and this
 * dashboard must never place/cancel orders, change risk limits, toggle live mode or touch the
 * kill switch. Those actions exist only as local CLI commands (`make kill`, `make status`, ...).
 *
 * All URLs are relative (`/api/...`): in dev Vite proxies them to 127.0.0.1:8090; in production
 * the backend serves this app from the same origin.
 */

export const REQUEST_TIMEOUT_MS = 10_000;

// ------------------------------------------------------------------ contract types

/** The contract promises "paper" | "live". Kept as string at the edge so an unexpected value is
 * reported as "unknown" by the UI instead of being trusted. */
export type ModeValue = 'paper' | 'live' | (string & {});

export interface WithMode {
  mode: ModeValue;
}

export interface ListResponse<T> extends WithMode {
  items: T[];
}

/** GET /api/health (no auth) */
export interface HealthBasic extends WithMode {
  status: string;
}

/** GET /api/overview. Money values are in the stake currency (USDT). */
export interface Overview extends WithMode {
  generated_at: string | null;
  equity: number | null;
  starting_balance: number | null;
  net_pnl: number | null;
  realized_pnl: number | null;
  unrealized_pnl: number | null;
  fees_paid: number | null;
  /** Fraction below the high-water mark, e.g. 0.05 = 5 %. */
  drawdown: number | null;
  hwm: number | null;
  day_start_equity: number | null;
  daily_pnl: number | null;
  open_trades: number | null;
  closed_trades: number | null;
  sources: { freqtrade_api: boolean; risk_db: boolean } | null;
  errors: string[] | null;
}

export interface Heartbeat {
  ts: string | null;
  age_seconds: number | null;
  open_trades: number | null;
  last_candle: Record<string, string | null> | null;
}

/** Contents of the kill-switch file; present (non-null) means ENGAGED. */
export interface KillSwitch {
  engaged?: boolean;
  reason?: string | null;
  operator?: string | null;
  engaged_at?: string | null;
  [key: string]: unknown;
}

export interface Halt {
  message: string | null;
  since: string | null;
  severity: string | null;
  requires_human: boolean | null;
}

/** GET /api/health/detail */
export interface HealthDetail extends WithMode {
  heartbeat: Heartbeat | null;
  freqtrade: { reachable: boolean; state: string | null; version: string | null } | null;
  risk_db: boolean | null;
  kill_switch: KillSwitch | null;
  halts: Record<string, Halt> | null;
  cooldown_until: string | null;
  reconciled_at: string | null;
}

/** The risk config as reported by the backend (fractions, not percentages). */
export interface RiskLimits {
  mode?: string | null;
  risk_per_trade_frac?: number | null;
  max_open_risk_frac?: number | null;
  daily_loss_limit_frac?: number | null;
  max_drawdown_frac?: number | null;
  max_open_trades?: number | null;
  consecutive_loss_limit?: number | null;
  cooldown_minutes?: number | null;
  max_model_age_hours?: number | null;
  [key: string]: unknown;
}

/** GET /api/risk */
export interface RiskStatus extends WithMode {
  kill_switch: KillSwitch | null;
  halts: Record<string, Halt> | null;
  cooldown_until: string | null;
  reconciled_at: string | null;
  hwm: number | null;
  day: string | null;
  day_start_equity: number | null;
  limits: RiskLimits | null;
}

/** GET /api/trades item (newest first) */
export interface Trade {
  trade_id: number;
  pair: string;
  is_open: boolean;
  open_date: string | null;
  close_date: string | null;
  open_rate: number | null;
  close_rate: number | null;
  amount: number | null;
  stake_amount: number | null;
  profit_abs: number | null;
  profit_ratio: number | null;
  fees_abs: number | null;
  exit_reason: string | null;
  enter_tag: string | null;
}

/** GET /api/signals item (newest first). `do_predict`/`signal` may arrive as SQLite integers. */
export interface Signal {
  pair: string;
  candle_ts: string;
  prediction: number | null;
  threshold: number | null;
  do_predict: number | null;
  signal: boolean | number | null;
  model_ts: string | null;
  recorded_at: string | null;
  details: Record<string, unknown> | null;
}

/** GET /api/decisions item (newest first). `approved` may arrive as 0/1. */
export interface Decision {
  id: number;
  ts: string;
  pair: string;
  stage: string;
  approved: boolean | number;
  reasons: string[] | null;
  details: Record<string, unknown> | null;
}

export type Severity = 'info' | 'warning' | 'critical';

/** GET /api/events item (newest first) */
export interface EventItem {
  id: number;
  ts: string;
  severity: Severity | (string & {});
  kind: string;
  message: string;
  details: Record<string, unknown> | null;
}

/** GET /api/equity item (oldest first) */
export interface EquityPoint {
  ts: string;
  equity: number | null;
  realized: number | null;
  unrealized: number | null;
  fees: number | null;
  hwm: number | null;
  drawdown: number | null;
}

export interface ModelPairStatus {
  /** FreqAI trained timestamp (unix seconds) of the approved model, or null if none approved. */
  approved_trained_ts: number | string | null;
  approved_at: string | null;
  age_hours: number | null;
  last_rejection_at: string | null;
  last_rejection_reasons: string[] | string | null;
  metrics: Record<string, unknown> | null;
}

/** GET /api/model */
export interface ModelStatus extends WithMode {
  pairs: Record<string, ModelPairStatus> | null;
  /** Registry records, newest first. Free-form; at least ts/pair/decision are expected. */
  history: Array<Record<string, unknown>> | null;
}

// ------------------------------------------------------------------ V2 contract types

/**
 * Evidence class of performance numbers. The contract promises "paper" | "live" for account
 * performance; /api/v2/models reports "backtest+paper". Kept open so an unexpected value is shown
 * as "evidence unknown" instead of being trusted.
 */
export type EvidenceValue = 'paper' | 'live' | (string & {});

/** Closed-trade statistics (USDT; `win_rate` is a fraction). */
export interface PerfStats {
  trades: number | null;
  win_rate: number | null;
  profit_factor: number | null;
  avg_win: number | null;
  avg_loss: number | null;
  expectancy: number | null;
  net: number | null;
  fees: number | null;
}

/** GET /api/v2/performance */
export interface PerformanceV2 extends WithMode {
  evidence: EvidenceValue | null;
  overall: PerfStats | null;
  periods: { daily?: PerfStats | null; weekly?: PerfStats | null; monthly?: PerfStats | null } | null;
  by_strategy: Record<string, PerfStats | null> | null;
  by_pair: Record<string, PerfStats | null> | null;
  /** Oldest first. */
  equity: Array<{ ts: string | null; equity: number | null }> | null;
  /** Oldest first; fraction below the high-water mark. */
  drawdown: Array<{ ts: string | null; drawdown: number | null }> | null;
  errors: string[] | null;
}

export type DecisionAction = 'BUY' | 'SELL' | 'HOLD' | 'SUSPEND' | (string & {});

/** GET /api/v2/scanner item: the latest decision per pair. */
export interface ScannerItem {
  pair: string;
  candle_ts: string | null;
  recorded_at: string | null;
  decision: DecisionAction | null;
  regime: string | null;
  strategy: string | null;
  reasons: string[] | null;
  shadow_entries: string[] | null;
  prediction: number | null;
  prediction_uncertainty: number | null;
  last_close: number | null;
}

export interface ScannerV2 extends ListResponse<ScannerItem> {
  errors: string[] | null;
}

export interface PendingOrder {
  side: string | null;
  type: string | null;
  status: string | null;
  amount: number | null;
  filled: number | null;
  price: number | null;
}

/** GET /api/v2/positions item: an open position. */
export interface PositionV2 {
  trade_id: number | null;
  pair: string | null;
  strategy: string | null;
  open_date: string | null;
  open_rate: number | null;
  amount: number | null;
  stake_amount: number | null;
  current_rate: number | null;
  unrealized_pnl: number | null;
  stop_loss: number | null;
  take_profit: number | null;
  fees: number | null;
  pending_orders: PendingOrder[] | null;
}

export interface PositionsV2 extends ListResponse<PositionV2> {
  evidence: EvidenceValue | null;
  errors: string[] | null;
}

/** GET /api/v2/risk. All values are fractions; utilisation = value / limit. */
export interface RiskV2 extends WithMode {
  /** True when the kill-switch file is present. */
  kill_switch: boolean | null;
  halts: Record<string, Halt> | null;
  cooldown_until: string | null;
  daily_loss: number | null;
  daily_loss_utilisation: number | null;
  drawdown: number | null;
  drawdown_utilisation: number | null;
  exposure: number | null;
  open_risk: number | null;
  open_risk_utilisation: number | null;
  consecutive_losses: number | null;
  consecutive_loss_limit: number | null;
  limits: RiskLimits | null;
  errors: string[] | null;
}

/** Registry entry from config/approved_strategies.json. */
export interface StrategyEntry {
  id?: unknown;
  family?: unknown;
  tf?: unknown;
  params?: unknown;
  /** "paper" = may open paper trades; "shadow" = evaluated and logged only. */
  mode?: unknown;
  allowed_regimes?: unknown;
  [key: string]: unknown;
}

/** GET /api/v2/models */
export interface ModelsV2 extends WithMode {
  strategies: StrategyEntry[] | null;
  strategy_status: Record<string, unknown> | null;
  research_overall: string | null;
  research_generated_at: string | null;
  /** FreqAI registry records, newest first. */
  freqai_candidates: Array<Record<string, unknown>> | null;
  promoted: number | null;
  rejected: number | null;
  last_training: string | null;
  next_scheduled: Record<string, unknown> | null;
  evidence: EvidenceValue | null;
}

export interface RecentError {
  ts: string | null;
  severity: string | null;
  kind: string | null;
  message: string | null;
}

/** GET /api/v2/system */
export interface SystemV2 extends WithMode {
  workers: {
    paper_bot?: { heartbeat: string | null; age_seconds: number | null } | null;
    scheduler?: { heartbeat: string | null; last_runs: Record<string, unknown> | null } | null;
  } | null;
  exchange_connectivity: { freqtrade_api?: boolean | null } | null;
  /** Keyed "PAIR TF", e.g. "BTC/USDT 5m". */
  data_freshness: Record<string, { last: string | null; stale_hours: number | null } | null> | null;
  data_manifest_generated_at: string | null;
  database: { risk_db?: boolean | null } | null;
  last_reconciliation: string | null;
  recent_errors: RecentError[] | null;
  docker: string | null;
  errors: string[] | null;
}

/** reports/paper_evidence.json as produced by `make paper-report`. */
export interface PaperEvidence {
  generated_at?: unknown;
  first_sample?: unknown;
  last_sample?: unknown;
  span_days?: unknown;
  continuous_days?: unknown;
  outages_over_1h?: unknown;
  equity_first?: unknown;
  equity_last?: unknown;
  max_drawdown_sampled?: unknown;
  critical_events?: unknown;
  unresolved_incidents?: unknown;
  note?: unknown;
  [key: string]: unknown;
}

/** GET /api/v2/deployment */
export interface DeploymentV2 extends WithMode {
  research: Record<string, unknown> | null;
  verdicts: Record<string, unknown> | null;
  backtesting: Record<string, unknown> | null;
  stress_testing: Record<string, unknown> | null;
  security: Record<string, unknown> | null;
  paper: PaperEvidence | null;
  live_eligibility: string | null;
  live_configured: boolean | null;
  outstanding: unknown[] | null;
  evidence_labels: Record<string, unknown> | null;
}

/** One paper period summary (reports/paper/summaries/*.json). */
export interface PeriodSummary {
  period?: unknown;
  start?: unknown;
  end?: unknown;
  starting_balance?: unknown;
  ending_balance?: unknown;
  realized?: unknown;
  unrealized?: unknown;
  fees?: unknown;
  trades?: unknown;
  wins?: unknown;
  losses?: unknown;
  win_rate?: unknown;
  profit_factor?: unknown;
  max_drawdown?: unknown;
  strategies?: unknown;
  risk_status?: unknown;
  [key: string]: unknown;
}

/** GET /api/v2/reports (newest first). An unreadable summary file arrives as null. */
export interface ReportsV2 extends ListResponse<PeriodSummary | null> {
  evidence: EvidenceValue | null;
}

// ------------------------------------------------------------------ V3 contract types (research experiments)

/** Strategy entry of an experiment account's frozen manifest. */
export interface ExperimentStrategy {
  id?: unknown;
  family?: unknown;
  tf?: unknown;
  params?: unknown;
  allowed_regimes?: unknown;
  [key: string]: unknown;
}

export interface ExperimentPosition {
  pair: string | null;
  enter_tag: string | null;
  open_date: string | null;
  open_rate: number | null;
  stake_amount: number | null;
}

/** A closed trade of an experiment account; `close_profit` is a fraction. */
export interface ExperimentTrade {
  pair: string | null;
  enter_tag: string | null;
  exit_reason: string | null;
  open_date: string | null;
  close_date: string | null;
  close_profit: number | null;
  close_profit_abs: number | null;
}

export interface ExperimentOutage {
  from: string | null;
  to: string | null;
  hours: number | null;
}

export type ExperimentStatusValue = 'running' | 'stale' | 'halted' | 'not_started' | (string & {});

/**
 * Financial validation status from the pre-registered prospective protocol (config/prospective_v4.json).
 * None of these means "approved": a forward PASS is still experimental paper evidence only.
 */
export type ValidationStatusValue =
  | 'NOT_STARTED'
  | 'COLLECTING'
  | 'FUTILITY'
  | 'READY_FOR_CONFIRMATORY_TEST'
  | 'CONFIRMATORY_TEST_DONE'
  | (string & {});

/** A dated (`due` ISO time) or trade-count (`due` text such as "at 30 closed trades (0/30)") checkpoint. */
export interface ExperimentCheckpoint {
  id?: string | null;
  due?: string | null;
  kind?: string | null;
  reached?: boolean | null;
}

/** Simulated-fill quality (Freqtrade dry run): fill vs requested price in basis points, positive = adverse. */
export interface ExecutionQuality {
  basis?: string | null;
  entries_measured?: number | null;
  entry_slippage_bp_mean?: number | null;
  exits_measured?: number | null;
  exit_slippage_bp_mean?: number | null;
  exit_reasons?: Record<string, number> | null;
}

/**
 * ESTIMATE of how long until enough closed trades exist, from the historical trade frequency
 * (reports/research_v4/time_to_evidence.json). Not a result; absent when no estimate exists.
 */
export interface TimeToEvidence {
  expected_trades_per_month?: number | null;
  months_to_30_trades?: number | null;
  months_to_200_trades?: number | null;
  assumption?: string | null;
  [key: string]: unknown;
}

/**
 * One V3 forward experiment account (separate Freqtrade dry-run bot, 100 USDT virtual).
 * Fractions: win_rate, realized_return, net_return, max_drawdown*, uptime_fraction, exposure_fraction,
 * decision_coverage. Money in USDT. Fields marked optional were added later and may be absent.
 */
export interface ExperimentAccount {
  experiment_id: string | null;
  /** Version suffix of the experiment id, e.g. "v1". */
  version?: string | null;
  /** Human strategy name, e.g. "V2 breakout 1h (C_breakout n55, volume z 1.5, 2xATR stop)". */
  label?: string | null;
  evidence: EvidenceValue | null;
  /** Always true for experiment accounts (dry-run bot, simulated fills). */
  simulated?: boolean | null;
  counts_as_production_validation: boolean | null;
  status: ExperimentStatusValue | null;
  strategies: ExperimentStrategy[] | null;
  virtual_balance_usdt: number | null;
  started_at: string | null;
  config_hash: string | null;
  config_intact: boolean | null;
  code_changed_since_start: boolean | null;
  days_elapsed: number | null;
  days_remaining_to_minimum: number | null;
  closed_trades: number | null;
  wins: number | null;
  losses: number | null;
  win_rate: number | null;
  profit_factor: number | null;
  expectancy_usdt: number | null;
  mean_trade_return: number | null;
  trade_return_sd: number | null;
  realized_usdt: number | null;
  realized_return: number | null;
  max_drawdown_realized: number | null;
  fees_usdt: number | null;
  statistically_meaningful: boolean | null;
  open_positions: ExperimentPosition[] | null;
  recent_trades: ExperimentTrade[] | null;
  equity: number | null;
  unrealized_usdt: number | null;
  max_drawdown_sampled: number | null;
  heartbeat_age_s: number | null;
  halts: string[] | null;
  kill_switch: boolean | null;
  process_blocks: string[] | null;
  downtime_hours: number | null;
  uptime_fraction: number | null;
  outages: ExperimentOutage[] | null;
  verdict: string | null;
  errors: string[] | null;

  // ---- added with the prospective protocol (optional: older responses lack them)
  /** Starting capital is `virtual_balance_usdt`; TOTAL equity (incl. the reserve) is `total_equity_usdt` (= `equity`). */
  total_equity_usdt?: number | null;
  /** Risk-engine basis: total equity minus the reserve. */
  tradable_equity_usdt?: number | null;
  available_usdt?: number | null;
  /** Held back by Freqtrade (tradable_balance_ratio) for fees / rounding; part of equity, not a loss. */
  reserved_usdt?: number | null;
  reserved_note?: string | null;
  in_positions_usdt?: number | null;
  /** realized + unrealized. */
  net_pnl_usdt?: number | null;
  /** net_pnl_usdt / virtual_balance_usdt. */
  net_return?: number | null;
  fees_closed_usdt?: number | null;
  /** Max drawdown of sampled TOTAL equity. */
  max_drawdown?: number | null;
  per_trade_sharpe?: number | null;
  daily_sharpe_annualized?: number | null;
  exposure_fraction?: number | null;
  /** Share of closed execution candles since start that the bot evaluated (0..1). */
  decision_coverage?: number | null;
  candles_expected?: number | null;
  candles_evaluated?: number | null;
  coverage_basis?: string | null;
  /** Latest regime per pair. */
  regime?: Record<string, string | null> | null;
  execution_quality?: ExecutionQuality | null;
  checkpoints?: ExperimentCheckpoint[] | null;
  next_checkpoint?: ExperimentCheckpoint | null;
  validation_status?: ValidationStatusValue | null;
  /** Metric key -> why it is null (e.g. "needs >= 10 closed trades (has 0)"). */
  unavailable?: Record<string, string> | null;
  time_to_evidence?: TimeToEvidence | null;
  timeframes?: string[] | null;
  code_fingerprint?: string | null;
}

/** GET /api/v3/experiments */
export interface ExperimentsV3 extends WithMode {
  generated_at: string | null;
  evidence: EvidenceValue | null;
  note: string | null;
  /** Path of the pre-registered prospective protocol, e.g. "config/prospective_v4.json". */
  protocol?: string | null;
  /** Evidence type key -> human-readable label (same map as /api/v3/comparison). */
  labels?: Record<string, unknown> | null;
  experiments: ExperimentAccount[] | null;
}

/**
 * One evidence cell of the comparison: `available: false` carries a `reason` (and sometimes a
 * `status`); `available: true` carries that evidence type's own metrics.
 */
export interface EvidenceCellValue {
  available?: unknown;
  reason?: unknown;
  status?: unknown;
  [key: string]: unknown;
}

/**
 * `exchange_testnet` cell: exchange execution checks with test funds (not strategy performance).
 * Unavailable: `{available: false, reason}`; available: `{available: true, all_passed, finished_at, scope}`.
 */
export interface ExchangeTestnetCell extends EvidenceCellValue {
  all_passed?: boolean | null;
  finished_at?: string | null;
  scope?: string | null;
}

/**
 * One candidate row; every key other than candidate / name is an evidence type (see `labels`):
 * historical_backtest, locked_holdout, experimental_shadow, experimental_paper,
 * approved_prospective_paper, exchange_testnet, real_money.
 */
export interface ComparisonRow {
  candidate?: unknown;
  name?: unknown;
  [evidenceKey: string]: unknown;
}

/** GET /api/v3/comparison */
export interface ComparisonV3 extends WithMode {
  note: string | null;
  /** Evidence type key -> human-readable column header. */
  labels: Record<string, unknown> | null;
  rows: ComparisonRow[] | null;
}

// ------------------------------------------------------------------ errors

/** 401 from the API: the token is missing or wrong. */
export class UnauthorizedError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'UnauthorizedError';
  }
}

export class ApiError extends Error {
  readonly status: number | null;
  constructor(message: string, status: number | null = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export const RATE_LIMITED_MESSAGE = 'Rate limited by the API (HTTP 429) – retrying at the next poll';

export function describeError(e: unknown): string {
  if (e instanceof UnauthorizedError) return `Unauthorized (401): ${e.message}`;
  if (e instanceof ApiError && e.status === 429) return RATE_LIMITED_MESSAGE;
  if (e instanceof ApiError) return e.message;
  if (e instanceof Error) return e.message || e.name;
  return String(e);
}

function detailOf(body: unknown): string | null {
  if (typeof body !== 'object' || body === null) return null;
  const detail = (body as { detail?: unknown }).detail;
  if (detail === undefined || detail === null) return null;
  const s = typeof detail === 'string' ? detail : JSON.stringify(detail);
  return s.length > 300 ? `${s.slice(0, 300)}…` : s;
}

// ------------------------------------------------------------------ transport

async function getJson(path: string, token: string | null, signal?: AbortSignal): Promise<unknown> {
  const ctrl = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    ctrl.abort();
  }, REQUEST_TIMEOUT_MS);
  const forwardAbort = (): void => ctrl.abort();
  if (signal) {
    if (signal.aborted) ctrl.abort();
    else signal.addEventListener('abort', forwardAbort, { once: true });
  }

  const headers: Record<string, string> = { Accept: 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;

  try {
    let res: Response;
    let text: string;
    try {
      res = await fetch(path, {
        method: 'GET',
        headers,
        signal: ctrl.signal,
        cache: 'no-store',
        credentials: 'omit',
      });
      text = await res.text();
    } catch (e) {
      if (signal?.aborted) throw e; // cancelled by the caller (logout / unmount)
      if (timedOut) throw new ApiError(`Request timed out after ${REQUEST_TIMEOUT_MS / 1000} s`);
      throw new ApiError('Backend API unreachable (network error)');
    }

    let body: unknown = null;
    let parsed = false;
    try {
      body = JSON.parse(text);
      parsed = true;
    } catch {
      parsed = false;
    }

    if (res.status === 401) throw new UnauthorizedError(detailOf(body) ?? 'token rejected');
    if (!res.ok) {
      const detail = detailOf(body);
      throw new ApiError(
        `HTTP ${res.status}${detail ? `: ${detail}` : res.statusText ? ` ${res.statusText}` : ''}`,
        res.status,
      );
    }
    if (!parsed) throw new ApiError('Response was not valid JSON', res.status);
    return body;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', forwardAbort);
  }
}

function asObject(v: unknown, path: string): Record<string, unknown> {
  if (typeof v !== 'object' || v === null || Array.isArray(v)) {
    throw new ApiError(`Unexpected response from ${path}: expected a JSON object`);
  }
  return v as Record<string, unknown>;
}

async function getObject<T>(path: string, token: string | null, signal?: AbortSignal): Promise<T> {
  return asObject(await getJson(path, token, signal), path) as T;
}

async function getList<T>(path: string, token: string, signal?: AbortSignal): Promise<ListResponse<T>> {
  const obj = asObject(await getJson(path, token, signal), path);
  if (!Array.isArray(obj.items)) {
    throw new ApiError(`Unexpected response from ${path}: missing "items" list`);
  }
  return obj as unknown as ListResponse<T>;
}

// ------------------------------------------------------------------ endpoints (GET only)

export const api = {
  /** No auth required. */
  health: (signal?: AbortSignal) => getObject<HealthBasic>('/api/health', null, signal),
  overview: (token: string, signal?: AbortSignal) => getObject<Overview>('/api/overview', token, signal),
  healthDetail: (token: string, signal?: AbortSignal) =>
    getObject<HealthDetail>('/api/health/detail', token, signal),
  risk: (token: string, signal?: AbortSignal) => getObject<RiskStatus>('/api/risk', token, signal),
  model: (token: string, signal?: AbortSignal) => getObject<ModelStatus>('/api/model', token, signal),
  trades: (token: string, limit: number, signal?: AbortSignal) =>
    getList<Trade>(`/api/trades?limit=${limit}`, token, signal),
  signals: (token: string, limit: number, signal?: AbortSignal) =>
    getList<Signal>(`/api/signals?limit=${limit}`, token, signal),
  decisions: (token: string, limit: number, signal?: AbortSignal) =>
    getList<Decision>(`/api/decisions?limit=${limit}`, token, signal),
  events: (token: string, limit: number, signal?: AbortSignal) =>
    getList<EventItem>(`/api/events?limit=${limit}`, token, signal),
  equity: (token: string, limit: number, signal?: AbortSignal) =>
    getList<EquityPoint>(`/api/equity?limit=${limit}`, token, signal),
  logs: (token: string, lines: number, signal?: AbortSignal) =>
    getList<string>(`/api/logs?lines=${lines}`, token, signal),

  // V2 (dashboard control centre)
  performanceV2: (token: string, signal?: AbortSignal) =>
    getObject<PerformanceV2>('/api/v2/performance', token, signal),
  scannerV2: (token: string, signal?: AbortSignal) =>
    getList<ScannerItem>('/api/v2/scanner', token, signal) as Promise<ScannerV2>,
  positionsV2: (token: string, signal?: AbortSignal) =>
    getList<PositionV2>('/api/v2/positions', token, signal) as Promise<PositionsV2>,
  riskV2: (token: string, signal?: AbortSignal) => getObject<RiskV2>('/api/v2/risk', token, signal),
  modelsV2: (token: string, signal?: AbortSignal) => getObject<ModelsV2>('/api/v2/models', token, signal),
  systemV2: (token: string, signal?: AbortSignal) => getObject<SystemV2>('/api/v2/system', token, signal),
  deploymentV2: (token: string, signal?: AbortSignal) =>
    getObject<DeploymentV2>('/api/v2/deployment', token, signal),
  reportsV2: (token: string, limit: number, signal?: AbortSignal) =>
    getList<PeriodSummary | null>(`/api/v2/reports?limit=${limit}`, token, signal) as Promise<ReportsV2>,

  // V3 (research experiments; evidence "experimental paper", never production validation)
  experimentsV3: (token: string, signal?: AbortSignal) =>
    getObject<ExperimentsV3>('/api/v3/experiments', token, signal),
  comparisonV3: (token: string, signal?: AbortSignal) => getObject<ComparisonV3>('/api/v3/comparison', token, signal),
} as const;

/** HTTP status of a failed request, if there was a response at all. */
export function errorStatus(e: unknown): number | null {
  if (e instanceof UnauthorizedError) return 401;
  if (e instanceof ApiError) return e.status;
  return null;
}
