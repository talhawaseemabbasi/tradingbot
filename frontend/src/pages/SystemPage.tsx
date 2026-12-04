import type { ReactNode } from 'react';
import type { RecentError, SystemV2 } from '../api';
import { STALE_CANDLES, ageSeconds, freshnessLevel, splitFreshnessKey } from '../derive';
import {
  HEARTBEAT_ERROR_S,
  HEARTBEAT_WARN_S,
  formatDuration,
  formatHours,
  heartbeatLevel,
  isFiniteNumber,
  severityLevel,
  type Level,
} from '../format';
import { ENDPOINTS } from '../routing';
import type { DashboardState } from '../useDashboard';
import {
  ApiErrors,
  Cli,
  EmptyState,
  KV,
  Na,
  StatusPill,
  SubHeading,
  TD,
  TD_NUM,
  TH,
  TH_NUM,
  TableWrap,
  Time,
  YesNo,
} from '../components/Display';
import { JsonValue } from '../components/JsonView';
import { LogsPanel } from '../components/LogsPanel';
import { Panel } from '../components/Panel';

const HB_LABEL: Record<Level, string> = {
  ok: 'Fresh',
  warn: `Stale (> ${HEARTBEAT_WARN_S} s)`,
  error: `Stale (> ${HEARTBEAT_ERROR_S} s)`,
  unknown: 'No heartbeat',
  info: '',
};

function Heartbeat({ age, derived }: { age: number | null; derived?: boolean }) {
  const level = heartbeatLevel(age);
  return (
    <span className="flex flex-wrap items-center gap-2">
      <StatusPill level={level} title={`warn above ${HEARTBEAT_WARN_S} s, error above ${HEARTBEAT_ERROR_S} s`}>
        {HB_LABEL[level]}
      </StatusPill>
      <span className="text-xs">
        age{' '}
        {isFiniteNumber(age) ? (
          <span className="tabular-nums" title={`${age.toFixed(0)} s${derived ? ' (computed from the browser clock)' : ''}`}>
            {formatDuration(age)}
          </span>
        ) : (
          <Na />
        )}
      </span>
    </span>
  );
}

function WorkersBody({ s, nowMs }: { s: SystemV2; nowMs: number }) {
  const bot = s.workers?.paper_bot ?? null;
  const sched = s.workers?.scheduler ?? null;
  const schedAge = ageSeconds(sched?.heartbeat, nowMs);
  const lastRuns = sched?.last_runs && typeof sched.last_runs === 'object' ? Object.entries(sched.last_runs) : null;
  return (
    <div className="space-y-3">
      <div>
        <SubHeading>Paper bot</SubHeading>
        <KV
          rows={[
            ['Heartbeat', <Heartbeat age={isFiniteNumber(bot?.age_seconds) ? bot.age_seconds : null} />],
            ['Last beat', <Time value={bot?.heartbeat} />],
          ]}
        />
      </div>
      <div>
        <SubHeading>Scheduler</SubHeading>
        <KV
          rows={[
            ['Heartbeat', <Heartbeat age={schedAge} derived />],
            ['Last beat', <Time value={sched?.heartbeat} />],
          ]}
        />
        <div className="mt-2">
          <SubHeading>Last runs</SubHeading>
          {lastRuns === null ? (
            <p className="text-sm">
              <Na />
            </p>
          ) : lastRuns.length === 0 ? (
            <EmptyState>No scheduler runs recorded yet.</EmptyState>
          ) : (
            <KV
              rows={lastRuns
                .sort(([a], [b]) => a.localeCompare(b))
                .map(([job, v]): [ReactNode, ReactNode] => [<code className="text-xs">{job}</code>, <JsonValue value={v} />])}
            />
          )}
        </div>
      </div>
      <p className="text-xs text-zinc-500 dark:text-zinc-400">
        Thresholds: warn above {HEARTBEAT_WARN_S} s, error above {HEARTBEAT_ERROR_S} s. The scheduler&apos;s age is computed
        from its last heartbeat timestamp and this browser&apos;s clock.
      </p>
    </div>
  );
}

function InfraBody({ s }: { s: SystemV2 }) {
  return (
    <div className="space-y-3">
      <ApiErrors errors={s.errors} />
      <KV
        rows={[
          [
            'Freqtrade API',
            <YesNo value={s.exchange_connectivity?.freqtrade_api} yes="Reachable" no="Unreachable" />,
          ],
          ['Risk DB', <YesNo value={s.database?.risk_db} yes="OK" no="Unavailable" />],
          ['Last reconciliation', <Time value={s.last_reconciliation} />],
          [
            'Docker',
            typeof s.docker === 'string' && s.docker ? <span className="break-words text-xs">{s.docker}</span> : <Na />,
          ],
        ]}
      />
      <p className="text-xs text-zinc-500 dark:text-zinc-400">
        Full status on the host: <Cli>make status</Cli>
      </p>
    </div>
  );
}

