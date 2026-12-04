import { useMemo } from 'react';
import type { PerfStats, PerformanceV2 } from '../api';
import { toSeries } from '../chart';
import { reportsErrors } from '../derive';
import { formatMoney, formatPct, isFiniteNumber } from '../format';
import { evidenceInfo } from '../labels';
import { ENDPOINTS } from '../routing';
import type { DashboardState } from '../useDashboard';
import { Evidence } from '../components/Badges';
import {
  ApiErrors,
  EmptyState,
  Int,
  Money,
  Na,
  Num,
  Pct,
  Pnl,
  SubHeading,
  TD,
  TD_NUM,
  TH,
  TH_NUM,
  TableWrap,
  Tile,
} from '../components/Display';
import { Panel } from '../components/Panel';
import { TimeSeriesChart } from '../components/TimeSeriesChart';

function tradeWord(evidence: unknown): string {
  const k = evidenceInfo(evidence).kind;
  return k === 'paper' ? 'paper ' : k === 'live' ? 'live ' : '';
}

function StatsTiles({ s }: { s: PerfStats | null }) {
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
      <Tile label="Closed trades" value={<Int value={s?.trades} />} />
      <Tile label="Win rate" value={<Pct value={s?.win_rate} />} title="winning trades ÷ closed trades" />
      <Tile
        label="Profit factor"
        value={<Num value={s?.profit_factor} />}
        title="gross profit ÷ gross loss (— when there are no losing trades)"
      />
      <Tile label="Expectancy" value={<Pnl value={s?.expectancy} />} unit="USDT / trade" title="mean P&L per closed trade" />
      <Tile label="Average win" value={<Pnl value={s?.avg_win} />} unit="USDT" />
      <Tile label="Average loss" value={<Pnl value={s?.avg_loss} />} unit="USDT" />
      <Tile label="Net P&L" value={<Pnl value={s?.net} />} unit="USDT" title="sum of closed-trade P&L (after fees)" />
      <Tile label="Fees" value={<Money value={s?.fees} />} unit="USDT" />
    </div>
  );
}

/** Per-strategy / per-pair statistics table. */
function StatsTable({
  rows,
  firstCol,
  empty,
}: {
  rows: Array<[string, PerfStats | null | undefined]>;
  firstCol: string;
  empty: string;
}) {
  if (rows.length === 0) return <EmptyState>{empty}</EmptyState>;
  return (
    <TableWrap>
      <thead>
        <tr>
          <th className={TH}>{firstCol}</th>
          <th className={TH_NUM}>Trades</th>
          <th className={TH_NUM}>Win rate</th>
          <th className={TH_NUM}>Profit factor</th>
          <th className={TH_NUM}>Avg win</th>
          <th className={TH_NUM}>Avg loss</th>
          <th className={TH_NUM}>Expectancy</th>
          <th className={TH_NUM}>Net (USDT)</th>
          <th className={TH_NUM}>Fees</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(([name, s]) => (
          <tr key={name}>
            <td className={`${TD} font-mono`}>{name}</td>
            <td className={TD_NUM}>
              <Int value={s?.trades} />
            </td>
            <td className={TD_NUM}>
              <Pct value={s?.win_rate} />
            </td>
            <td className={TD_NUM}>
              <Num value={s?.profit_factor} />
            </td>
            <td className={TD_NUM}>
              <Pnl value={s?.avg_win} />
            </td>
            <td className={TD_NUM}>
              <Pnl value={s?.avg_loss} />
            </td>
            <td className={TD_NUM}>
              <Pnl value={s?.expectancy} />
            </td>
            <td className={TD_NUM}>
              <Pnl value={s?.net} />
            </td>
            <td className={TD_NUM}>
              <Money value={s?.fees} />
            </td>
          </tr>
        ))}
      </tbody>
    </TableWrap>
  );
}

function sortedEntries(obj: Record<string, PerfStats | null> | null | undefined): Array<[string, PerfStats | null]> | null {
  if (!obj || typeof obj !== 'object') return null;
  return Object.entries(obj).sort(([a], [b]) => a.localeCompare(b));
}

