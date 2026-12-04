import type { ReactNode } from 'react';
import type { ListResponse, Trade } from '../api';
import { isFiniteNumber, signTone } from '../format';
import { evidenceFromMode } from '../labels';
import { ENDPOINTS } from '../routing';
import type { Slot } from '../useDashboard';
import { EvidenceBadge } from './Badges';
import { EmptyState, Money, Na, Pnl, Qty, TD, TD_NUM, TH, TH_NUM, TableWrap, Time } from './Display';
import { Panel } from './Panel';

function text(v: unknown): ReactNode {
  return typeof v === 'string' && v ? <span className="font-mono">{v}</span> : <Na />;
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

function ClosedBody({ items, mode }: { items: Trade[]; mode: unknown }) {
  const word = evidenceFromMode(mode).kind === 'live' ? 'live' : evidenceFromMode(mode).kind === 'paper' ? 'paper' : '';
  if (items.length === 0) return <EmptyState>No {word ? `${word} ` : ''}trades yet.</EmptyState>;
  const closed = items.filter((t) => t.is_open !== true);
  const openCount = items.length - closed.length;
  const tones = closed.map((t) => (isFiniteNumber(t.profit_abs) ? signTone(t.profit_abs, 2) : null));
  const gains = tones.filter((x) => x === 'gain').length;
  const losses = tones.filter((x) => x === 'loss').length;
  const flat = tones.filter((x) => x === 'flat').length;
  const unknown = tones.filter((x) => x === null).length;

  if (closed.length === 0) {
    return (
      <EmptyState>
        No closed {word ? `${word} ` : ''}trades yet{openCount > 0 ? ` (${openCount} still open – see Open positions)` : ''}.
      </EmptyState>
    );
  }
  return (
    <div>
      <p className="mb-1.5 text-xs text-zinc-600 dark:text-zinc-400">
        Of the {closed.length} closed trades shown:{' '}
        <span className="font-medium text-emerald-700 dark:text-emerald-400">{gains} gains</span>,{' '}
        <span className="font-medium text-red-700 dark:text-red-400">{losses} losses</span>
        {flat > 0 ? `, ${flat} flat` : ''}
        {unknown > 0 ? `, ${unknown} with P&L unavailable` : ''}.
      </p>
      <ClosedTrades trades={closed} />
    </div>
  );
}

/** Closed trades from /api/trades (open ones are shown from /api/v2/positions instead). */
export function ClosedTradesPanel({ slot }: { slot: Slot<ListResponse<Trade>> }) {
  return (
    <Panel
      title="Closed trades"
      slot={slot}
      endpoint={ENDPOINTS.trades}
      badge={(d) => <EvidenceBadge info={evidenceFromMode(d.mode)} />}
      right={(d) => <span>latest {d.items.length} trades, newest first</span>}
    >
      {(d) => <ClosedBody items={d.items} mode={d.mode} />}
    </Panel>
  );
}
