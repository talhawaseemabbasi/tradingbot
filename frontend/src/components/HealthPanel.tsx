import type { HealthDetail } from '../api';
import {
  HEARTBEAT_ERROR_S,
  HEARTBEAT_WARN_S,
  formatDuration,
  heartbeatLevel,
  isFiniteNumber,
  killSwitchState,
  type Level,
} from '../format';
import type { Slot } from '../useDashboard';
import { Int, KV, Na, StatusPill, SubHeading, Time } from './Display';
import { Panel } from './Panel';

const HEARTBEAT_LABEL: Record<Level, string> = {
  ok: 'Fresh',
  warn: `Stale (> ${HEARTBEAT_WARN_S} s)`,
  error: `Stale (> ${HEARTBEAT_ERROR_S} s)`,
  unknown: 'No heartbeat',
  info: '',
};

function HealthBody({ h }: { h: HealthDetail }) {
  const hb = h.heartbeat ?? null;
  const age = hb?.age_seconds;
  const level = heartbeatLevel(age);
  const ft = h.freqtrade ?? null;
  const ks = killSwitchState(h.kill_switch);
  const haltCount = h.halts && typeof h.halts === 'object' ? Object.keys(h.halts).length : null;
  const candles = hb?.last_candle ? Object.entries(hb.last_candle).sort(([a], [b]) => a.localeCompare(b)) : [];

  return (
    <div className="space-y-3">
      <KV
        rows={[
          [
            'Heartbeat',
            <span className="flex flex-wrap items-center gap-2">
              <StatusPill
                level={level}
                title={`warn above ${HEARTBEAT_WARN_S} s, error above ${HEARTBEAT_ERROR_S} s`}
              >
                {HEARTBEAT_LABEL[level]}
              </StatusPill>
              <span>
                age{' '}
                {isFiniteNumber(age) ? (
                  <span className="tabular-nums" title={`${age} s`}>
                    {formatDuration(age)}
                  </span>
                ) : (
                  <Na />
                )}
              </span>
            </span>,
          ],
          ['Last heartbeat', <Time value={hb?.ts} />],
          ['Open trades (bot)', <Int value={hb?.open_trades} />],
          [
            'Freqtrade API',
            ft === null || typeof ft.reachable !== 'boolean' ? (
              <Na />
            ) : ft.reachable ? (
              <StatusPill level="ok">Reachable</StatusPill>
            ) : (
              <StatusPill level="error">Freqtrade API unreachable</StatusPill>
            ),
          ],
          [
            'Freqtrade state',
            ft?.state ? <StatusPill level={ft.state === 'running' ? 'ok' : 'warn'}>{ft.state}</StatusPill> : <Na />,
          ],
          ['Freqtrade version', ft?.version ? <code className="text-xs">{ft.version}</code> : <Na />],
          [
            'Risk DB',
            h.risk_db === true ? (
              <StatusPill level="ok">OK</StatusPill>
            ) : h.risk_db === false ? (
              <StatusPill level="error">Risk DB unavailable</StatusPill>
            ) : (
              <Na />
            ),
          ],
          ['Reconciled at', <Time value={h.reconciled_at} />],
          [
            'Kill switch',
            ks === 'engaged' ? (
              <StatusPill level="error">ENGAGED</StatusPill>
            ) : ks === 'clear' ? (
              <StatusPill level="ok">Not engaged</StatusPill>
            ) : (
              <Na />
            ),
          ],
          [
            'Active halts',
            haltCount === null ? (
              <Na />
            ) : haltCount === 0 ? (
              <StatusPill level="ok">None</StatusPill>
            ) : (
              <StatusPill level="error">{haltCount} active</StatusPill>
            ),
          ],
        ]}
      />
      <div>
        <SubHeading>Last candle per pair</SubHeading>
        {hb === null ? (
          <p className="text-sm">
            <Na />
          </p>
        ) : candles.length === 0 ? (
          <p className="text-sm text-zinc-500 dark:text-zinc-400">No candles reported in the heartbeat.</p>
        ) : (
          <KV rows={candles.map(([pair, ts]) => [<span className="font-mono text-xs">{pair}</span>, <Time value={ts} />])} />
        )}
      </div>
    </div>
  );
}

export function HealthPanel({ slot }: { slot: Slot<HealthDetail> }) {
  return (
    <Panel title="Health" slot={slot} endpoint="/api/health/detail">
      {(h) => <HealthBody h={h} />}
    </Panel>
  );
}
