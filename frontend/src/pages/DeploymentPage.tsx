import type { ReactNode } from 'react';
import type { DeploymentV2, PaperEvidence, PeriodSummary, ReportsV2 } from '../api';
import { formatNumber, isFiniteNumber } from '../format';
import { eligibilityLevel, evidenceInfo } from '../labels';
import { ENDPOINTS } from '../routing';
import type { DashboardState } from '../useDashboard';
import { Evidence, EvidenceBadge, VerdictPill } from '../components/Badges';
import {
  Cli,
  EmptyState,
  Int,
  KV,
  Money,
  Na,
  Num,
  Pct,
  Pnl,
  StatusPill,
  SubHeading,
  TD,
  TD_WRAP,
  TD_NUM,
  TH,
  TH_NUM,
  TableWrap,
  Tile,
  Time,
  YesNo,
} from '../components/Display';
import { JsonValue } from '../components/JsonView';
import { Panel } from '../components/Panel';

function obj(v: unknown): Record<string, unknown> | null {
  return v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
}

function EligibilityBody({ d }: { d: DeploymentV2 }) {
  const level = eligibilityLevel(d.live_eligibility);
  const outstanding = Array.isArray(d.outstanding) ? d.outstanding : null;
  const text = typeof d.live_eligibility === 'string' && d.live_eligibility.trim() ? d.live_eligibility : null;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <span
          className={`inline-flex items-center gap-2 rounded-md px-3 py-1.5 text-base font-bold tracking-wide ring-1 ring-inset ${
            level === 'ok'
              ? 'bg-emerald-50 text-emerald-800 ring-emerald-600/40 dark:bg-emerald-950/60 dark:text-emerald-300'
              : level === 'error'
                ? 'bg-red-50 text-red-800 ring-red-600/40 dark:bg-red-950/60 dark:text-red-300'
                : 'bg-zinc-100 text-zinc-700 ring-zinc-500/40 dark:bg-zinc-800 dark:text-zinc-200'
          }`}
        >
          <span aria-hidden="true">{level === 'ok' ? '✓' : level === 'error' ? '✕' : '?'}</span>
          Live: {text ?? 'eligibility unavailable'}
        </span>
        <span className="text-sm">
          Live config file present: <YesNo value={d.live_configured} yes="yes" no="no" yesLevel="warn" noLevel="ok" />
        </span>
      </div>
      <div>
        <SubHeading>Outstanding requirements</SubHeading>
        {outstanding === null ? (
          <p className="text-sm">
            <Na />
          </p>
        ) : outstanding.length === 0 ? (
          <EmptyState>No outstanding requirements reported.</EmptyState>
        ) : (
          <ol className="list-inside list-decimal space-y-1 text-sm">
            {outstanding.map((o, i) => (
              <li key={i} className="break-words">
                {typeof o === 'string' ? o : JSON.stringify(o)}
              </li>
            ))}
          </ol>
        )}
      </div>
      <p className="text-xs text-zinc-500 dark:text-zinc-400">
        Live trading can only be enabled on the host, after every requirement passes. Check with <Cli>make live-check</Cli>.
        This dashboard cannot enable it.
      </p>
    </div>
  );
}

function VerdictsBody({ d }: { d: DeploymentV2 }) {
  const verdicts = obj(d.verdicts);
  const backtesting = obj(d.backtesting);
  const stress = obj(d.stress_testing);
  return (
    <div className="space-y-3 rounded-md border border-dashed border-violet-400/60 p-3">
      <EvidenceBadge info={evidenceInfo('backtest')} />
      {verdicts === null ? (
        <p className="text-sm">
          Verdicts: <Na />
        </p>
      ) : Object.keys(verdicts).length === 0 ? (
        <EmptyState>No validation verdicts reported yet (the validation gate has not produced a result).</EmptyState>
      ) : (
        <TableWrap>
          <thead>
            <tr>
              <th className={TH}>Check</th>
              <th className={TH}>Verdict</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(verdicts)
              .sort(([a], [b]) => a.localeCompare(b))
              .map(([name, v]) => (
                <tr key={name}>
                  <td className={`${TD_WRAP} font-mono`}>{name}</td>
                  <td className={TD}>
                    <VerdictPill value={v} />
                  </td>
                </tr>
              ))}
          </tbody>
        </TableWrap>
      )}
      <KV
        rows={[
          ['Backtesting status', backtesting ? <JsonValue value={backtesting.status} /> : <Na />],
          [
            'Stress testing',
            stress ? (
              <YesNo value={stress.available} yes="results available" no="no results" noLevel="warn" />
            ) : (
              <Na />
            ),
          ],
        ]}
      />
    </div>
  );
}

