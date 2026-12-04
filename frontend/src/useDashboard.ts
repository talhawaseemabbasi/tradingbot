import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  api,
  describeError,
  UnauthorizedError,
  type Decision,
  type EquityPoint,
  type EventItem,
  type HealthDetail,
  type ListResponse,
  type ModelStatus,
  type Overview,
  type RiskStatus,
  type Signal,
  type Trade,
} from './api';
import { resolveMode, type ModeResolution } from './format';

export const POLL_MS = 15_000;

/**
 * One endpoint's state. On a failed refresh the last good `data` is kept but `error` is set,
 * so panels can show it as explicitly stale (with `okAt`) rather than blanking or pretending.
 */
export interface Slot<T> {
  data: T | null;
  error: string | null;
  okAt: Date | null;
}

export interface DashboardData {
  overview: Overview;
  healthDetail: HealthDetail;
  risk: RiskStatus;
  model: ModelStatus;
  trades: ListResponse<Trade>;
  signals: ListResponse<Signal>;
  decisions: ListResponse<Decision>;
  events: ListResponse<EventItem>;
  equity: ListResponse<EquityPoint>;
  logs: ListResponse<string>;
}

export type DashboardKey = keyof DashboardData;
export type DashboardState = { [K in DashboardKey]: Slot<DashboardData[K]> };

type Fetchers = { [K in DashboardKey]: (token: string, signal: AbortSignal) => Promise<DashboardData[K]> };

const FETCHERS: Fetchers = {
  overview: (t, s) => api.overview(t, s),
  healthDetail: (t, s) => api.healthDetail(t, s),
  risk: (t, s) => api.risk(t, s),
  model: (t, s) => api.model(t, s),
  trades: (t, s) => api.trades(t, 100, s),
  signals: (t, s) => api.signals(t, 50, s),
  decisions: (t, s) => api.decisions(t, 100, s),
  events: (t, s) => api.events(t, 100, s),
  equity: (t, s) => api.equity(t, 2000, s),
  logs: (t, s) => api.logs(t, 200, s),
};

export const DASHBOARD_KEYS = Object.keys(FETCHERS) as DashboardKey[];

function emptyState(): DashboardState {
  const s: Partial<Record<DashboardKey, Slot<unknown>>> = {};
  for (const k of DASHBOARD_KEYS) s[k] = { data: null, error: null, okAt: null };
  return s as DashboardState;
}

function modeOf(data: unknown): unknown {
  return typeof data === 'object' && data !== null ? (data as { mode?: unknown }).mode : undefined;
}

export interface Dashboard {
  state: DashboardState;
  mode: ModeResolution;
  lastRefresh: Date | null;
  refreshing: boolean;
  refresh: () => void;
}

/**
 * Polls every endpoint every 15 s (plus on demand). Endpoints are independent: one failing does
 * not affect the others. Any 401 stops polling and calls `onUnauthorized`.
 */
export function useDashboard(token: string | null, onUnauthorized: (detail: string) => void): Dashboard {
  const [state, setState] = useState<DashboardState>(emptyState);
  const [lastRefresh, setLastRefresh] = useState<Date | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const inFlight = useRef<AbortController | null>(null);
  const onUnauthorizedRef = useRef(onUnauthorized);

  useEffect(() => {
    onUnauthorizedRef.current = onUnauthorized;
  }, [onUnauthorized]);

  const refresh = useCallback(async (): Promise<void> => {
    if (!token || inFlight.current) return; // never overlap requests
    const ctrl = new AbortController();
    inFlight.current = ctrl;
    setRefreshing(true);

    const results = await Promise.allSettled(DASHBOARD_KEYS.map((k) => FETCHERS[k](token, ctrl.signal)));
    if (ctrl.signal.aborted) return; // logged out / unmounted meanwhile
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
      const next: Record<DashboardKey, Slot<unknown>> = { ...prev };
      DASHBOARD_KEYS.forEach((k, i) => {
        const r = results[i];
        if (!r) return;
        const old: Slot<unknown> = prev[k];
        next[k] =
          r.status === 'fulfilled'
            ? { data: r.value, error: null, okAt: now }
            : { data: old.data, error: describeError(r.reason), okAt: old.okAt };
      });
      return next as DashboardState;
    });
    setLastRefresh(now);
  }, [token]);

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
    const slots: Slot<unknown>[] = DASHBOARD_KEYS.map((k) => state[k]);
    const fresh = slots.filter((s) => s.data !== null && s.error === null).map((s) => modeOf(s.data));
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
  }, [state, lastRefresh]);

  const manualRefresh = useCallback(() => void refresh(), [refresh]);

  return { state, mode, lastRefresh, refreshing, refresh: manualRefresh };
}