function FreshnessBody({ s }: { s: SystemV2 }) {
  const rows =
    s.data_freshness && typeof s.data_freshness === 'object'
      ? Object.entries(s.data_freshness).sort(([a], [b]) => a.localeCompare(b))
      : null;
  return (
    <div className="space-y-2">
      {rows === null ? (
        <p className="text-sm">
          <Na />
        </p>
      ) : rows.length === 0 ? (
        <EmptyState>No market-data files listed in the data manifest.</EmptyState>
      ) : (
        <TableWrap>
          <thead>
            <tr>
              <th className={TH}>Pair</th>
              <th className={TH}>TF</th>
              <th className={TH}>Last candle</th>
              <th className={TH_NUM} title="stale_hours: age of the last candle when the manifest was generated">
                Age at manifest
              </th>
              <th className={TH}>Status</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([key, f]) => {
              const { pair, tf } = splitFreshnessKey(key);
              const level = freshnessLevel(f?.stale_hours, tf);
              return (
                <tr key={key}>
                  <td className={`${TD} font-mono`}>{pair}</td>
                  <td className={`${TD} font-mono`}>{tf ?? <Na />}</td>
                  <td className={TD}>
                    <Time value={f?.last} />
                  </td>
                  <td className={TD_NUM}>{formatHours(f?.stale_hours) ?? <Na />}</td>
                  <td className={TD}>
                    <StatusPill level={level}>
                      {level === 'ok' ? 'Fresh' : level === 'warn' ? 'Stale' : 'Unknown'}
                    </StatusPill>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </TableWrap>
      )}
      <p className="text-xs text-zinc-500 dark:text-zinc-400">
        Manifest generated <Time value={s.data_manifest_generated_at} />. Stale = older than {STALE_CANDLES} candles of
        its timeframe at manifest time (fine for research, not for trading).
      </p>
    </div>
  );
}

const BORDER: Record<Level, string> = {
  error: 'border-l-red-600',
  warn: 'border-l-amber-500',
  info: 'border-l-sky-500',
  ok: 'border-l-emerald-600',
  unknown: 'border-l-zinc-400',
};

function RecentErrorsBody({ items }: { items: RecentError[] | null }) {
  if (!Array.isArray(items)) {
    return (
      <p className="text-sm">
        <Na />
      </p>
    );
  }
  if (items.length === 0) return <EmptyState>No warnings or critical events recorded.</EmptyState>;
  return (
    <ul className="-mx-3 max-h-[28rem] space-y-1 overflow-auto px-3">
      {items.map((e, i) => {
        const level = severityLevel(e?.severity);
        return (
          <li key={i} className={`border-l-4 py-1 pl-2.5 ${BORDER[level]}`}>
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
              <StatusPill level={level}>{typeof e?.severity === 'string' ? e.severity : 'unknown'}</StatusPill>
              {e?.kind ? <code className="font-semibold">{e.kind}</code> : null}
              <span className="text-zinc-500 dark:text-zinc-400">
                <Time value={e?.ts} />
              </span>
            </div>
            <p className="mt-0.5 break-words text-sm">{e?.message ?? ''}</p>
          </li>
        );
      })}
    </ul>
  );
}

export function SystemPage({ state }: { state: DashboardState }) {
  const slot = state.system;
  const nowMs = Date.now();
  return (
    <div className="space-y-3">
      <div className="grid items-start gap-3 lg:grid-cols-2">
        <Panel title="Worker heartbeats" slot={slot} endpoint={ENDPOINTS.system}>
          {(s) => <WorkersBody s={s} nowMs={nowMs} />}
        </Panel>
        <Panel title="Connectivity & storage" slot={slot}>
          {(s) => <InfraBody s={s} />}
        </Panel>
      </div>
      <div className="grid items-start gap-3 xl:grid-cols-2">
        <Panel title="Data freshness" slot={slot}>
          {(s) => <FreshnessBody s={s} />}
        </Panel>
        <Panel
          title="Recent errors"
          slot={slot}
          right={(s) => <span>{Array.isArray(s.recent_errors) ? `${s.recent_errors.length} shown` : null}</span>}
        >
          {(s) => <RecentErrorsBody items={s.recent_errors} />}
        </Panel>
      </div>
      <LogsPanel slot={state.logs} />
    </div>
  );
}