function ResearchBody({ d }: { d: DeploymentV2 }) {
  const research = obj(d.research);
  return (
    <div className="space-y-2 rounded-md border border-dashed border-violet-400/60 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <EvidenceBadge info={evidenceInfo('backtest')} />
        <span className="text-xs text-zinc-500 dark:text-zinc-400">not account performance</span>
      </div>
      {research === null ? (
        <p className="text-sm">
          <Na />
        </p>
      ) : Object.keys(research).length === 0 ? (
        <EmptyState>No research summary reported.</EmptyState>
      ) : (
        <JsonValue value={research} />
      )}
    </div>
  );
}

/** Stages of /api/v2/deployment `evidence_labels`, named with the UI's evidence categories. */
const LADDER: Array<{ key: string; label: string }> = [
  { key: 'research', label: evidenceInfo('backtest').short },
  { key: 'paper', label: evidenceInfo('paper').short },
  { key: 'testnet', label: evidenceInfo('exchange_testnet').short },
  { key: 'live', label: evidenceInfo('real_money').short },
];

function EvidenceLadder({ d }: { d: DeploymentV2 }) {
  const labels = obj(d.evidence_labels);
  if (labels === null) {
    return (
      <p className="text-sm">
        <Na />
      </p>
    );
  }
  const known = new Set(LADDER.map((l) => l.key));
  const extra = Object.keys(labels).filter((k) => !known.has(k));
  return (
    <div className="space-y-2">
      <KV
        rows={[
          ...LADDER.map(({ key, label }): [ReactNode, ReactNode] => [
            label,
            typeof labels[key] === 'string' && (labels[key] as string).trim() ? (
              <span className="font-medium">{labels[key] as string}</span>
            ) : (
              <Na />
            ),
          ]),
          ...extra.map((k): [ReactNode, ReactNode] => [<code className="text-xs">{k}</code>, <JsonValue value={labels[k]} />]),
        ]}
      />
      <p className="text-xs text-zinc-500 dark:text-zinc-400">
        What each stage of evidence consists of, as reported by the API. Only real-money trading would use real money.
      </p>
    </div>
  );
}

function PaperBody({ p }: { p: PaperEvidence | null }) {
  if (p === null || typeof p !== 'object') {
    return (
      <EmptyState>
        No paper evidence report yet. It is produced on the host with <Cli>make paper-report</Cli>.
      </EmptyState>
    );
  }
  const outages = Array.isArray(p.outages_over_1h) ? p.outages_over_1h.length : null;
  const critical = Array.isArray(p.critical_events) ? p.critical_events.length : null;
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Tile label="Continuous days" value={<Num value={p.continuous_days} />} title="longest run without a gap over 1 h" />
        <Tile label="Span (days)" value={<Num value={p.span_days} />} title="first to last equity sample" />
        <Tile label="Equity first → last" value={<span className="text-sm"><Money value={p.equity_first} /> → <Money value={p.equity_last} /></span>} unit="USDT" />
        <Tile label="Max drawdown (sampled)" value={<Pct value={p.max_drawdown_sampled} />} />
      </div>
      <KV
        rows={[
          ['First sample', <Time value={p.first_sample} />],
          ['Last sample', <Time value={p.last_sample} />],
          ['Outages over 1 h', <Int value={outages} />],
          ['Critical events', <Int value={critical} />],
          [
            'Unresolved incidents',
            <YesNo value={p.unresolved_incidents} yes="yes" no="none" yesLevel="error" noLevel="ok" />,
          ],
          ['Report generated', <Time value={p.generated_at} />],
        ]}
      />
      {typeof p.note === 'string' && p.note ? (
        <p className="text-xs text-zinc-500 dark:text-zinc-400">{p.note}</p>
      ) : null}
    </div>
  );
}

function SecurityBody({ d }: { d: DeploymentV2 }) {
  const sec = obj(d.security);
  if (sec === null) {
    return (
      <p className="text-sm">
        <Na />
      </p>
    );
  }
  if (Object.keys(sec).length === 0) return <EmptyState>No security status report available.</EmptyState>;
  return <JsonValue value={sec} />;
}

function text(v: unknown): ReactNode {
  if (typeof v === 'string' && v.trim()) return v;
  if (isFiniteNumber(v)) return formatNumber(v, 0);
  return <Na />;
}