function SummaryBody({ p }: { p: PerformanceV2 }) {
  const broken = reportsErrors(p.errors);
  const overall = broken ? null : (p.overall ?? null);
  const noTrades = !broken && isFiniteNumber(overall?.trades) && overall?.trades === 0;
  return (
    <div className="space-y-3">
      <ApiErrors errors={p.errors} />
      {broken ? (
        <EmptyState>Trade statistics unavailable: the API could not read the trade history (see above).</EmptyState>
      ) : noTrades ? (
        <EmptyState>No closed {tradeWord(p.evidence)}trades yet – statistics need at least one closed trade.</EmptyState>
      ) : null}
      <StatsTiles s={overall} />
    </div>
  );
}

function ChartsBody({ p }: { p: PerformanceV2 }) {
  const eq = useMemo(() => {
    const items = Array.isArray(p.equity) ? p.equity : [];
    return { ...toSeries(items, (x) => x?.ts, (x) => x?.equity), received: items.length };
  }, [p.equity]);
  const dd = useMemo(() => {
    const items = Array.isArray(p.drawdown) ? p.drawdown : [];
    return { ...toSeries(items, (x) => x?.ts, (x) => x?.drawdown), received: items.length };
  }, [p.drawdown]);
  const lastEq = eq.points[eq.points.length - 1];
  const maxDd = dd.points.length ? Math.max(...dd.points.map((x) => x.v)) : null;

  return (
    <div className="space-y-4">
      <div>
        <div className="mb-1 flex flex-wrap items-baseline justify-between gap-2">
          <SubHeading>Equity (USDT)</SubHeading>
          <span className="text-xs text-zinc-500 dark:text-zinc-400">
            latest {lastEq ? <Money value={lastEq.v} /> : <Na />}
          </span>
        </div>
        {Array.isArray(p.equity) ? (
          <TimeSeriesChart
            name="Equity"
            unit="USDT"
            points={eq.points}
            dropped={eq.dropped}
            received={eq.received}
            format={formatMoney}
            color="blue"
            emptyText="No equity samples recorded yet."
          />
        ) : (
          <p className="text-sm">
            <Na />
          </p>
        )}
      </div>
      <div>
        <div className="mb-1 flex flex-wrap items-baseline justify-between gap-2">
          <SubHeading>Drawdown below high-water mark</SubHeading>
          <span className="text-xs text-zinc-500 dark:text-zinc-400">
            max in range <Pct value={maxDd} />
          </span>
        </div>
        {Array.isArray(p.drawdown) ? (
          <TimeSeriesChart
            name="Drawdown"
            points={dd.points}
            dropped={dd.dropped}
            received={dd.received}
            format={(v) => formatPct(v)}
            color="red"
            hanging
            emptyText="No drawdown samples recorded yet."
          />
        ) : (
          <p className="text-sm">
            <Na />
          </p>
        )}
      </div>
    </div>
  );
}

function BreakdownBody({ p, which }: { p: PerformanceV2; which: 'by_strategy' | 'by_pair' }) {
  const broken = reportsErrors(p.errors);
  const rows = broken ? null : sortedEntries(p[which]);
  if (rows === null) {
    return (
      <p className="text-sm">
        {broken ? 'Unavailable: the API could not read the trade history.' : <Na />}
      </p>
    );
  }
  return (
    <StatsTable
      rows={rows}
      firstCol={which === 'by_strategy' ? 'Strategy (entry tag)' : 'Pair'}
      empty={`No closed ${tradeWord(p.evidence)}trades yet.`}
    />
  );
}

export function PerformancePage({ state }: { state: DashboardState }) {
  const slot = state.performance;
  const badge = (p: PerformanceV2) => <Evidence value={p.evidence} mode={p.mode} />;
  return (
    <div className="space-y-3">
      <Panel title="Closed-trade statistics" slot={slot} endpoint={ENDPOINTS.performance} badge={badge}>
        {(p) => <SummaryBody p={p} />}
      </Panel>
      <Panel title="Equity & drawdown" slot={slot} badge={badge}>
        {(p) => <ChartsBody p={p} />}
      </Panel>
      <div className="grid items-start gap-3 xl:grid-cols-2">
        <Panel title="By strategy" slot={slot} badge={badge}>
          {(p) => <BreakdownBody p={p} which="by_strategy" />}
        </Panel>
        <Panel title="By pair" slot={slot} badge={badge}>
          {(p) => <BreakdownBody p={p} which="by_pair" />}
        </Panel>
      </div>
    </div>
  );
}
