import type { Overview, PerfStats, PerformanceV2, PositionsV2 } from '../api';
import { allocatedCapital, availableCapital, reportsErrors, totalReturn } from '../derive';
import { isFiniteNumber } from '../format';
import { evidenceFromMode } from '../labels';
import { ENDPOINTS } from '../routing';
import { isFresh, type DashboardState, type Slot } from '../useDashboard';
import { EvidenceBadge, Evidence } from '../components/Badges';
import {
  ApiErrors,
  Int,
  Money,
  Na,
  Pct,
  Pnl,
  StatusPill,
  TD,
  TD_NUM,
  TH,
  TH_NUM,
  TableWrap,
  Tile,
  Time,
  TONE_CLASS,
} from '../components/Display';
import { Panel } from '../components/Panel';

function Sources({ o }: { o: Overview }) {
  const sources = o.sources ?? null;
  if (!sources || (sources.freqtrade_api && sources.risk_db)) return null;
  return (
    <div className="flex flex-wrap gap-2">
      {!sources.freqtrade_api ? (
        <StatusPill level="error">Freqtrade API unreachable – some values unavailable</StatusPill>
      ) : null}
      {!sources.risk_db ? <StatusPill level="error">Risk DB unavailable</StatusPill> : null}
    </div>
  );
}

function PortfolioBody({ o, positions }: { o: Overview; positions: Slot<PositionsV2> }) {
  const ret = totalReturn(o.net_pnl, o.starting_balance);
  const ddClass = isFiniteNumber(o.drawdown) && o.drawdown > 0 ? TONE_CLASS.loss : '';
  // Capital split needs a current, error-free /api/v2/positions response (an empty list with
  // errors means "unknown", not "nothing allocated"); otherwise it is not derived.
  const pos = isFresh(positions, Date.now()) ? positions.data : null;
  const posUsable = pos !== null && !reportsErrors(pos.errors);
  const allocated = posUsable ? allocatedCapital(pos.items) : null;
  const available = availableCapital(o.equity, o.unrealized_pnl, allocated);
  const posNote = posUsable ? undefined : `${ENDPOINTS.positions} not currently available`;

  return (
    <div className="space-y-3">
      <Sources o={o} />
      <ApiErrors errors={o.errors} />
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
        <Tile
          label="Portfolio value (equity)"
          value={<Money value={o.equity} />}
          unit="USDT"
          sub={
            <>
              Start <Money value={o.starting_balance} />
            </>
          }
          title="equity = starting balance + realized P&L + unrealized P&L"
        />
        <Tile
          label="Total net return"
          value={<Pnl value={ret} kind="ratio" />}
          sub={
            <>
              <Pnl value={o.net_pnl} /> USDT
            </>
          }
          title="net P&L ÷ starting balance"
        />
        <Tile
          label="Allocated capital"
          value={<Money value={allocated} />}
          unit="USDT"
          sub={posNote ?? 'sum of open position stakes'}
          title={posNote ?? `sum of stake_amount over ${ENDPOINTS.positions}`}
        />
        <Tile
          label="Available capital"
          value={<Money value={available} />}
          unit="USDT"
          sub="equity − unrealized − allocated"
          title="Derived: wallet balance (equity − unrealized P&L) minus stakes committed to open positions"
        />
        <Tile label="Realized P&L" value={<Pnl value={o.realized_pnl} />} unit="USDT" />
        <Tile label="Unrealized P&L" value={<Pnl value={o.unrealized_pnl} />} unit="USDT" />
        <Tile label="Fees paid" value={<Money value={o.fees_paid} />} unit="USDT" />
        <Tile
          label="Today's P&L (equity)"
          value={<Pnl value={o.daily_pnl} />}
          unit="USDT"
          sub={
            <>
              Day start <Money value={o.day_start_equity} />
            </>
          }
          title="equity − equity at the start of the trading day (includes unrealized)"
        />
        <Tile
          label="Drawdown (vs HWM)"
          value={<Pct value={o.drawdown} className={ddClass} />}
          sub={
            <>
              HWM <Money value={o.hwm} />
            </>
          }
        />
        <Tile
          label="Trades"
          value={
            <>
              <Int value={o.open_trades} />
              <span className="text-xs font-normal text-zinc-500 dark:text-zinc-400">open</span>
            </>
          }
          sub={
            <>
              <Int value={o.closed_trades} /> closed
            </>
          }
        />
      </div>
    </div>
  );
}

const PERIODS: Array<{ key: 'daily' | 'weekly' | 'monthly'; label: string; window: string }> = [
  { key: 'daily', label: 'Daily', window: 'last 24 h' },
  { key: 'weekly', label: 'Weekly', window: 'last 7 days' },
  { key: 'monthly', label: 'Monthly', window: 'last 30 days' },
];

function PeriodsBody({ p }: { p: PerformanceV2 }) {
  // With errors the backend's per-period stats were computed over a missing trade list.
  const periods = reportsErrors(p.errors) ? null : (p.periods ?? null);
  return (
    <div className="space-y-3">
      <ApiErrors errors={p.errors} />
      {periods === null ? (
        <p className="text-sm">
          Period P&amp;L: <Na />
        </p>
      ) : (
        <TableWrap>
          <thead>
            <tr>
              <th className={TH}>Period</th>
              <th className={TH_NUM}>Closed trades</th>
              <th className={TH_NUM}>Net P&amp;L (USDT)</th>
              <th className={TH_NUM}>Fees (USDT)</th>
              <th className={TH_NUM}>Win rate</th>
            </tr>
          </thead>
          <tbody>
            {PERIODS.map(({ key, label, window }) => {
              const s: PerfStats | null | undefined = periods[key];
              return (
                <tr key={key}>
                  <td className={TD}>
                    {label} <span className="text-zinc-500 dark:text-zinc-400">({window})</span>
                  </td>
                  <td className={TD_NUM}>
                    <Int value={s?.trades} />
                  </td>
                  <td className={TD_NUM}>
                    <Pnl value={s?.net} />
                  </td>
                  <td className={TD_NUM}>
                    <Money value={s?.fees} />
                  </td>
                  <td className={TD_NUM}>
                    <Pct value={s?.win_rate} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </TableWrap>
      )}
      <p className="text-xs text-zinc-500 dark:text-zinc-400">
        Realized P&amp;L of trades closed in each rolling window (by close time). Open positions are not included.
      </p>
    </div>
  );
}

export function OverviewPage({ state }: { state: DashboardState }) {
  return (
    <div className="space-y-3">
      <Panel
        title="Portfolio"
        slot={state.overview}
        endpoint={ENDPOINTS.overview}
        badge={(o) => <EvidenceBadge info={evidenceFromMode(o.mode)} />}
        right={(o) => (
          <span>
            generated <Time value={o.generated_at} />
          </span>
        )}
      >
        {(o) => <PortfolioBody o={o} positions={state.positions} />}
      </Panel>
      <Panel
        title="Daily / weekly / monthly P&L"
        slot={state.performance}
        endpoint={ENDPOINTS.performance}
        badge={(p) => <Evidence value={p.evidence} mode={p.mode} />}
      >
        {(p) => <PeriodsBody p={p} />}
      </Panel>
    </div>
  );
}