function SummariesBody({ r }: { r: ReportsV2 }) {
  const word = evidenceInfo(r.evidence).kind === 'live' ? 'live' : evidenceInfo(r.evidence).kind === 'paper' ? 'paper' : '';
  if (r.items.length === 0) return <EmptyState>No {word ? `${word} ` : ''}period summaries yet.</EmptyState>;
  return (
    <TableWrap>
      <thead>
        <tr>
          <th className={TH}>Period</th>
          <th className={TH}>Start</th>
          <th className={TH}>End</th>
          <th className={TH_NUM}>Start bal.</th>
          <th className={TH_NUM}>End bal.</th>
          <th className={TH_NUM}>Realized</th>
          <th className={TH_NUM}>Unrealized</th>
          <th className={TH_NUM}>Fees</th>
          <th className={TH_NUM}>Trades</th>
          <th className={TH_NUM}>W / L</th>
          <th className={TH_NUM}>Win rate</th>
          <th className={TH_NUM}>PF</th>
          <th className={TH_NUM}>Max DD</th>
          <th className={TH}>Risk status</th>
        </tr>
      </thead>
      <tbody>
        {r.items.map((s: PeriodSummary | null, i) =>
          s === null || typeof s !== 'object' ? (
            <tr key={i}>
              <td className={TD} colSpan={14}>
                <span className="text-zinc-500 dark:text-zinc-400">Unreadable summary file</span>
              </td>
            </tr>
          ) : (
            <tr key={i}>
              <td className={`${TD} font-mono`}>{text(s.period)}</td>
              <td className={TD}>
                <Time value={s.start} />
              </td>
              <td className={TD}>
                <Time value={s.end} />
              </td>
              <td className={TD_NUM}>
                <Money value={s.starting_balance} />
              </td>
              <td className={TD_NUM}>
                <Money value={s.ending_balance} />
              </td>
              <td className={TD_NUM}>
                <Pnl value={s.realized} />
              </td>
              <td className={TD_NUM}>
                <Pnl value={s.unrealized} />
              </td>
              <td className={TD_NUM}>
                <Money value={s.fees} />
              </td>
              <td className={TD_NUM}>
                <Int value={s.trades} />
              </td>
              <td className={TD_NUM}>
                <Int value={s.wins} /> / <Int value={s.losses} />
              </td>
              <td className={TD_NUM}>
                <Pct value={s.win_rate} />
              </td>
              <td className={TD_NUM}>
                <Num value={s.profit_factor} />
              </td>
              <td className={TD_NUM}>
                <Pct value={s.max_drawdown} />
              </td>
              <td className={`${TD_WRAP} min-w-[8rem]`}>
                {typeof s.risk_status === 'string' ? s.risk_status : <JsonValue value={s.risk_status} depth={2} />}
              </td>
            </tr>
          ),
        )}
      </tbody>
    </TableWrap>
  );
}

export function DeploymentPage({ state }: { state: DashboardState }) {
  const slot = state.deployment;
  return (
    <div className="space-y-3">
      <Panel
        title="Live eligibility"
        slot={slot}
        endpoint={ENDPOINTS.deployment}
        right={(d) => (
          <span>
            mode <code>{String(d.mode)}</code>
          </span>
        )}
      >
        {(d) => <EligibilityBody d={d} />}
      </Panel>

      <div className="grid items-start gap-3 lg:grid-cols-2">
        <Panel title="Paper progress" slot={slot} badge={() => <EvidenceBadge info={evidenceInfo('paper')} />}>
          {(d) => <PaperBody p={d.paper} />}
        </Panel>
        <Panel title="Evidence labels" slot={slot}>
          {(d) => <EvidenceLadder d={d} />}
        </Panel>
      </div>

      <Panel
        title="Period summaries"
        slot={state.reports}
        endpoint={ENDPOINTS.reports}
        badge={(r) => <Evidence value={r.evidence} mode={r.mode} />}
        right={(r) => <span>{r.items.length} shown, newest first</span>}
      >
        {(r) => <SummariesBody r={r} />}
      </Panel>

      <section aria-label="Historical backtest results" className="space-y-3">
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <h2 className="text-sm font-semibold text-violet-800 dark:text-violet-300">Historical backtest &amp; validation</h2>
          <StatusPill level="info">kept separate from account performance</StatusPill>
        </div>
        <div className="grid items-start gap-3 lg:grid-cols-2">
          <Panel title="Validation verdicts" slot={slot}>
            {(d) => <VerdictsBody d={d} />}
          </Panel>
          <Panel title="Research summary" slot={slot}>
            {(d) => <ResearchBody d={d} />}
          </Panel>
        </div>
      </section>

      <Panel title="Security status" slot={slot}>
        {(d) => <SecurityBody d={d} />}
      </Panel>
    </div>
  );
}
