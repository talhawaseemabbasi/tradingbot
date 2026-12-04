import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  api,
  describeError,
  errorStatus,
  REQUEST_TIMEOUT_MS,
  UnauthorizedError,
  type ComparisonV3,
  type Decision,
  type DeploymentV2,
  type EventItem,
  type ExperimentsV3,
  type HealthBasic,
  type ListResponse,
  type ModelStatus,
  type ModelsV2,
  type Overview,
  type PerformanceV2,
  type PositionsV2,
  type ReportsV2,
  type RiskV2,
  type ScannerV2,
  type SystemV2,
  type Trade,
} from './api';
import { resolveMode, type ModeResolution } from './format';
import { DATA_KEYS, type DataKey } from './routing';

export const POLL_MS = 15_000;

/**
 * Data older than this (two missed polls plus the request timeout) is treated as stale even
 * without an error, e.g. data cached from an earlier visit to a page, until it is refreshed.
 */
export const STALE_AFTER_MS = 2 * POLL_MS + REQUEST_TIMEOUT_MS;

/** True when the slot holds data from a recent successful fetch with no error since. */
export function isFresh(slot: Slot<unknown>, nowMs: number): boolean {
  return (
    slot.data !== null && slot.error === null && slot.okAt !== null && nowMs - slot.okAt.getTime() <= STALE_AFTER_MS
  );
}

/**
 * One endpoint's state. On a failed refresh the last good `data` is kept but `error` is set,
 * so panels can show it as explicitly stale (with `okAt`) rather than blanking or pretending.
 * `status` is the HTTP status of the failure (429 = rate limited), or null.
 */
export interface Slot<T> {
  data: T | null;
  error: string | null;
  status: number | null;
  okAt: Date | null;
}

export interface DashboardData {
  health: HealthBasic;
  overview: Overview;
  trades: ListResponse<Trade>;
  decisions: ListResponse<Decision>;
  events: ListResponse<EventItem>;
  model: ModelStatus;
  logs: ListResponse<string>;
  performance: PerformanceV2;
  scanner: ScannerV2;
  positions: PositionsV2;
  riskV2: RiskV2;
  models: ModelsV2;
  system: SystemV2;
  deployment: DeploymentV2;
  reports: ReportsV2;
  experiments: ExperimentsV3;
  comparison: ComparisonV3;
}

export type DashboardState = { [K in DataKey]: Slot<DashboardData[K]> };

type Fetchers = { [K in DataKey]: (token: string, signal: AbortSignal) => Promise<DashboardData[K]> };

const FETCHERS: Fetchers = {
  health: (_t, s) => api.health(s),
  overview: (t, s) => api.overview(t, s),
  trades: (t, s) => api.trades(t, 100, s),
  decisions: (t, s) => api.decisions(t, 100, s),
  events: (t, s) => api.events(t, 100, s),
  model: (t, s) => api.model(t, s),
  logs: (t, s) => api.logs(t, 200, s),
  performance: (t, s) => api.performanceV2(t, s),
  scanner: (t, s) => api.scannerV2(t, s),
  positions: (t, s) => api.positionsV2(t, s),
  riskV2: (t, s) => api.riskV2(t, s),
  models: (t, s) => api.modelsV2(t, s),
  system: (t, s) => api.systemV2(t, s),
  deployment: (t, s) => api.deploymentV2(t, s),
  reports: (t, s) => api.reportsV2(t, 30, s),
  experiments: (t, s) => api.experimentsV3(t, s),
  comparison: (t, s) => api.comparisonV3(t, s),
};

function emptyState(): DashboardState {
  const s: Partial<Record<DataKey, Slot<unknown>>> = {};
  for (const k of DATA_KEYS) s[k] = { data: null, error: null, status: null, okAt: null };
  return s as DashboardState;
}

function modeOf(data: unknown): unknown {
  return typeof data === 'object' && data !== null ? (data as { mode?: unknown }).mode : undefined;
}

export interface Dashboard {
  state: DashboardState;
  /** Resolved from the `mode` field of the endpoints polled for the active page only. */
  mode: ModeResolution;
  lastRefresh: Date | null;
  refreshing: boolean;
  /** Active endpoints whose last request failed. */
  failing: number;
  /** Active endpoints answering 429. */
  rateLimited: number;
  refresh: () => void;
}

