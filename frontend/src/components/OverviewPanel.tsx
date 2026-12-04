import type { ReactNode } from 'react';
import type { Overview } from '../api';
import { isFiniteNumber } from '../format';
import type { Slot } from '../useDashboard';
import { Int, Money, Pct, Pnl, StatusPill, Time, TONE_CLASS } from './Display';
import { Panel } from './Panel';

function Tile({ label, value, unit, sub }: { label: string; value: ReactNode; unit?: string; sub?: ReactNode }) {
  return (
    <div className="min-w-0 rounded-md border border-zinc-200 px-2.5 py-2 dark:border-zinc-800">
      <div className="text-xs text-zinc-500 dark:text-zinc-400">{label}</div>
      <div className="mt-0.5 flex flex-wrap items-baseline gap-x-1 text-lg font-semibold leading-tight">
        {value}
        {unit ? <span className="text-xs font-normal text-zinc-500 dark:text-zinc-400">{unit}</span> : null}
      </div>
      {sub ? <div className="mt-0.5 text-xs text-zinc-500 dark:text-zinc-400">{sub}</div> : null}
    </div>
  );
}

function OverviewBody({ o }: { o: Overview }) {
  const sources = o.sources ?? null;
  const errors = Array.isArray(o.errors) ? o.errors : [];
  const ddClass = isFiniteNumber(o.drawdown) && o.drawdown > 0 ? TONE_CLASS.loss : '';
  return (
    <div className="space-y-3">
      {sources && (!sources.freqtrade_api || !sources.risk_db) ? (
        <div className="flex flex-wrap gap-2">
          {!sources.freqtrade_api ? (
            <StatusPill level="error">Freqtrade API unreachable – some values unavailable</StatusPill>
          ) : null}
          {!sources.risk_db ? <StatusPill level="error">Risk DB unavailable</StatusPill> : null}
        </div>
      ) : null}
      {errors.length > 0 ? (
        <ul className="list-inside list-disc rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
          {errors.map((e, i) => (
            <li key={i} className="break-words">
              {String(e)}
            </li>
          ))}
        </ul>
      ) : null}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 2xl:grid-cols-8">
        <Tile label="Equity" value={<Money value={o.equity} />} unit="USDT" sub={<>Start <Money value={o.starting_balance} /></>} />
        <Tile label="Net P&L" value={<Pnl value={o.net_pnl} />} unit="USDT" />
        <Tile label="Realized P&L" value={<Pnl value={o.realized_pnl} />} unit="USDT" />
        <Tile label="Unrealized P&L" value={<Pnl value={o.unrealized_pnl} />} unit="USDT" />
        <Tile label="Fees paid" value={<Money value={o.fees_paid} />} unit="USDT" />
        <Tile
          label="Drawdown (vs HWM)"
          value={<Pct value={o.drawdown} className={ddClass} />}
          sub={<>HWM <Money value={o.hwm} /></>}
        />
        <Tile
          label="Today's P&L"
          value={<Pnl value={o.daily_pnl} />}
          unit="USDT"
          sub={<>Day start <Money value={o.day_start_equity} /></>}
        />
        <Tile
          label="Trades"
          value={
            <>
              <Int value={o.open_trades} />
              <span className="text-xs font-normal text-zinc-500 dark:text-zinc-400">open</span>
            </>
          }
          sub={<><Int value={o.closed_trades} /> closed</>}
        />
      </div>
    </div>
  );
}

export function OverviewPanel({ slot }: { slot: Slot<Overview> }) {
  return (
    <Panel
      title="Overview"
      slot={slot}
      endpoint="/api/overview"
      right={(o) => (
        <span>
          generated <Time value={o.generated_at} />
        </span>
      )}
    >
      {(o) => <OverviewBody o={o} />}
    </Panel>
  );
}
