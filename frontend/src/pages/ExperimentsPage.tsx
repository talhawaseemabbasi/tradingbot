import { Fragment, type ReactNode } from 'react';
import type { ComparisonRow, ComparisonV3, ExperimentOutage, ExperimentPosition, ExperimentTrade, ExperimentsV3 } from '../api';
import {
  accountView,
  bannerText,
  cellMetrics,
  errorsByExperiment,
  evidenceCell,
  evidenceColumns,
  experimentStatus,
  experimentVerdictLevel,
  failedChecks,
  formatDays,
  formatMetric,
  progressText,
  splitVerdict,
  type AccountView,
  type ExperimentStatusInfo,
  type Metric,
  type ObservationProgress,
  type StrategyView,
} from '../experiments';
import { formatDuration, formatHours, heartbeatLevel, type Level } from '../format';
import { ENDPOINTS } from '../routing';
import type { DashboardState } from '../useDashboard';
import { Evidence } from '../components/Badges';
import {
  Callout,
  EmptyState,
  Int,
  Money,
  Na,
  Num,
  Pct,
  Pnl,
  Qty,
  StatusPill,
  Str,
  TD,
  TD_NUM,
  TH,
  TH_NUM,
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

/** Second row under each account: errors, risk flags and the collapsible lists. */
function AccountDetails({ a }: { a: AccountView }) {
  return (
    <div className="sticky left-3 max-w-[min(72rem,calc(100vw-5rem))] space-y-2 whitespace-normal">
      <div className="flex flex-wrap items-start gap-x-6 gap-y-1">
        <span className="inline-flex flex-wrap items-center gap-1">
          <span className={MUTED}>Verdict:</span> <VerdictText value={a.verdict} />
        </span>
        <span className="inline-flex flex-wrap items-center gap-1">
          <span className={MUTED}>Config integrity:</span>
          <StatusPill level={a.integrity.level}>{a.integrity.label}</StatusPill>
          {a.integrity.issues.length > 0 ? <span>{a.integrity.issues.join(' ')}</span> : null}
        </span>
      </div>
      {a.errors.length > 0 ? (
        <div className="rounded-md border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
          <p className="font-semibold">The API reported problems for this account; trade statistics are shown as —:</p>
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
        <span className={MUTED}>
          Expectancy <Pnl value={a.expectancyUsdt} /> USDT / trade
        </span>
        {a.configHash ? (
          <span className={`font-mono ${MUTED}`} title={`config hash ${a.configHash}`}>
            config {a.configHash.slice(0, 12)}…
          </span>
        ) : null}
      </div>
      <div className="grid items-start gap-2 md:grid-cols-3">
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
      </div>
    </div>
  );
}

const ACCOUNT_COLUMNS = 13;

function AccountRow({ a }: { a: AccountView }) {
  const heartbeat = formatDuration(a.heartbeatAgeS);
  return (
    <tr>
      <td className={TD}>
        <div className="font-mono font-semibold">{a.id ?? <Na />}</div>
        <div className={MUTED}>
          <Money value={a.virtualBalance} /> USDT virtual
        </div>
      </td>
      <td className={TD}>
        <ExperimentStatusBadge info={a.status} />
        <div className={`mt-1 ${HEARTBEAT_CLASS[heartbeatLevel(a.heartbeatAgeS)]}`} title="age of the account's last heartbeat">
          heartbeat {heartbeat === null ? <Na /> : `${heartbeat} ago`}
        </div>
      </td>
      <td className={`${TD} min-w-[9rem]`}>
        <StrategyList list={a.strategies} />
      </td>
      <td className={TD}>
        <div className={`mb-1 ${MUTED}`}>
          started <Time value={a.startedAt} />
        </div>
        <ProgressBar p={a.progress} started={a.started} />
      </td>
      <td className={TD_NUM}>
        <Int value={a.closedTrades} />
        <div className={MUTED}>
          W / L <Int value={a.wins} /> / <Int value={a.losses} />
        </div>
        {a.significance ? (
          <div className="ml-auto mt-1 w-[9rem] whitespace-normal text-left text-[11px] font-medium text-amber-700 dark:text-amber-300">
            <span aria-hidden="true">! </span>
            {a.significance}
          </div>
        ) : null}
      </td>
      <td className={TD_NUM}>
        <Int value={a.openPositions === null ? null : a.openPositions.length} />
      </td>
      <td className={TD_NUM}>
        <Pct value={a.winRate} />
      </td>
      <td className={TD_NUM} title="gross profit ÷ gross loss (— when there is no losing trade)">
        <Num value={a.profitFactor} />
      </td>
      <td className={TD_NUM}>
        <div>
          <Pnl value={a.realizedUsdt} />
        </div>
        <div>
          <Pnl value={a.realizedReturn} kind="ratio" />
        </div>
      </td>
      <td className={TD_NUM}>
        <Money value={a.equity} />
        <div className={MUTED}>
          unreal. <Pnl value={a.unrealizedUsdt} />
        </div>
      </td>
      <td className={TD_NUM}>
        <div title="from equity samples (includes unrealized P&L)">
          <Pct value={a.maxDrawdownSampled} /> <span className={MUTED}>sampled</span>
        </div>
        <div title="from closed-trade P&L only">
          <Pct value={a.maxDrawdownRealized} /> <span className={MUTED}>realized</span>
        </div>
      </td>
      <td className={TD_NUM}>
        <Money value={a.feesUsdt} />
      </td>
      <td className={TD_NUM}>
        <div>{formatHours(a.downtimeHours) ?? <Na />}</div>
        <div className={MUTED}>
          uptime <Pct value={a.uptimeFraction} />
        </div>
      </td>
    </tr>
  );
}

function AccountsBody({ d }: { d: ExperimentsV3 }) {
  const list = Array.isArray(d.experiments) ? d.experiments : null;
  if (list === null) {
    return (
      <p className="text-sm">
        Experiment accounts: <Na />
      </p>
    );
  }
  if (list.length === 0) {
    return <EmptyState>No experiment accounts are configured yet (config/experiments/EXP_*/MANIFEST.json).</EmptyState>;
  }
  const views = list.map(accountView);
  return (
    <div className="space-y-2">
      <TableWrap maxHeight="max-h-[56rem]">
        <thead>
          <tr>
            <th className={TH}>Account</th>
            <th className={TH}>Status</th>
            <th className={TH}>Strategies (family / TF)</th>
            <th className={TH}>Minimum observation</th>
            <th className={TH_NUM}>Closed trades</th>
            <th className={TH_NUM}>Open</th>
            <th className={TH_NUM}>Win rate</th>
            <th className={TH_NUM}>Profit factor</th>
            <th className={TH_NUM}>Net realized</th>
            <th className={TH_NUM}>Equity (USDT)</th>
            <th className={TH_NUM}>Max drawdown</th>
            <th className={TH_NUM}>Fees (USDT)</th>
            <th className={TH_NUM}>Downtime</th>
          </tr>
        </thead>
        <tbody>
          {views.map((a, i) => (
            <Fragment key={`${a.id ?? '?'}|${i}`}>
              <AccountRow a={a} />
              <tr>
                <td
                  colSpan={ACCOUNT_COLUMNS}
                  className={`${TD} border-b-zinc-300 bg-zinc-50/70 dark:border-b-zinc-700 dark:bg-zinc-950/30`}
                >
                  <AccountDetails a={a} />
                </td>
              </tr>
            </Fragment>
          ))}
        </tbody>
      </TableWrap>
      <p className={`text-xs ${MUTED}`}>
        Each account is a separate dry-run bot with simulated fills. Trade statistics are shown as — until the account has
        started and its response lists no errors (the backend reports 0 for an empty trade history). Max drawdown
        "sampled" comes from 5-minute equity samples (including unrealized P&amp;L); "realized" from closed trades only.
      </p>
    </div>
  );
}

function MetricValue({ m }: { m: Metric }) {
  switch (m.kind) {
    case 'time':
      return <Time value={m.value} />;
    case 'verdict':
      return <VerdictText value={m.value} />;
    case 'status':
      return formatMetric(m.kind, m.value) === null ? <Na /> : <ExperimentStatusBadge info={experimentStatus(m.value)} />;
    case 'signedMoney':
      return <Pnl value={m.value} />;
    case 'signedPct':
      return <Pnl value={m.value} kind="ratio" />;
    default: {
      const s = formatMetric(m.kind, m.value);
      if (s === null) return <Na />;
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
          <dd className="min-w-0 break-words" title={m.title}>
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
          Their columns are headed by the raw key: {missingLabels.map((col) => col.key).join(', ')}.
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
              {cols.map((col) => (
                <th
                  key={col.key}
                  scope="col"
                  className={`${TH} border-l border-l-zinc-200 align-bottom dark:border-l-zinc-800`}
                >
                  <span className={`block whitespace-normal text-zinc-800 dark:text-zinc-100 ${colWidth(col.key)}`}>{col.label}</span>
                  <code className="text-[10px] font-normal">{col.key}</code>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => {
              const candidate = rowField(row, 'candidate');
              const name = rowField(row, 'name');
              return (
                <tr key={`${typeof candidate === 'string' ? candidate : '?'}|${i}`}>
                  <th scope="row" className={`${TD} text-left font-normal`}>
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
                        className={`${TD} border-l border-l-zinc-200 dark:border-l-zinc-800`}
                      >
                        <div className={`whitespace-normal ${colWidth(col.key)}`}>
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
