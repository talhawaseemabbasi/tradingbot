import type { ReactNode } from 'react';
import type { ListResponse, Trade } from '../api';
import { isFiniteNumber, signTone } from '../format';
import type { Slot } from '../useDashboard';
import { EmptyState, Money, Na, Pnl, Qty, SubHeading, TD, TD_NUM, TH, TH_NUM, TableWrap, Time } from './Display';
import { Panel } from './Panel';

function text(v: unknown): ReactNode {
  return typeof v === 'string' && v ? <span className="font-mono">{v}</span> : <Na />;
}

function OpenTrades({ trades }: { trades: Trade[] }) {
  return (
    <TableWrap maxHeight="max-h-80">
      <thead>
        <tr>
          <th className={TH}>ID</th>
          <th className={TH}>Pair</th>
          <th className={TH}>Opened</th>
          <th className={TH_NUM}>Open rate</th>
          <th className={TH_NUM}>Amount</th>
          <th className={TH_NUM}>Stake</th>
          <th className={TH_NUM} title="Unrealized for open trades">
            P&amp;L (USDT)
          </th>
          <th className={TH_NUM}>P&amp;L %</th>
          <th className={TH_NUM}>Fees</th>
          <th className={TH}>Entry tag</th>
        </tr>
      </thead>
      <tbody>
        {trades.map((t, i) => (
          <tr key={`${t.trade_id}|${i}`}>
            <td className={`${TD} tabular-nums`}>{t.trade_id ?? <Na />}</td>
            <td className={`${TD} font-mono`}>{t.pair ?? <Na />}</td>
            <td className={TD}>
              <Time value={t.open_date} />
            </td>
            <td className={TD_NUM}>
              <Qty value={t.open_rate} />
            </td>
            <td className={TD_NUM}>
              <Qty value={t.amount} />
            </td>
            <td className={TD_NUM}>
              <Money value={t.stake_amount} />
            </td>
            <td className={TD_NUM}>
              <Pnl value={t.profit_abs} />
            </td>
            <td className={TD_NUM}>
              <Pnl value={t.profit_ratio} kind="ratio" />
            </td>
            <td className={TD_NUM}>
              <Money value={t.fees_abs} />
            </td>
            <td className={TD}>{text(t.enter_tag)}</td>
          </tr>
        ))}
      </tbody>
    </TableWrap>
  );
}

function ClosedTrades({ trades }: { trades: Trade[] }) {
  return (
    <TableWrap>
      <thead>
        <tr>
          <th className={TH}>ID</th>
          <th className={TH}>Pair</th>
          <th className={TH}>Opened</th>
          <th className={TH}>Closed</th>
          <th className={TH_NUM}>Open rate</th>
          <th className={TH_NUM}>Close rate</th>
          <th className={TH_NUM}>Amount</th>
          <th className={TH_NUM}>Stake</th>
          <th className={TH_NUM}>P&amp;L (USDT)</th>
          <th className={TH_NUM}>P&amp;L %</th>
          <th className={TH_NUM}>Fees</th>
          <th className={TH}>Exit reason</th>
          <th className={TH}>Entry tag</th>
        </tr>
      </thead>
      <tbody>
        {trades.map((t, i) => (
          <tr key={`${t.trade_id}|${i}`}>
            <td className={`${TD} tabular-nums`}>{t.trade_id ?? <Na />}</td>
            <td className={`${TD} font-mono`}>{t.pair ?? <Na />}</td>
            <td className={TD}>
              <Time value={t.open_date} />
            </td>
            <td className={TD}>
              <Time value={t.close_date} />
            </td>
            <td className={TD_NUM}>
              <Qty value={t.open_rate} />
            </td>
            <td className={TD_NUM}>
              <Qty value={t.close_rate} />
            </td>
            <td className={TD_NUM}>
              <Qty value={t.amount} />
            </td>
            <td className={TD_NUM}>
              <Money value={t.stake_amount} />
            </td>
            <td className={TD_NUM}>
              <Pnl value={t.profit_abs} />
            </td>
            <td className={TD_NUM}>
              <Pnl value={t.profit_ratio} kind="ratio" />
            </td>
            <td className={TD_NUM}>
              <Money value={t.fees_abs} />
            </td>
            <td className={TD}>{text(t.exit_reason)}</td>
            <td className={TD}>{text(t.enter_tag)}</td>
          </tr>
        ))}
      </tbody>
    </TableWrap>
  );
}

function TradesBody({ items }: { items: Trade[] }) {
  if (items.length === 0) return <EmptyState>No trades yet.</EmptyState>;
  const open = items.filter((t) => t.is_open === true);
  const closed = items.filter((t) => t.is_open !== true);
  const tones = closed.map((t) => (isFiniteNumber(t.profit_abs) ? signTone(t.profit_abs, 2) : null));
  const gains = tones.filter((x) => x === 'gain').length;
  const losses = tones.filter((x) => x === 'loss').length;
  const flat = tones.filter((x) => x === 'flat').length;
  const unknown = tones.filter((x) => x === null).length;

  return (
    <div className="space-y-4">
      <div>
        <SubHeading>Open trades ({open.length}) – P&amp;L is unrealized</SubHeading>
        {open.length === 0 ? <EmptyState>No open trades.</EmptyState> : <OpenTrades trades={open} />}
      </div>
      <div>
        <SubHeading>Closed trades ({closed.length})</SubHeading>
        {closed.length === 0 ? (
          <EmptyState>No closed trades yet.</EmptyState>
        ) : (
          <>
            <p className="mb-1.5 text-xs text-zinc-600 dark:text-zinc-400">
              Of the closed trades shown:{' '}
              <span className="font-medium text-emerald-700 dark:text-emerald-400">{gains} gains</span>,{' '}
              <span className="font-medium text-red-700 dark:text-red-400">{losses} losses</span>
              {flat > 0 ? `, ${flat} flat` : ''}
              {unknown > 0 ? `, ${unknown} with P&L unavailable` : ''}.
            </p>
            <ClosedTrades trades={closed} />
          </>
        )}
      </div>
    </div>
  );
}

export function TradesPanel({ slot }: { slot: Slot<ListResponse<Trade>> }) {
  return (
    <Panel
      title="Trades"
      slot={slot}
      endpoint="/api/trades?limit=100"
      right={(d) => <span>{d.items.length} shown, newest first</span>}
    >
      {(d) => <TradesBody items={d.items} />}
    </Panel>
  );
}
