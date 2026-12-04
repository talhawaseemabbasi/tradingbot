import type { ReactNode } from 'react';
import type { ComparisonRow, ComparisonV3, ExperimentOutage, ExperimentPosition, ExperimentTrade, ExperimentsV3 } from '../api';
import {
  NOT_APPROVED_TEXT,
  NOT_STARTED_REASON,
  TIME_TO_EVIDENCE_LABEL,
  UNAVAILABLE_TEXT,
  accountView,
  balanceView,
  bannerText,
  cellMetrics,
  displayMetric,
  errorsByExperiment,
  evidenceCell,
  evidenceColumns,
  experimentStatus,
  experimentVerdictLevel,
  failedChecks,
  formatDays,
  formatMetric,
  progressText,
  reasonFor,
  slippageReason,
  splitVerdict,
  validationStatus,
  type AccountEvidence,
  type AccountView,
  type CheckpointView,
  type ExecutionQualityView,
  type ExperimentStatusInfo,
  type Metric,
  type MetricKind,
  type ObservationProgress,
  type StrategyView,
  type TimeToEvidenceView,
  type ValidationInfo,
} from '../experiments';
import { formatDuration, formatHours, formatInt, heartbeatLevel, type Level } from '../format';
import { evidenceInfo } from '../labels';
import { ENDPOINTS } from '../routing';
import type { DashboardState } from '../useDashboard';
import { Evidence, EvidenceBadge } from '../components/Badges';
import {
  Callout,
  DateTime,
  EmptyState,
  Money,
  Na,
  Pnl,
  Qty,
  StatusPill,
  Str,
  TD_WRAP,
  TH,
  TH_WRAP,
  TableWrap,
  Time,
  YesNo,
} from '../components/Display';
import { JsonValue } from '../components/JsonView';
import { Panel } from '../components/Panel';

const MUTED = 'text-zinc-500 dark:text-zinc-400';

/** Fixed disclaimer above everything else on the page; the wording comes from the API when it sends one. */
function ExperimentalBanner({ note }: { note: unknown }) {
  return (
    <div
      role="note"
      aria-label="Experimental research accounts"
      className="rounded-lg border-2 border-amber-400 bg-amber-50 px-4 py-3 text-amber-950 shadow-sm dark:border-amber-500/70 dark:bg-amber-950/40 dark:text-amber-100"
    >
      <p className="flex items-start gap-2 text-sm font-bold uppercase tracking-wide">
        <span aria-hidden="true">⚠</span>
        <span>Experimental research accounts · not production validation</span>
      </p>
      <p className="mt-1 text-sm">{bannerText(note)}</p>
    </div>
  );
}

function ExperimentStatusBadge({ info }: { info: ExperimentStatusInfo }) {
  return (
    <StatusPill level={info.level} title={info.detail}>
      {info.label}
    </StatusPill>
  );
}

/** Financial validation status badge; the API code is in the tooltip. Never green (see validationStatus). */
function ValidationBadge({ info }: { info: ValidationInfo }) {
  return (
    <StatusPill level={info.level} title={`${info.detail}${info.code ? ` (API: ${info.code})` : ''}`}>
      {info.label}
    </StatusPill>
  );
}

/**
 * A null metric: the word "unavailable" (never 0, never an estimate), with the reason as tooltip and,
 * unless `showReason` is false, as small text next to / below it.
 */
function Unavailable({ reason, showReason = true, block = true }: { reason: string | null | undefined; showReason?: boolean; block?: boolean }) {
  return (
    <span className={block ? 'inline-flex min-w-0 flex-col' : 'inline'}>
      <span className="text-sm font-normal italic text-zinc-400 dark:text-zinc-500" title={reason ?? UNAVAILABLE_TEXT}>
        {UNAVAILABLE_TEXT}
      </span>
      {showReason && reason ? (
        <span className={`text-[11px] font-normal leading-snug text-zinc-500 dark:text-zinc-400 ${block ? '' : 'ml-1'}`}>
          {block ? reason : `(${reason})`}
        </span>
      ) : null}
    </span>
  );
}

/** A formatted metric, or "unavailable" + reason. Signed kinds get the P&L colour and sign. */
function Val({
  kind,
  value,
  reason,
  unit,
  showReason = true,
  block = true,
}: {
  kind: MetricKind;
  value: unknown;
  reason?: string | null;
  unit?: string;
  showReason?: boolean;
  block?: boolean;
}) {
  const d = displayMetric(kind, value, reason);
  if (d.unavailable) return <Unavailable reason={d.reason} showReason={showReason} block={block} />;
  const body =
    kind === 'signedMoney' ? (
      <Pnl value={value} />
    ) : kind === 'signedPct' ? (
      <Pnl value={value} kind="ratio" />
    ) : (
      <span className="tabular-nums">{d.text}</span>
    );
  return (
    <>
      {body}
      {unit ? <span className="ml-0.5 text-xs font-normal text-zinc-500 dark:text-zinc-400">{unit}</span> : null}
    </>
  );
}

const HEARTBEAT_CLASS: Record<Level, string> = {
  ok: 'text-zinc-500 dark:text-zinc-400',
  info: 'text-zinc-500 dark:text-zinc-400',
  unknown: 'text-zinc-500 dark:text-zinc-400',
  warn: 'font-medium text-amber-700 dark:text-amber-300',
  error: 'font-medium text-red-700 dark:text-red-400',
};

