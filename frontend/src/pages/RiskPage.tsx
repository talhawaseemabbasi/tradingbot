import type { ReactNode } from 'react';
import type { Halt, RiskLimits, RiskV2 } from '../api';
import { flag, formatInt, formatPct, isFiniteNumber, severityLevel } from '../format';
import { reportsErrors } from '../derive';
import { ratioOf } from '../labels';
import { ENDPOINTS } from '../routing';
import type { DashboardState } from '../useDashboard';
import { DecisionsPanel } from '../components/DecisionsTable';
import { ApiErrors, Cli, EmptyState, Int, KV, Na, Pct, StatusPill, Time } from '../components/Display';
import { EventsPanel } from '../components/EventsList';
import { Meter } from '../components/Meter';
import { Panel } from '../components/Panel';

function str(v: unknown): ReactNode {
  return typeof v === 'string' && v.trim() ? v : <Na />;
}

/** V2 reports the kill switch as a boolean: true = the kill-switch file is present. */
function KillSwitch({ engaged }: { engaged: unknown }) {
  if (engaged === true) {
    return (
      <div
        role="alert"
        className="rounded-md border border-red-300 bg-red-50 p-3 text-red-900 dark:border-red-900 dark:bg-red-950/50 dark:text-red-200"
      >
        <div className="flex items-center gap-2 text-sm font-bold">
          <span aria-hidden="true">✕</span> KILL SWITCH ENGAGED – new entries blocked
        </div>
        <p className="mt-1 text-xs">
          Review and disengage on the host only (see <Cli>make status</Cli>).
        </p>
      </div>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span className="text-zinc-500 dark:text-zinc-400">Kill switch</span>
      {engaged === false ? (
        <StatusPill level="ok" title="no kill-switch file present">
          Disengaged
        </StatusPill>
      ) : (
        <Na />
      )}
      <span className="text-xs text-zinc-500 dark:text-zinc-400">
        engage on the host with <Cli>make kill</Cli>
      </span>
    </div>
  );
}

function HaltRow({ kind, halt }: { kind: string; halt: Halt }) {
  const requiresHuman = flag(halt?.requires_human);
  return (
    <li className="rounded-md border border-red-200 p-2 dark:border-red-900/70">
      <div className="flex flex-wrap items-center gap-2">
        <code className="text-xs font-semibold">{kind}</code>
        <StatusPill level={severityLevel(halt?.severity)}>{halt?.severity ?? 'severity unknown'}</StatusPill>
        {requiresHuman === true ? (
          <StatusPill level="error">Requires human reset</StatusPill>
        ) : requiresHuman === false ? (
          <StatusPill level="unknown">No human reset required</StatusPill>
        ) : null}
      </div>
      <p className="mt-1 break-words text-sm">{str(halt?.message)}</p>
      <p className="mt-0.5 text-xs text-zinc-500 dark:text-zinc-400">
        since <Time value={halt?.since} />
      </p>
    </li>
  );
}

type LimitKind = 'pct' | 'int' | 'minutes' | 'hours';

const LIMIT_ROWS: Array<{ key: string; label: string; kind: LimitKind }> = [
  { key: 'risk_per_trade_frac', label: 'Risk per trade', kind: 'pct' },
  { key: 'max_open_risk_frac', label: 'Max open risk', kind: 'pct' },
  { key: 'daily_loss_limit_frac', label: 'Daily loss limit', kind: 'pct' },
  { key: 'max_drawdown_frac', label: 'Max drawdown', kind: 'pct' },
  { key: 'max_open_trades', label: 'Max open trades', kind: 'int' },
  { key: 'consecutive_loss_limit', label: 'Consecutive loss limit', kind: 'int' },
  { key: 'cooldown_minutes', label: 'Cooldown', kind: 'minutes' },
  { key: 'max_model_age_hours', label: 'Max model age', kind: 'hours' },
];

function limitValue(v: unknown, kind: LimitKind): ReactNode {
  const s =
    kind === 'pct'
      ? formatPct(v)
      : kind === 'int'
        ? formatInt(v)
        : isFiniteNumber(v)
          ? `${v} ${kind === 'minutes' ? 'min' : 'h'}`
          : null;
  return s === null ? <Na /> : <span className="tabular-nums">{s}</span>;
}

function UtilisationBody({ r }: { r: RiskV2 }) {
  const limits: RiskLimits | null = r.limits && typeof r.limits === 'object' ? r.limits : null;
  const lossLimit = r.consecutive_loss_limit ?? limits?.consecutive_loss_limit;
  // Exposure, open risk and the loss streak are computed from Freqtrade's open trades / trade
  // history. When the API reports errors those inputs were missing, so the backend's values
  // (0 over an empty list) are shown as unavailable instead of as a reassuring zero.
  const ftOk = !reportsErrors(r.errors);
  const exposure = ftOk ? r.exposure : null;
  const openRisk = ftOk ? r.open_risk : null;
  const openRiskUtil = ftOk ? r.open_risk_utilisation : null;
  const streak = ftOk ? r.consecutive_losses : null;
  return (
    <div className="space-y-3">
      <ApiErrors errors={r.errors} />
      <KillSwitch engaged={r.kill_switch} />
      <div className="grid gap-2 sm:grid-cols-2">
        <Meter
          label="Daily loss"
          utilisation={r.daily_loss_utilisation}
          value={<Pct value={r.daily_loss} />}
          limit={limitValue(limits?.daily_loss_limit_frac, 'pct')}
          note="loss since the start of the trading day, as a fraction of day-start equity"
        />
        <Meter
          label="Drawdown"
          utilisation={r.drawdown_utilisation}
          value={<Pct value={r.drawdown} />}
          limit={limitValue(limits?.max_drawdown_frac, 'pct')}
          note="below the high-water mark"
        />
        <Meter
          label="Open risk"
          utilisation={openRiskUtil}
          value={<Pct value={openRisk} />}
          limit={limitValue(limits?.max_open_risk_frac, 'pct')}
          note="risk amount of filled open intents, as a fraction of equity"
        />
        <Meter
          label="Consecutive losses"
          utilisation={ratioOf(streak, lossLimit)}
          value={<Int value={streak} />}
          limit={limitValue(lossLimit, 'int')}
          note="losing closed trades in a row (utilisation = streak ÷ limit)"
        />
      </div>
      <KV
        rows={[
          [
            'Exposure',
            <span>
              <Pct value={exposure} />{' '}
              <span className="text-xs text-zinc-500 dark:text-zinc-400">of equity in open stakes</span>
            </span>,
          ],
          [
            'Cooldown until',
            r.cooldown_until ? (
              <span className="flex flex-wrap items-center gap-2">
                <StatusPill level="warn">Cooldown active</StatusPill>
                <Time value={r.cooldown_until} />
              </span>
            ) : (
              <span>
                <Na /> <span className="text-xs text-zinc-500 dark:text-zinc-400">(no active cooldown reported)</span>
              </span>
            ),
          ],
        ]}
      />
    </div>
  );
}

function HaltsBody({ r }: { r: RiskV2 }) {
  const halts = r.halts && typeof r.halts === 'object' ? Object.entries(r.halts) : null;
  if (halts === null) {
    return (
      <p className="text-sm">
        <Na />
      </p>
    );
  }
  if (halts.length === 0) return <EmptyState>No active halts.</EmptyState>;
  return (
    <div className="space-y-2">
      <ul className="space-y-2">
        {halts.map(([kind, halt]) => (
          <HaltRow key={kind} kind={kind} halt={halt} />
        ))}
      </ul>
      <p className="text-xs text-zinc-500 dark:text-zinc-400">
        Halts are cleared on the host after review (see <Cli>make status</Cli>); this page cannot clear them.
      </p>
    </div>
  );
}

function LimitsBody({ r }: { r: RiskV2 }) {
  const limits: RiskLimits | null = r.limits && typeof r.limits === 'object' ? r.limits : null;
  if (limits === null) {
    return (
      <p className="text-sm">
        <Na />
      </p>
    );
  }
  return (
    <div className="space-y-2">
      <KV
        rows={[
          ...LIMIT_ROWS.map(({ key, label, kind }): [ReactNode, ReactNode] => [label, limitValue(limits[key], kind)]),
          ['Config mode', str(limits.mode)],
        ]}
      />
      <p className="text-xs text-zinc-500 dark:text-zinc-400">
        Read-only view of the risk config. Limits are changed only in the config files on the host.
      </p>
    </div>
  );
}

export function RiskPage({ state }: { state: DashboardState }) {
  const slot = state.riskV2;
  return (
    <div className="space-y-3">
      <Panel
        title="Risk utilisation"
        slot={slot}
        endpoint={ENDPOINTS.riskV2}
        right={(r) =>
          r.kill_switch === true ? (
            <StatusPill level="error">KILL SWITCH ENGAGED</StatusPill>
          ) : r.halts && Object.keys(r.halts).length > 0 ? (
            <StatusPill level="error">{Object.keys(r.halts).length} halt(s) active</StatusPill>
          ) : null
        }
      >
        {(r) => <UtilisationBody r={r} />}
      </Panel>
      <div className="grid items-start gap-3 lg:grid-cols-2">
        <Panel title="Active halts" slot={slot}>
          {(r) => <HaltsBody r={r} />}
        </Panel>
        <Panel title="Limits (risk config)" slot={slot}>
          {(r) => <LimitsBody r={r} />}
        </Panel>
      </div>
      <div className="grid items-start gap-3 xl:grid-cols-2">
        <DecisionsPanel slot={state.decisions} />
        <EventsPanel slot={state.events} />
      </div>
    </div>
  );
}
