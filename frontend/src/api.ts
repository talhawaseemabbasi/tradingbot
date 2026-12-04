/**
 * Typed, READ-ONLY client for the TradeMind monitoring API (docs/API_CONTRACT.md, v1).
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

export function describeError(e: unknown): string {
  if (e instanceof UnauthorizedError) return `Unauthorized (401): ${e.message}`;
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
} as const;