/**
 * Polls the given endpoints every 15 s (plus on demand). Changing `keys` (page switch) aborts the
 * in-flight round and immediately fetches the new set. Endpoints are independent: one failing
 * does not affect the others. Any 401 stops polling and calls `onUnauthorized`. Data fetched for
 * other pages stays cached (with its timestamp) but is not refreshed until that page is shown.
 */
export function useDashboard(
  token: string | null,
  keys: readonly DataKey[],
  onUnauthorized: (detail: string) => void,
): Dashboard {
  const [state, setState] = useState<DashboardState>(emptyState);
  const [lastRefresh, setLastRefresh] = useState<Date | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const inFlight = useRef<AbortController | null>(null);
  const onUnauthorizedRef = useRef(onUnauthorized);

  // Stable identity for the key set so a new array with the same keys does not restart polling.
  const keySig = keys.join(',');
  const activeKeys = useMemo(() => (keySig ? (keySig.split(',') as DataKey[]) : []), [keySig]);

  useEffect(() => {
    onUnauthorizedRef.current = onUnauthorized;
  }, [onUnauthorized]);

  const refresh = useCallback(async (): Promise<void> => {
    if (!token || inFlight.current) return; // never overlap requests
    const ctrl = new AbortController();
    inFlight.current = ctrl;
    setRefreshing(true);

    const results = await Promise.allSettled(activeKeys.map((k) => FETCHERS[k](token, ctrl.signal)));
    if (ctrl.signal.aborted) return; // logged out / page switched / unmounted meanwhile
    inFlight.current = null;
    setRefreshing(false);

    const unauthorized = results.find(
      (r): r is PromiseRejectedResult => r.status === 'rejected' && r.reason instanceof UnauthorizedError,
    );
    if (unauthorized) {
      onUnauthorizedRef.current((unauthorized.reason as UnauthorizedError).message);
      return;
    }

    const now = new Date();
    setState((prev) => {
      const next: Record<DataKey, Slot<unknown>> = { ...prev };
      activeKeys.forEach((k, i) => {
        const r = results[i];
        if (!r) return;
        const old: Slot<unknown> = prev[k];
        next[k] =
          r.status === 'fulfilled'
            ? { data: r.value, error: null, status: null, okAt: now }
            : { data: old.data, error: describeError(r.reason), status: errorStatus(r.reason), okAt: old.okAt };
      });
      return next as DashboardState;
    });
    setLastRefresh(now);
  }, [token, activeKeys]);

  useEffect(() => {
    if (!token) {
      setState(emptyState());
      setLastRefresh(null);
      return undefined;
    }
    void refresh();
    const id = window.setInterval(() => void refresh(), POLL_MS);
    return () => {
      window.clearInterval(id);
      inFlight.current?.abort();
      inFlight.current = null;
      setRefreshing(false);
    };
  }, [token, refresh]);

  const mode = useMemo<ModeResolution>(() => {
    const slots: Slot<unknown>[] = activeKeys.map((k) => state[k]);
    const nowMs = Date.now();
    const fresh = slots.filter((s) => isFresh(s, nowMs)).map((s) => modeOf(s.data));
    if (fresh.length > 0) return resolveMode(fresh);
    const stale = slots.filter((s) => s.data !== null).map((s) => modeOf(s.data));
    if (stale.length > 0) {
      const last = resolveMode(stale);
      const lastKnown = last.kind === 'paper' || last.kind === 'live' ? last.kind : null;
      return {
        kind: 'unknown',
        reason: `no endpoint is currently responding${lastKnown ? ` (last reported: ${lastKnown.toUpperCase()})` : ''}`,
        lastKnown,
      };
    }
    return {
      kind: 'unknown',
      reason: lastRefresh ? 'no endpoint returned data' : 'waiting for the first API response',
    };
  }, [state, activeKeys, lastRefresh]);

  const failing = activeKeys.filter((k) => state[k].error !== null).length;
  const rateLimited = activeKeys.filter((k) => state[k].status === 429).length;

  const manualRefresh = useCallback(() => void refresh(), [refresh]);

  return { state, mode, lastRefresh, refreshing, failing, rateLimited, refresh: manualRefresh };
}
