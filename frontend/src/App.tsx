import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { Cli } from './components/Display';
import { Login } from './components/Login';
import { ModeBanner } from './components/ModeBanner';
import { Nav } from './components/Nav';
import { PanelErrorBoundary } from './components/Panel';
import { TopBar } from './components/TopBar';
import type { ModeResolution } from './format';
import { DeploymentPage } from './pages/DeploymentPage';
import { ExperimentsPage } from './pages/ExperimentsPage';
import { ModelsPage } from './pages/ModelsPage';
import { OverviewPage } from './pages/OverviewPage';
import { PerformancePage } from './pages/PerformancePage';
import { RiskPage } from './pages/RiskPage';
import { ScannerPage } from './pages/ScannerPage';
import { SystemPage } from './pages/SystemPage';
import { TradesPage } from './pages/TradesPage';
import { keysForPage, pageDef, pageFromHash, type PageId } from './routing';
import { clearToken, loadToken, saveToken } from './session';
import { useDashboard, type DashboardState } from './useDashboard';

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

function currentHash(): string {
  try {
    return window.location.hash;
  } catch {
    return '';
  }
}

/** Active page from the location hash; follows back/forward and link clicks. */
function useHashPage(): PageId {
  const [page, setPage] = useState<PageId>(() => pageFromHash(currentHash()));
  useEffect(() => {
    const onHash = () => setPage(pageFromHash(currentHash()));
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
  return page;
}

function renderPage(page: PageId, state: DashboardState): ReactNode {
  switch (page) {
    case 'overview':
      return <OverviewPage state={state} />;
    case 'performance':
      return <PerformancePage state={state} />;
    case 'scanner':
      return <ScannerPage state={state} />;
    case 'trades':
      return <TradesPage state={state} />;
    case 'models':
      return <ModelsPage state={state} />;
    case 'risk':
      return <RiskPage state={state} />;
    case 'system':
      return <SystemPage state={state} />;
    case 'deployment':
      return <DeploymentPage state={state} />;
    case 'experiments':
      return <ExperimentsPage state={state} />;
  }
}

export default function App() {
  const [token, setToken] = useState<string | null>(loadToken);
  const [loginMessage, setLoginMessage] = useState<string | null>(null);
  const page = useHashPage();
  const keys = useMemo(() => keysForPage(page), [page]);

  const onUnauthorized = useCallback((detail: string) => {
    clearToken();
    setToken(null);
    setLoginMessage(
      `The API rejected the token (401 Unauthorized: ${detail}). It has been cleared from this tab – enter a valid token to continue.`,
    );
  }, []);

  const { state, mode, lastRefresh, refreshing, failing, rateLimited, refresh } = useDashboard(token, keys, onUnauthorized);
  const label = pageDef(page).label;

  useEffect(() => {
    document.title = token ? `${titlePrefix(mode)} ${label} · TradeMind` : 'TradeMind control centre';
  }, [mode, token, label]);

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

  return (
    <div className="min-h-screen">
      <ModeBanner mode={mode} />
      <TopBar
        lastRefresh={lastRefresh}
        refreshing={refreshing}
        failing={failing}
        rateLimited={rateLimited}
        total={keys.length}
        onRefresh={refresh}
        onForgetToken={() => {
          clearToken();
          setLoginMessage(null);
          setToken(null);
        }}
      />
      <Nav active={page} />

      <main className="mx-auto max-w-[1600px] space-y-3 px-3 py-3 sm:px-6">
        <h2 className="sr-only">{label}</h2>
        <PanelErrorBoundary resetKey={page}>{renderPage(page, state)}</PanelErrorBoundary>
      </main>

      <footer className="mx-auto max-w-[1600px] px-4 pb-6 pt-2 text-xs text-zinc-500 dark:text-zinc-400 sm:px-6">
        Read-only control centre: it only sends GET requests and has no way to place or cancel orders, change risk
        limits, toggle live mode or operate the kill switch. Operator actions run locally on the host, e.g.{' '}
        <Cli>make status</Cli>, <Cli>make kill</Cli> or <Cli>make live-check</Cli>. Values shown as — are unavailable
        from the API; nothing is estimated or filled in.
      </footer>
    </div>
  );
}