/** Verdict: the leading word as a coloured pill, the explanation as wrapping text. */
function VerdictText({ value }: { value: unknown }) {
  const parts = splitVerdict(value);
  if (parts === null) return <Na />;
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      <StatusPill level={experimentVerdictLevel(value)}>{parts.head}</StatusPill>
      {parts.rest ? <span className="whitespace-normal">{parts.rest}</span> : null}
    </span>
  );
}

function ProgressBar({ p, started }: { p: ObservationProgress; started: boolean }) {
  const pct = p.fraction === null ? null : Math.round(p.fraction * 1000) / 10;
  const text = progressText(p);
  return (
    <div className="min-w-[9rem]">
      <div
        role="progressbar"
        aria-label="Minimum observation period"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct ?? undefined}
        aria-valuetext={text ?? 'unavailable'}
        className="h-2 w-full overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800"
      >
        {pct !== null ? (
          <div className={`h-full rounded-full ${p.reached ? 'bg-[#0aac23]' : 'bg-[#338ced]'}`} style={{ width: `${pct}%` }} />
        ) : null}
      </div>
      <div className="mt-1 tabular-nums">{text ?? (started ? <Na /> : <span className={MUTED}>not started</span>)}</div>
      {p.remaining !== null && p.reached === false ? (
        <div className={`tabular-nums ${MUTED}`}>{formatDays(p.remaining)} to minimum</div>
      ) : null}
    </div>
  );
}

function StrategyList({ list }: { list: StrategyView[] | null }) {
  if (list === null) return <Na />;
  if (list.length === 0) return <span className={MUTED}>none</span>;
  return (
    <ul className="space-y-1">
      {list.map((s, i) => (
        <li key={`${s.id ?? '?'}|${i}`} title={s.params === null ? undefined : `params ${JSON.stringify(s.params)}`}>
          <span className="font-mono">
            {s.family ?? <Na />} / {s.tf ?? <Na />}
          </span>
          <span className={`block ${MUTED}`}>
            regimes:{' '}
            {s.regimes === null ? <Na /> : s.regimes.length === 0 ? 'any' : s.regimes.join(', ')}
          </span>
        </li>
      ))}
    </ul>
  );
}

const MINI_TH = 'whitespace-nowrap border-b border-zinc-200 px-2 py-1 text-left font-medium text-zinc-500 dark:border-zinc-800 dark:text-zinc-400';
const MINI_TD = 'whitespace-nowrap border-b border-zinc-100 px-2 py-1 align-top dark:border-zinc-800/70';

function Collapsible({ summary, children }: { summary: ReactNode; children: ReactNode }) {
  return (
    <details className="min-w-0 rounded-md border border-zinc-200 dark:border-zinc-800">
      <summary className="cursor-pointer select-none px-2 py-1 font-medium">{summary}</summary>
      <div className="overflow-x-auto px-2 pb-2">{children}</div>
    </details>
  );
}

