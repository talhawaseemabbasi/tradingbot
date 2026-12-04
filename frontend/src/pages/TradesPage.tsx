import type { PendingOrder, PositionV2, PositionsV2 } from '../api';
import { allocatedCapital, reportsErrors, sumStrict } from '../derive';
import { evidenceInfo } from '../labels';
import { ENDPOINTS } from '../routing';
import type { DashboardState } from '../useDashboard';
import { Evidence } from '../components/Badges';
import { ApiErrors, Cli, EmptyState, Money, Na, Pnl, Qty, Str, TD, TD_NUM, TH, TH_NUM, TableWrap, Time } from '../components/Display';
import { Panel } from '../components/Panel';
import { ClosedTradesPanel } from '../components/TradesTable';

function OrderLine({ o }: { o: PendingOrder }) {
  return (
    <li className="whitespace-nowrap">
      <span className="font-medium">{typeof o?.side === 'string' ? o.side : '?'}</span>{' '}
      {typeof o?.type === 'string' ? o.type : <Na />} · <Qty value={o?.amount} /> @ <Qty value={o?.price} />{' '}
      <span className="text-zinc-500 dark:text-zinc-400">
        (filled <Qty value={o?.filled} />, {typeof o?.status === 'string' ? o.status : 'status —'})
      </span>
    </li>
  );
}

function PendingOrders({ orders }: { orders: unknown }) {
  if (!Array.isArray(orders)) return <Na />;
  if (orders.length === 0) return <span className="text-zinc-500 dark:text-zinc-400">none</span>;
  return (
    <ul className="space-y-0.5">
      {(orders as PendingOrder[]).map((o, i) => (
        <OrderLine key={i} o={o} />
      ))}
    </ul>
  );
}

function PositionsTable({ items }: { items: PositionV2[] }) {
  return (
    <TableWrap>
      <thead>
        <tr>
          <th className={TH}>ID</th>
          <th className={TH}>Pair</th>
          <th className={TH}>Strategy</th>
          <th className={TH}>Opened</th>
          <th className={TH_NUM}>Open rate</th>
          <th className={TH_NUM}>Current rate</th>
          <th className={TH_NUM}>Amount</th>
          <th className={TH_NUM}>Stake (USDT)</th>
          <th className={TH_NUM}>Unrealized P&amp;L</th>
          <th className={TH_NUM}>Stop-loss</th>
          <th className={TH_NUM}>Take-profit</th>
          <th className={TH_NUM}>Fees</th>
          <th className={TH}>Pending orders</th>
        </tr>
      </thead>
      <tbody>
        {items.map((t, i) => (
          <tr key={`${String(t?.trade_id)}|${i}`}>
            <td className={`${TD} tabular-nums`}>{t?.trade_id ?? <Na />}</td>
            <td className={`${TD} font-mono`}>
              <Str value={t?.pair} />
            </td>
            <td className={`${TD} font-mono`}>
              <Str value={t?.strategy} />
            </td>
            <td className={TD}>
              <Time value={t?.open_date} />
            </td>
            <td className={TD_NUM}>
              <Qty value={t?.open_rate} />
            </td>
            <td className={TD_NUM}>
              <Qty value={t?.current_rate} />
            </td>
            <td className={TD_NUM}>
              <Qty value={t?.amount} />
            </td>
            <td className={TD_NUM}>
              <Money value={t?.stake_amount} />
            </td>
            <td className={TD_NUM}>
              <Pnl value={t?.unrealized_pnl} />
            </td>
            <td className={TD_NUM}>
              <Qty value={t?.stop_loss} />
            </td>
            <td className={TD_NUM} title={t?.take_profit === null ? 'no take-profit order reported' : undefined}>
              <Qty value={t?.take_profit} />
            </td>
            <td className={TD_NUM}>
              <Money value={t?.fees} />
            </td>
            <td className={`${TD} text-[11px]`}>
              <PendingOrders orders={t?.pending_orders} />
            </td>
          </tr>
        ))}
      </tbody>
    </TableWrap>
  );
}

function PositionsBody({ p }: { p: PositionsV2 }) {
  const broken = reportsErrors(p.errors);
  const word = evidenceInfo(p.evidence).kind === 'live' ? 'live' : evidenceInfo(p.evidence).kind === 'paper' ? 'paper' : '';
  return (
    <div className="space-y-3">
      <ApiErrors errors={p.errors} />
      {p.items.length === 0 ? (
        broken ? (
          <EmptyState>Open positions unavailable: the API could not query Freqtrade (see above).</EmptyState>
        ) : (
          <EmptyState>No open {word ? `${word} ` : ''}positions.</EmptyState>
        )
      ) : (
        <PositionsTable items={p.items} />
      )}
      <p className="text-xs text-zinc-500 dark:text-zinc-400">
        Stop-loss and take-profit are price levels in the quote currency; — means none is reported. Orders are managed
        by the bot and the risk engine only; the kill switch is operated on the host with <Cli>make kill</Cli>.
      </p>
    </div>
  );
}

function positionsSummary(p: PositionsV2) {
  if (reportsErrors(p.errors)) return <span>unavailable</span>;
  const stake = allocatedCapital(p.items);
  const upnl = sumStrict(p.items.map((t) => t?.unrealized_pnl));
  return (
    <span>
      {p.items.length} open · stake <Money value={stake} /> · unrealized <Pnl value={upnl} />
    </span>
  );
}

export function TradesPage({ state }: { state: DashboardState }) {
  return (
    <div className="space-y-3">
      <Panel
        title="Open positions"
        slot={state.positions}
        endpoint={ENDPOINTS.positions}
        badge={(p) => <Evidence value={p.evidence} mode={p.mode} />}
        right={positionsSummary}
      >
        {(p) => <PositionsBody p={p} />}
      </Panel>
      <ClosedTradesPanel slot={state.trades} />
    </div>
  );
}
