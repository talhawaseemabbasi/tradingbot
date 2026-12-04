import { useCallback, useEffect, useState } from 'react';
import { DecisionsPanel } from './components/DecisionsTable';
import { EquityPanel } from './components/EquityChart';
import { EventsPanel } from './components/EventsList';
import { HealthPanel } from './components/HealthPanel';
import { Login } from './components/Login';
import { LogsPanel } from './components/LogsPanel';
import { ModeBanner } from './components/ModeBanner';
import { ModelPanel } from './components/ModelPanel';
import { OverviewPanel } from './components/OverviewPanel';
import { RiskPanel } from './components/RiskPanel';
import { SignalsPanel } from './components/SignalsTable';
import { TopBar } from './components/TopBar';
import { TradesPanel } from './components/TradesTable';
import type { ModeResolution } from './format';
import { clearToken, loadToken, saveToken } from './session';
import { DASHBOARD_KEYS, useDashboard } from './useDashboard';

function titlePrefix(mode: ModeResolution): string {
  switch (mode.kind) {
    case 'paper':
      return '[PAPER]';
    case 'live':
      return '[LIVE]';
    case 'conflict':
      return '[MODE?]';
    case 'unknown':
      return '[MODE?]';
  }
}

export default function App() {
  const [token, setToken] = useState<string | null>(loadToken);
  const [loginMessage, setLoginMessage] = useState<string | null>(null);

  const onUnauthorized = useCallback((detail: string) => {
    clearToken();
    setToken(null);
    setLoginMessage(
      `The API rejected the token (401 Unauthorized: ${detail}). It has been cleared from this tab – enter a valid token to continue.`,
    );
  }, []);

  const { state, mode, lastRefresh, refreshing, refresh } = useDashboard(token, onUnauthorized);

  useEffect(() => {
    document.title = token ? `${titlePrefix(mode)} TradeMind monitor` : 'TradeMind monitor';
  }, [mode, token]);

  if (!token) {
    return (
      <Login
        message={loginMessage}
        onSubmit={(t) => {
          saveToken(t);
          setLoginMessage(null);
          setToken(t);
        }}
      />
    );
  }

  const failing = DASHBOARD_KEYS.filter((k) => state[k].error !== null).length;

  return (
    <div className="min-h-screen">
      <ModeBanner mode={mode} />
      <TopBar
        lastRefresh={lastRefresh}
        refreshing={refreshing}
        failing={failing}
        total={DASHBOARD_KEYS.length}
        onRefresh={refresh}
        onForgetToken={() => {
          clearToken();
          setLoginMessage(null);
          setToken(null);
        }}
      />

      <main className="mx-auto max-w-[1600px] space-y-3 px-4 py-3 sm:px-6">
        <OverviewPanel slot={state.overview} />

        <div className="grid items-start gap-3 lg:grid-cols-2 2xl:grid-cols-3">
          <HealthPanel slot={state.healthDetail} />
          <RiskPanel slot={state.risk} drawdown={state.overview.data?.drawdown} />
          <ModelPanel slot={state.model} maxAgeHours={state.risk.data?.limits?.max_model_age_hours} />
        </div>

        <EquityPanel slot={state.equity} />
        <TradesPanel slot={state.trades} />

        <div className="grid items-start gap-3 xl:grid-cols-2">
          <SignalsPanel slot={state.signals} />
          <DecisionsPanel slot={state.decisions} />
        </div>

        <div className="grid items-start gap-3 xl:grid-cols-2">
          <EventsPanel slot={state.events} />
          <LogsPanel slot={state.logs} />
        </div>
      </main>

      <footer className="mx-auto max-w-[1600px] px-4 pb-6 pt-2 text-xs text-zinc-500 dark:text-zinc-400 sm:px-6">
        Read-only monitor. It has no way to place or cancel orders, change risk limits, toggle live mode or
        operate the kill switch. Operator actions run locally on the host, e.g. <code>make status</code> or{' '}
        <code>make kill</code>. Values shown as — are unavailable from the API; nothing is estimated or filled in.
      </footer>
    </div>
  );
}
