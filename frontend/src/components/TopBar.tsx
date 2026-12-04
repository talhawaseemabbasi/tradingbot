import { POLL_MS } from '../useDashboard';
import { DateTime, Na, StatusPill } from './Display';

interface TopBarProps {
  lastRefresh: Date | null;
  refreshing: boolean;
  failing: number;
  total: number;
  onRefresh: () => void;
  onForgetToken: () => void;
}

const BTN =
  'rounded-md border border-zinc-300 bg-white px-2.5 py-1 text-xs font-medium text-zinc-800 hover:bg-zinc-100 disabled:cursor-wait disabled:opacity-60 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:bg-zinc-800';

/** Title, refresh status and the only two controls: re-fetch and forget token. No trading controls exist. */
export function TopBar({ lastRefresh, refreshing, failing, total, onRefresh, onForgetToken }: TopBarProps) {
  return (
    <header className="border-b border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
      <div className="mx-auto flex max-w-[1600px] flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2 sm:px-6">
        <div className="flex items-center gap-2">
          <h1 className="text-base font-semibold">TradeMind monitor</h1>
          <span
            className="rounded border border-zinc-300 px-1.5 py-px text-[10px] font-semibold uppercase tracking-wider text-zinc-600 dark:border-zinc-600 dark:text-zinc-300"
            title="This dashboard cannot place orders or change any setting"
          >
            Read-only
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-zinc-500 dark:text-zinc-400">
          <span>
            Last updated: {lastRefresh ? <DateTime date={lastRefresh} /> : <Na />}
          </span>
          <span aria-hidden="true">·</span>
          <span>auto-refresh every {POLL_MS / 1000} s</span>
          {failing > 0 ? (
            <StatusPill level="error">
              {failing} of {total} endpoints failing
            </StatusPill>
          ) : null}
        </div>
        <div className="ml-auto flex items-center gap-2">
          <button type="button" className={BTN} onClick={onRefresh} disabled={refreshing}>
            {refreshing ? 'Refreshing…' : 'Refresh'}
          </button>
          <button type="button" className={BTN} onClick={onForgetToken} title="Remove the API token from this tab">
            Forget token
          </button>
        </div>
      </div>
    </header>
  );
}