function OpenPositions({ items }: { items: ExperimentPosition[] }) {
  if (items.length === 0) return <p className={`py-1 ${MUTED}`}>No open positions.</p>;
  return (
    <table className="min-w-full border-separate border-spacing-0">
      <thead>
        <tr>
          <th className={MINI_TH}>Pair</th>
          <th className={MINI_TH}>Entry tag</th>
          <th className={MINI_TH}>Opened</th>
          <th className={`${MINI_TH} text-right`}>Open rate</th>
          <th className={`${MINI_TH} text-right`}>Stake (USDT)</th>
        </tr>
      </thead>
      <tbody>
        {items.map((t, i) => (
          <tr key={i}>
            <td className={`${MINI_TD} font-mono`}>
              <Str value={t?.pair} />
            </td>
            <td className={`${MINI_TD} font-mono`}>
              <Str value={t?.enter_tag} />
            </td>
            <td className={MINI_TD}>
              <Time value={t?.open_date} />
            </td>
            <td className={`${MINI_TD} text-right`}>
              <Qty value={t?.open_rate} />
            </td>
            <td className={`${MINI_TD} text-right`}>
              <Money value={t?.stake_amount} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function RecentTrades({ items }: { items: ExperimentTrade[] }) {
  if (items.length === 0) return <p className={`py-1 ${MUTED}`}>No closed trades yet.</p>;
  const newestFirst = [...items].reverse();
  return (
    <table className="min-w-full border-separate border-spacing-0">
      <thead>
        <tr>
          <th className={MINI_TH}>Pair</th>
          <th className={MINI_TH}>Entry tag</th>
          <th className={MINI_TH}>Exit reason</th>
          <th className={MINI_TH}>Opened</th>
          <th className={MINI_TH}>Closed</th>
          <th className={`${MINI_TH} text-right`}>Return</th>
          <th className={`${MINI_TH} text-right`}>P&amp;L (USDT)</th>
        </tr>
      </thead>
      <tbody>
        {newestFirst.map((t, i) => (
          <tr key={i}>
            <td className={`${MINI_TD} font-mono`}>
              <Str value={t?.pair} />
            </td>
            <td className={`${MINI_TD} font-mono`}>
              <Str value={t?.enter_tag} />
            </td>
            <td className={MINI_TD}>
              <Str value={t?.exit_reason} />
            </td>
            <td className={MINI_TD}>
              <Time value={t?.open_date} />
            </td>
            <td className={MINI_TD}>
              <Time value={t?.close_date} />
            </td>
            <td className={`${MINI_TD} text-right`}>
              <Pnl value={t?.close_profit} kind="ratio" />
            </td>
            <td className={`${MINI_TD} text-right`}>
              <Pnl value={t?.close_profit_abs} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Outages({ items }: { items: ExperimentOutage[] }) {
  if (items.length === 0) return <p className={`py-1 ${MUTED}`}>No outage over 15 minutes recorded since start.</p>;
  return (
    <ul className="space-y-0.5 py-1">
      {items.map((o, i) => (
        <li key={i} className="tabular-nums">
          <Time value={o?.from} /> → <Time value={o?.to} /> ({formatHours(o?.hours) ?? <Na />})
        </li>
      ))}
    </ul>
  );
}

function Checkpoints({ items }: { items: CheckpointView[] }) {
  if (items.length === 0) return <p className={`py-1 ${MUTED}`}>No checkpoints reported (the schedule starts with the account).</p>;
  return (
    <table className="min-w-full border-separate border-spacing-0">
      <thead>
        <tr>
          <th className={MINI_TH}>Checkpoint</th>
          <th className={MINI_TH}>Due</th>
          <th className={MINI_TH}>Kind</th>
          <th className={MINI_TH}>Reached</th>
        </tr>
      </thead>
      <tbody>
        {items.map((c, i) => (
          <tr key={`${c.id ?? '?'}|${i}`}>
            <td className={`${MINI_TD} font-mono`}>{c.id ?? <Na />}</td>
            <td className={MINI_TD}>
              <CheckpointDue c={c} />
            </td>
            <td className={MINI_TD}>{c.kind ?? <Na />}</td>
            <td className={MINI_TD}>
              {c.reached === null ? <span className={MUTED}>n/a (recurring)</span> : c.reached ? 'yes' : 'no'}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** A dated checkpoint shows its local time; a trade-count checkpoint shows the API's text. */
function CheckpointDue({ c }: { c: CheckpointView }) {
  if (c.dueTime) return <DateTime date={c.dueTime} />;
  if (c.due) return <span>{c.due}</span>;
  return <Unavailable reason="due date not reported by the API" showReason={false} block={false} />;
}

/** The fixed evidence label every account card carries. */
function SimulatedLabel({ ev }: { ev: AccountEvidence }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      <span
        className="inline-flex items-center gap-1 whitespace-nowrap rounded bg-teal-100 px-1.5 py-0.5 text-[11px] font-bold uppercase tracking-wide text-teal-900 ring-1 ring-inset ring-teal-600/40 dark:bg-teal-950 dark:text-teal-200 dark:ring-teal-400/50"
        title={ev.detail}
      >
        <span aria-hidden="true">△</span>
        {ev.text}
      </span>
      <span className="text-[11px] font-semibold uppercase tracking-wide text-amber-700 dark:text-amber-300">
        {NOT_APPROVED_TEXT}
      </span>
      {!ev.consistent ? (
        <StatusPill level="error" title={ev.detail}>
          API evidence mismatch
        </StatusPill>
      ) : null}
    </span>
  );
}

/** One headline figure of an account. `help` explains the metric (tooltip). */
function AccountTile({
  label,
  help,
  children,
  sub,
  className = '',
}: {
  label: ReactNode;
  help?: string;
  children: ReactNode;
  sub?: ReactNode;
  className?: string;
}) {
  return (
    <div className={`min-w-0 rounded-md border border-zinc-200 px-2.5 py-2 dark:border-zinc-800 ${className}`}>
      <div className="text-xs text-zinc-500 dark:text-zinc-400" title={help}>
        {label}
        {help ? (
          <span aria-hidden="true" className="ml-1 cursor-help text-zinc-400 dark:text-zinc-500">
            ⓘ
          </span>
        ) : null}
      </div>
      <div className="mt-0.5 flex flex-wrap items-baseline gap-x-1 text-base font-semibold leading-tight">{children}</div>
      {sub ? <div className="mt-1 space-y-0.5 text-xs text-zinc-500 dark:text-zinc-400">{sub}</div> : null}
    </div>
  );
}

/** Total equity (as reported, including the reserve) with available / reserved / in-positions lines. */
function BalanceTile({ a }: { a: AccountView }) {
  const b = balanceView(a);
  const line = (label: string, d: typeof b.total, title?: string) => (
    <div className="flex flex-wrap items-baseline gap-x-1.5" title={title}>
      <span>{label}</span>
      {d.unavailable ? (
        <Unavailable reason={d.reason} showReason={false} block={false} />
      ) : (
        <span className="tabular-nums text-zinc-800 dark:text-zinc-100">{d.text}</span>
      )}
    </div>
  );
  return (
    <AccountTile
      className="col-span-2"
      label="Total equity (incl. reserve)"
      help="Virtual starting capital + realized + unrealized P&L, as reported by the API. Includes the reserved balance."
      sub={
        <>
          <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-3">
            {line('Available', b.available, 'free balance the bot can still allocate')}
            {line('Reserved', b.reserved, b.reservedNote)}
            {line('In positions', b.inPositions, 'stake of open positions')}
          </div>
          {!b.reserved.unavailable ? (
            <p className="text-[11px] leading-snug">
              <span className="font-medium">Reserved:</span> {b.reservedNote}
            </p>
          ) : null}
        </>
      }
    >
      {b.total.unavailable ? (
        <Unavailable reason={b.total.reason} />
      ) : (
        <>
          <span className="tabular-nums">{b.total.text}</span>
          <span className="text-xs font-normal text-zinc-500 dark:text-zinc-400">USDT</span>
        </>
      )}
    </AccountTile>
  );
}

function NextCheckpointTile({ a }: { a: AccountView }) {
  const cp = a.nextCheckpoint;
  return (
    <AccountTile
      label="Next evaluation checkpoint"
      help="Next pre-registered checkpoint of the prospective protocol (90-day review or a closed-trade count)."
      sub={
        cp ? (
          <>
            <div>
              due <CheckpointDue c={cp} />
            </div>
            {cp.kind ? <div className="leading-snug">{cp.kind}</div> : null}
          </>
        ) : null
      }
    >
      {cp ? (
        <span className="break-all font-mono text-sm">{cp.id ?? <Unavailable reason="checkpoint id not reported" showReason={false} block={false} />}</span>
      ) : a.started ? (
        <span className={`text-sm font-normal ${MUTED}`}>none pending</span>
      ) : (
        <Unavailable reason={NOT_STARTED_REASON} />
      )}
    </AccountTile>
  );
}

function HeadlineTiles({ a }: { a: AccountView }) {
  const r = (key: string) => reasonFor(a, key);
  const hasCandles = a.candlesEvaluated !== null && a.candlesExpected !== null;
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
      <AccountTile label="Starting capital" help="Virtual balance the account started with (simulated, not real money).">
        <Val kind="money" value={a.virtualBalance} reason={r('virtual_balance_usdt')} unit="USDT virtual" />
      </AccountTile>
      <BalanceTile a={a} />
      <AccountTile
        label="Net P&L"
        help="Realized + unrealized P&L as reported by the API (simulated fills, after simulated fees)."
        sub={
          <div>
            net return <Val kind="signedPct" value={a.netReturn} reason={r('net_return')} showReason={false} block={false} />
          </div>
        }
      >
        <Val kind="signedMoney" value={a.netPnlUsdt} reason={r('net_pnl_usdt')} unit="USDT" />
      </AccountTile>
      <AccountTile
        label="Completed trades"
        help="Closed trades since the start, with wins / losses and currently open positions."
        sub={
          <>
            <div>
              W / L <Val kind="int" value={a.wins} reason={r('wins')} showReason={false} block={false} /> /{' '}
              <Val kind="int" value={a.losses} reason={r('losses')} showReason={false} block={false} />
              {' · '}open{' '}
              {a.openPositions !== null && a.statsUsable ? (
                formatInt(a.openPositions.length)
              ) : (
                <Unavailable reason={reasonFor(a, 'closed_trades') ?? 'not reported by the API'} showReason={false} block={false} />
              )}
            </div>
            {a.significance ? (
              <div className="font-medium leading-snug text-amber-700 dark:text-amber-300">{a.significance}</div>
            ) : null}
          </>
        }
      >
        <Val kind="int" value={a.closedTrades} reason={r('closed_trades')} />
      </AccountTile>
      <AccountTile label="Win rate" help="Winning closed trades / closed trades.">
        <Val kind="pct" value={a.winRate} reason={r('win_rate')} />
      </AccountTile>
      <AccountTile label="Profit factor" help="Gross profit / gross loss of closed trades.">
        <Val kind="num2" value={a.profitFactor} reason={r('profit_factor')} />
      </AccountTile>
      <AccountTile label="Max drawdown" help="Largest peak-to-trough fall of sampled total equity since the start.">
        <Val kind="pct" value={a.maxDrawdown} reason={r('max_drawdown')} />
      </AccountTile>
      <AccountTile
        label="Days running"
        help="Days since the recorded start; the protocol's minimum observation period is 90 days."
        sub={<ProgressBar p={a.progress} started={a.started} />}
      >
        <Val kind="num2" value={a.progress.elapsed} reason={r('days_elapsed')} unit={a.progress.elapsed === null ? undefined : 'd'} />
      </AccountTile>
      <AccountTile
        label="Data coverage"
        help="Share of closed execution candles since the start that the bot evaluated."
        sub={
          hasCandles ? (
            <div>
              {formatInt(a.candlesEvaluated)} / {formatInt(a.candlesExpected)} candles evaluated
              {a.coverageBasis ? <span className="block leading-snug">{a.coverageBasis}</span> : null}
            </div>
          ) : null
        }
      >
        <Val kind="pct" value={a.decisionCoverage} reason={r('decision_coverage')} />
      </AccountTile>
      <AccountTile
        label="Downtime"
        help="Time without a 5-minute equity sample (gaps over 15 minutes) since the start. Reported, never removed."
        sub={
          <div>
            uptime <Val kind="pct" value={a.uptimeFraction} reason={r('uptime_fraction')} showReason={false} block={false} />
          </div>
        }
      >
        <Val kind="hours" value={a.downtimeHours} reason={r('downtime_hours')} />
      </AccountTile>
      <NextCheckpointTile a={a} />
    </div>
  );
}

function Regimes({ a }: { a: AccountView }) {
  if (a.regime === null) return <Unavailable reason="not reported by the API" showReason={false} block={false} />;
  if (a.regime.length === 0) return <span className={MUTED}>no decision recorded yet</span>;
  return (
    <span>
      {a.regime.map((e, i) => (
        <span key={e.pair}>
          {i > 0 ? ' · ' : ''}
          <span className="font-mono">{e.pair}</span> {e.regime ?? <Unavailable reason="regime not reported" showReason={false} block={false} />}
        </span>
      ))}
    </span>
  );
}

function ExecutionQuality({ q, reason }: { q: ExecutionQualityView | null; reason: string | null }) {
  if (q === null) return <Unavailable reason={reason ?? 'not reported by the API'} block={false} />;
  return (
    <span className="space-x-1">
      <span>
        entry slippage{' '}
        <Val kind="num2" value={q.entrySlippageBp} reason={slippageReason(q.entriesMeasured, 'entries')} unit="bp" block={false} />
        {q.entriesMeasured !== null ? <span className={MUTED}> (n={formatInt(q.entriesMeasured)})</span> : null}
      </span>
      <span>·</span>
      <span>
        exit slippage{' '}
        <Val kind="num2" value={q.exitSlippageBp} reason={slippageReason(q.exitsMeasured, 'exits')} unit="bp" block={false} />
        {q.exitsMeasured !== null ? <span className={MUTED}> (n={formatInt(q.exitsMeasured)})</span> : null}
      </span>
      {q.exitReasons && q.exitReasons.length > 0 ? (
        <>
          <span>·</span>
          <span>
            exits by reason:{' '}
            {q.exitReasons.map((x) => `${x.reason} ${x.count === null ? '?' : formatInt(x.count)}`).join(', ')}
          </span>
        </>
      ) : null}
      {q.basis ? <span className={`block ${MUTED}`}>{q.basis}</span> : null}
    </span>
  );
}

/** Secondary figures: fees, unrealized, exposure, regime, execution quality, … */
function SecondaryMetrics({ a }: { a: AccountView }) {
  const r = (key: string) => reasonFor(a, key);
  const items: Array<[string, ReactNode, string?]> = [
    ['Fees', <Val kind="money" value={a.feesUsdt} reason={r('fees_usdt')} unit="USDT" block={false} />, 'simulated fees of closed and open trades'],
    ['Unrealized P&L', <Val kind="signedMoney" value={a.unrealizedUsdt} reason={r('unrealized_usdt')} unit="USDT" block={false} />],
    ['Realized P&L', <Val kind="signedMoney" value={a.realizedUsdt} reason={r('realized_usdt')} unit="USDT" block={false} />],
    ['Exposure', <Val kind="pct" value={a.exposureFraction} reason={r('exposure_fraction')} block={false} />, 'share of time since the start with at least one open position'],
    ['Expectancy', <Val kind="signedMoney" value={a.expectancyUsdt} reason={r('expectancy_usdt')} unit="USDT / trade" block={false} />],
    ['Tradable equity', <Val kind="money" value={a.tradableEquity} reason={r('tradable_equity_usdt')} unit="USDT" block={false} />, 'risk-engine basis: total equity minus the reserve'],
    ['Per-trade Sharpe', <Val kind="num2" value={a.perTradeSharpe} reason={r('per_trade_sharpe')} block={false} />],
    ['Daily Sharpe (annualized)', <Val kind="num2" value={a.dailySharpe} reason={r('daily_sharpe_annualized')} block={false} />],
    ['Regime', <Regimes a={a} />, 'latest market regime per pair as seen by this account'],
  ];
  return (
    <div className="space-y-1.5 text-xs">
      <dl className="grid gap-x-6 gap-y-1 sm:grid-cols-2 xl:grid-cols-3">
        {items.map(([label, value, help]) => (
          <div key={label} className="flex min-w-0 flex-wrap items-baseline gap-x-1.5">
            <dt className={MUTED} title={help}>
              {label}:
            </dt>
            <dd className="min-w-0 break-words">{value}</dd>
          </div>
        ))}
      </dl>
      <div className="flex min-w-0 flex-wrap items-baseline gap-x-1.5">
        <span className={MUTED} title="fill vs requested price, positive = adverse">
          Execution quality:
        </span>
        <ExecutionQuality q={a.executionQuality} reason={a.statsUsable ? null : reasonFor(a, 'closed_trades')} />
      </div>
    </div>
  );
}

/** The API's own time-to-evidence estimate, clearly marked as an estimate (never a result). */
function TimeToEvidence({ t }: { t: TimeToEvidenceView }) {
  return (
    <div className="rounded-md border border-dashed border-zinc-400/70 px-2.5 py-2 text-xs dark:border-zinc-600">
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill level="unknown" title="Projection from the historical (backtest) trade frequency. Not an observed forward result.">
          ESTIMATE
        </StatusPill>
        <span className="font-semibold">Time to evidence</span>
        <span className={MUTED}>{TIME_TO_EVIDENCE_LABEL}</span>
      </div>
      <dl className="mt-1 flex flex-wrap gap-x-6 gap-y-1">
        <div className="flex flex-wrap gap-x-1">
          <dt className={MUTED}>expected closed trades / month:</dt>
          <dd>
            <Val kind="num2" value={t.tradesPerMonth} reason="not in the estimate" showReason={false} block={false} />
          </dd>
        </div>
        <div className="flex flex-wrap gap-x-1">
          <dt className={MUTED}>months to 30 trades:</dt>
          <dd>
            <Val kind="num2" value={t.monthsTo30} reason="not in the estimate" showReason={false} block={false} />
          </dd>
        </div>
        <div className="flex flex-wrap gap-x-1">
          <dt className={MUTED}>months to 200 trades:</dt>
          <dd>
            <Val kind="num2" value={t.monthsTo200} reason="not in the estimate" showReason={false} block={false} />
          </dd>
        </div>
      </dl>
      {t.assumption ? <p className={`mt-1 ${MUTED}`}>Assumption: {t.assumption}</p> : null}
    </div>
  );
}

/** Strategies, integrity, risk flags, errors and the collapsible lists of an account. */
function AccountDetails({ a }: { a: AccountView }) {
  return (
    <div className="space-y-2 text-xs">
      <div className="flex flex-wrap items-start gap-x-6 gap-y-1">
        <div className="min-w-[12rem]">
          <span className={MUTED}>Strategies (family / TF):</span>
          <StrategyList list={a.strategies} />
        </div>
        <span className="inline-flex flex-wrap items-center gap-1">
          <span className={MUTED}>Config integrity:</span>
          <StatusPill level={a.integrity.level}>{a.integrity.label}</StatusPill>
          {a.integrity.issues.length > 0 ? <span>{a.integrity.issues.join(' ')}</span> : null}
        </span>
      </div>
      {a.errors.length > 0 ? (
        <div className="rounded-md border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
          <p className="font-semibold">
            The API reported problems for this account; its balances and trade statistics are shown as unavailable:
          </p>
          <ul className="mt-0.5 list-inside list-disc">
            {a.errors.map((e, i) => (
              <li key={i} className="break-words">
                {e}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <span>
          Kill switch: <YesNo value={a.killSwitch} yes="engaged" no="clear" yesLevel="error" noLevel="ok" />
        </span>
        <span>
          Halts:{' '}
          {a.halts === null ? <Na /> : a.halts.length === 0 ? 'none' : <span className="font-mono">{a.halts.join(', ')}</span>}
        </span>
        <span>
          Process blocks:{' '}
          {a.processBlocks === null ? (
            <Na />
          ) : a.processBlocks.length === 0 ? (
            'none'
          ) : (
            <span className="font-mono">{a.processBlocks.join(', ')}</span>
          )}
        </span>
        {a.configHash ? (
          <span className={`font-mono ${MUTED}`} title={`config hash ${a.configHash}`}>
            config {a.configHash.slice(0, 12)}…
          </span>
        ) : null}
      </div>
      <div className="grid items-start gap-2 md:grid-cols-2 xl:grid-cols-4">
        <Collapsible summary={<>Open positions ({a.openPositions === null ? '—' : a.openPositions.length})</>}>
          {a.openPositions === null ? <Na /> : <OpenPositions items={a.openPositions} />}
        </Collapsible>
        <Collapsible
          summary={<>Recent closed trades ({a.recentTrades === null ? '—' : a.recentTrades.length}, newest first)</>}
        >
          {a.recentTrades === null ? <Na /> : <RecentTrades items={a.recentTrades} />}
        </Collapsible>
        <Collapsible summary={<>Outages ({a.outages === null ? '—' : a.outages.length})</>}>
          {a.outages === null ? <Na /> : <Outages items={a.outages} />}
        </Collapsible>
        <Collapsible summary={<>Checkpoints ({a.checkpoints === null ? '—' : a.checkpoints.length})</>}>
          {a.checkpoints === null ? <Na /> : <Checkpoints items={a.checkpoints} />}
        </Collapsible>
      </div>
    </div>
  );
}

function AccountCard({ a }: { a: AccountView }) {
  const heartbeat = formatDuration(a.heartbeatAgeS);
  const name = a.label ?? a.id ?? 'experiment account';
  return (
    <article aria-label={`Experiment account ${name}`} className="space-y-2.5 rounded-lg border border-zinc-200 p-3 dark:border-zinc-800">
      <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1 basis-72">
          <h3 className="text-sm font-semibold leading-snug">
            {a.label ?? <Unavailable reason="strategy name not reported by the API" showReason={false} block={false} />}
          </h3>
          <div className={`mt-0.5 flex flex-wrap items-center gap-x-3 text-xs ${MUTED}`}>
            <span className="font-mono">{a.id ?? 'id unavailable'}</span>
            <span>
              version <span className="font-mono text-zinc-800 dark:text-zinc-100">{a.version ?? UNAVAILABLE_TEXT}</span>
            </span>
            <span>started {a.startedAt ? <Time value={a.startedAt} /> : 'not yet'}</span>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <SimulatedLabel ev={a.evidence} />
          <ExperimentStatusBadge info={a.status} />
          <span className={`text-xs ${HEARTBEAT_CLASS[heartbeatLevel(a.heartbeatAgeS)]}`} title="age of the account's last heartbeat">
            heartbeat {heartbeat === null ? UNAVAILABLE_TEXT : `${heartbeat} ago`}
          </span>
        </div>
      </header>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 rounded-md bg-zinc-50 px-2.5 py-1.5 text-xs dark:bg-zinc-950/40">
        <span className="font-medium">Financial validation:</span>
        <ValidationBadge info={a.validation} />
        {/* The verdict adds nothing when it only repeats the badge (e.g. "not started"). */}
        {a.verdict !== null && a.verdict.trim().toLowerCase() === a.validation.label.toLowerCase() ? null : (
          <VerdictText value={a.verdict} />
        )}
      </div>
      <HeadlineTiles a={a} />
      <SecondaryMetrics a={a} />
      {a.timeToEvidence ? <TimeToEvidence t={a.timeToEvidence} /> : null}
      <AccountDetails a={a} />
    </article>
  );
}

function AccountsBody({ d }: { d: ExperimentsV3 }) {
  const list = Array.isArray(d.experiments) ? d.experiments : null;
  if (list === null) {
    return (
      <p className="text-sm">
        Experiment accounts: <Unavailable reason="the API sent no experiments list" block={false} />
      </p>
    );
  }
  if (list.length === 0) {
    return <EmptyState>No experiment accounts are configured yet (config/experiments/EXP_*/MANIFEST.json).</EmptyState>;
  }
  const views = list.map(accountView);
  const protocol = typeof d.protocol === 'string' && d.protocol.trim() ? d.protocol : null;
  return (
    <div className="space-y-3">
      {views.map((a, i) => (
        <AccountCard key={`${a.id ?? '?'}|${i}`} a={a} />
      ))}
      <p className={`text-xs ${MUTED}`}>
        Each account is a separate dry-run bot with simulated fills on a virtual balance: experimental paper trading, not
        approved validation. Figures are shown exactly as the API reports them; "unavailable" means the API reported no
        value (its reason is shown), nothing is estimated here. Balances and trade statistics stay unavailable until the
        account has started and while its response lists errors, because the backend reports placeholders (such as 0 or
        the starting balance) then.
        {protocol ? (
          <>
            {' '}
            Pre-registered protocol: <code>{protocol}</code>.
          </>
        ) : null}
      </p>
    </div>
  );
}

function MetricValue({ m }: { m: Metric }) {
  if (formatMetric(m.kind, m.value) === null) return <Unavailable reason={m.title} />;
  switch (m.kind) {
    case 'time':
      return <Time value={m.value} />;
    case 'verdict':
      return <VerdictText value={m.value} />;
    case 'status':
      return <ExperimentStatusBadge info={experimentStatus(m.value)} />;
    case 'validation':
      return <ValidationBadge info={validationStatus(m.value)} />;
    case 'yesno':
      return <YesNo value={m.value} yes="yes" no="no" yesLevel="ok" noLevel="error" />;
    case 'signedMoney':
      return <Pnl value={m.value} />;
    case 'signedPct':
      return <Pnl value={m.value} kind="ratio" />;
    default: {
      const s = formatMetric(m.kind, m.value) ?? '';
      return m.kind === 'code' ? <code className="break-all">{s}</code> : <span className="tabular-nums">{s}</span>;
    }
  }
}

function MetricList({ metrics }: { metrics: Metric[] }) {
  return (
    <dl className="grid grid-cols-[minmax(0,auto)_minmax(0,1fr)] gap-x-2 gap-y-0.5">
      {metrics.map((m) => (
        <div key={m.label} className="contents">
          <dt className={MUTED}>{m.label}</dt>
          <dd className="min-w-0 break-words">
            <MetricValue m={m} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

function FailedChecks({ checks }: { checks: unknown }) {
  const failed = failedChecks(checks);
  return (
    <div>
      <span className={MUTED}>Failed checks: </span>
      {failed === null ? (
        <Na />
      ) : failed.length === 0 ? (
        'none'
      ) : (
        failed.map((k) => (
          <code
            key={k}
            className="mr-1 inline-block rounded bg-red-50 px-1 text-red-800 ring-1 ring-inset ring-red-600/25 dark:bg-red-950/60 dark:text-red-300 dark:ring-red-400/30"
          >
            {k}
          </code>
        ))
      )}
    </div>
  );
}

function EvidenceCellView({ evKey, value, accountErrors }: { evKey: string; value: unknown; accountErrors: unknown }) {
  const cell = evidenceCell(value);
  if (!cell.available) {
    return (
      <div className="space-y-1">
        <StatusPill level="unknown">unavailable</StatusPill>
        {cell.status ? <div className="font-medium">{cell.status}</div> : null}
        <p className={MUTED}>{cell.reason}</p>
      </div>
    );
  }
  const metrics = cellMetrics(evKey, cell.data, accountErrors);
  if (metrics === null) {
    return <JsonValue value={Object.fromEntries(Object.entries(cell.data).filter(([k]) => k !== 'available'))} />;
  }
  const source = evKey === 'historical_backtest' && typeof cell.data.source === 'string' ? cell.data.source : null;
  return (
    <div className="space-y-1.5">
      {evKey === 'experimental_paper' ? (
        <p className="text-[10px] font-bold uppercase tracking-wide text-teal-700 dark:text-teal-300">
          Simulated · {NOT_APPROVED_TEXT}
        </p>
      ) : null}
      {evKey === 'exchange_testnet' ? (
        <p className={`text-[10px] ${MUTED}`}>Exchange execution checks only; says nothing about strategy profitability.</p>
      ) : null}
      <MetricList metrics={metrics} />
      {evKey === 'historical_backtest' ? <FailedChecks checks={cell.data.checks} /> : null}
      {source ? <div className={`break-all font-mono text-[10px] ${MUTED}`}>{source}</div> : null}
    </div>
  );
}

/** Fixed column widths keep every evidence column readable; the paper cell has the longest labels. */
function colWidth(key: string): string {
  return key === 'experimental_paper' ? 'w-[15.5rem]' : 'w-[13rem]';
}

function rowField(row: ComparisonRow, key: string): unknown {
  return row && typeof row === 'object' ? row[key] : undefined;
}

function ComparisonBody({ c, accounts }: { c: ComparisonV3; accounts: unknown }) {
  const rows = Array.isArray(c.rows) ? c.rows : null;
  const cols = evidenceColumns(c.labels, c.rows);
  const errorsById = errorsByExperiment(accounts);
  const note = typeof c.note === 'string' && c.note.trim() ? c.note : null;
  const missingLabels = cols.filter((col) => !col.fromApi);
  return (
    <div className="space-y-3">
      <Callout tone="info" title="Each column is a separate kind of evidence">
        {note ?? 'Numbers are never combined across columns. Unavailable evidence is shown with its reason.'}
      </Callout>
      {missingLabels.length > 0 ? (
        <Callout tone="warn" title="The API sent no label for some evidence types">
          Their columns are headed by the dashboard's category name (or the raw key):{' '}
          {missingLabels.map((col) => col.key).join(', ')}.
        </Callout>
      ) : null}
      {rows === null ? (
        <p className="text-sm">
          Comparison rows: <Na />
        </p>
      ) : rows.length === 0 ? (
        <EmptyState>No research candidates to compare yet.</EmptyState>
      ) : cols.length === 0 ? (
        <EmptyState>The API reported no evidence types (empty labels).</EmptyState>
      ) : (
        <TableWrap maxHeight="max-h-[56rem]">
          <colgroup>
            <col />
            {cols.map((col) => (
              <col key={col.key} />
            ))}
          </colgroup>
          <thead>
            <tr>
              <th scope="col" className={TH}>
                Candidate
              </th>
              {cols.map((col) => {
                const info = evidenceInfo(col.key);
                return (
                  <th
                    key={col.key}
                    scope="col"
                    className={`${TH_WRAP} border-l border-l-zinc-200 align-bottom dark:border-l-zinc-800`}
                  >
                    <span className={`block space-y-1 ${colWidth(col.key)}`}>
                      {info.kind !== 'unknown' ? (
                        <span className="block">
                          <EvidenceBadge info={info} compact />
                        </span>
                      ) : null}
                      <span className="block text-zinc-800 dark:text-zinc-100">{col.label}</span>
                      <code className="block text-[10px] font-normal">{col.key}</code>
                    </span>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => {
              const candidate = rowField(row, 'candidate');
              const name = rowField(row, 'name');
              return (
                <tr key={`${typeof candidate === 'string' ? candidate : '?'}|${i}`}>
                  <th scope="row" className={`${TD_WRAP} min-w-[9rem] text-left font-normal`}>
                    <div className="font-mono font-semibold">
                      <Str value={candidate} />
                    </div>
                    {typeof name === 'string' && name !== candidate ? <div className={MUTED}>{name}</div> : null}
                  </th>
                  {cols.map((col) => {
                    const value = rowField(row, col.key);
                    const expId =
                      col.key === 'experimental_paper' && value && typeof value === 'object'
                        ? (value as Record<string, unknown>).experiment_id
                        : null;
                    return (
                      <td
                        key={col.key}
                        className={`${TD_WRAP} border-l border-l-zinc-200 dark:border-l-zinc-800`}
                      >
                        <div className={colWidth(col.key)}>
                          <EvidenceCellView
                            evKey={col.key}
                            value={value}
                            accountErrors={typeof expId === 'string' ? errorsById.get(expId) : undefined}
                          />
                        </div>
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </TableWrap>
      )}
    </div>
  );
}

export function ExperimentsPage({ state }: { state: DashboardState }) {
  const exp = state.experiments;
  const cmp = state.comparison;
  return (
    <div className="space-y-3">
      <ExperimentalBanner note={exp.data?.note} />
      <Panel
        title="Forward experiment accounts"
        slot={exp}
        endpoint={ENDPOINTS.experiments}
        badge={(d) => <Evidence value={d.evidence} mode={d.mode} />}
        right={(d) => (
          <span>
            generated <Time value={d.generated_at} />
          </span>
        )}
      >
        {(d) => <AccountsBody d={d} />}
      </Panel>
      <Panel
        title="Evidence comparison"
        slot={cmp}
        endpoint={ENDPOINTS.comparison}
        right={(c) => <span>{Array.isArray(c.rows) ? `${c.rows.length} candidates` : 'candidates —'}</span>}
      >
        {(c) => <ComparisonBody c={c} accounts={exp.data?.experiments} />}
      </Panel>
    </div>
  );
}
