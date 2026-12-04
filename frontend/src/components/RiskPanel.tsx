import type { ReactNode } from 'react';
import type { Halt, KillSwitch, RiskLimits, RiskStatus } from '../api';
import { flag, formatInt, formatPct, isFiniteNumber, killSwitchState, severityLevel } from '../format';
import type { Slot } from '../useDashboard';
import { EmptyState, KV, Money, Na, StatusPill, SubHeading, Time } from './Display';
import { Panel } from './Panel';

function str(v: unknown): ReactNode {
  return typeof v === 'string' && v.trim() ? v : <Na />;
}

function KillSwitchBlock({ ks }: { ks: KillSwitch | null | undefined }) {
  const state = killSwitchState(ks);
  if (state === 'clear') {
    return (
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-zinc-500 dark:text-zinc-400">Kill switch</span>
        <StatusPill level="ok" title="kill_switch is null: no kill-switch file present">
          Disengaged
        </StatusPill>
      </div>
    );
  }
  if (state === 'unknown' || !ks) {
    return (
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-zinc-500 dark:text-zinc-400">Kill switch</span>
        <Na />
      </div>
    );
  }
  return (
    <div
      role="alert"
      className="rounded-md border border-red-300 bg-red-50 p-2.5 text-red-900 dark:border-red-900 dark:bg-red-950/50 dark:text-red-200"
    >
      <div className="flex items-center gap-2 text-sm font-bold">
        <span aria-hidden="true">✕</span> KILL SWITCH ENGAGED – new entries blocked
      </div>
      <div className="mt-1.5">
        <KV
          rows={[
            ['Reason', str(ks.reason)],
            ['Operator', str(ks.operator)],
            ['Engaged at', <Time value={ks.engaged_at} />],
          ]}
        />
      </div>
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

/** Current drawdown against the configured limit (both straight from the API). */
function DrawdownMeter({ drawdown, limit }: { drawdown: unknown; limit: unknown }) {
  if (!isFiniteNumber(drawdown) || !isFiniteNumber(limit) || limit <= 0) return null;
  const used = Math.max(0, drawdown / limit);
  const width = Math.min(100, used * 100);
  const bar = used >= 0.8 ? 'bg-red-600' : used >= 0.5 ? 'bg-amber-500' : 'bg-blue-600';
  return (
    <div className="mt-1" title={`current drawdown ${formatPct(drawdown)} of ${formatPct(limit)} limit`}>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800">
        <div className={`h-full rounded-full ${bar}`} style={{ width: `${width}%` }} />
      </div>
      <div className="mt-0.5 text-xs text-zinc-500 dark:text-zinc-400">
        current {formatPct(drawdown)} of {formatPct(limit)} ({formatPct(used, 0)} of limit used)
      </div>
    </div>
  );
}

function RiskBody({ r, drawdown }: { r: RiskStatus; drawdown: unknown }) {
  const halts = r.halts && typeof r.halts === 'object' ? Object.entries(r.halts) : null;
  const limits: RiskLimits | null = r.limits && typeof r.limits === 'object' ? r.limits : null;

  return (
    <div className="space-y-4">
      <KillSwitchBlock ks={r.kill_switch} />

      <div>
        <SubHeading>Active halts</SubHeading>
        {halts === null ? (
          <p className="text-sm">
            <Na />
          </p>
        ) : halts.length === 0 ? (
          <EmptyState>No active halts.</EmptyState>
        ) : (
          <ul className="space-y-2">
            {halts.map(([kind, halt]) => (
              <HaltRow key={kind} kind={kind} halt={halt} />
            ))}
          </ul>
        )}
      </div>

      <KV
        rows={[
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
          ['Trading day (UTC)', str(r.day)],
          ['Day start equity', <Money value={r.day_start_equity} />],
          ['High-water mark', <Money value={r.hwm} />],
          ['Reconciled at', <Time value={r.reconciled_at} />],
        ]}
      />

      <div>
        <SubHeading>Limits (risk config)</SubHeading>
        {limits === null ? (
          <p className="text-sm">
            <Na />
          </p>
        ) : (
          <KV
            rows={[
              ...LIMIT_ROWS.map(({ key, label, kind }): [ReactNode, ReactNode] => [
                label,
                key === 'max_drawdown_frac' ? (
                  <div>
                    {limitValue(limits[key], kind)}
                    <DrawdownMeter drawdown={drawdown} limit={limits[key]} />
                  </div>
                ) : (
                  limitValue(limits[key], kind)
                ),
              ]),
              ['Config mode', str(limits.mode)],
            ]}
          />
        )}
      </div>

      <p className="text-xs text-zinc-500 dark:text-zinc-400">
        View only. Risk controls are operated on the host via the CLI, e.g. <code>make status</code> or{' '}
        <code>make kill</code>.
      </p>
    </div>
  );
}

export function RiskPanel({ slot, drawdown }: { slot: Slot<RiskStatus>; drawdown: unknown }) {
  return (
    <Panel title="Risk status" slot={slot} endpoint="/api/risk">
      {(r) => <RiskBody r={r} drawdown={drawdown} />}
    </Panel>
  );
}
