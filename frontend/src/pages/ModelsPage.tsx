import type { ReactNode } from 'react';
import type { ModelsV2, StrategyEntry } from '../api';
import { formatNumber, reasonList } from '../format';
import { evidenceInfo, strategyMode } from '../labels';
import { ENDPOINTS } from '../routing';
import type { DashboardState } from '../useDashboard';
import { Evidence, EvidenceBadge } from '../components/Badges';
import {
  Callout,
  Cli,
  EmptyState,
  Int,
  KV,
  Na,
  StatusPill,
  SubHeading,
  TD,
  TH,
  TableWrap,
  Tile,
  Time,
} from '../components/Display';
import { JsonValue } from '../components/JsonView';
import { ModelPanel } from '../components/ModelPanel';
import { Panel } from '../components/Panel';

function str(v: unknown): string | null {
  return typeof v === 'string' && v.trim() ? v : null;
}

const MODE_BADGE = 'inline-flex items-center gap-1 whitespace-nowrap rounded px-1.5 py-0.5 text-xs font-medium ring-1 ring-inset';

/** Registry mode: PAPER (may trade on paper) vs SHADOW (log only). Icon + word, not colour alone. */
function ModeBadge({ mode }: { mode: unknown }) {
  const m = strategyMode(mode);
  if (m === 'paper') {
    return (
      <span
        className={`${MODE_BADGE} bg-sky-100 text-sky-900 ring-sky-600/40 dark:bg-sky-950 dark:text-sky-200 dark:ring-sky-400/50`}
        title="May open PAPER trades (only while its research gate result still passes)"
      >
        <span aria-hidden="true">◆</span>PAPER – may trade on paper
      </span>
    );
  }
  if (m === 'shadow') {
    return (
      <span
        className={`${MODE_BADGE} bg-zinc-100 text-zinc-700 ring-zinc-400/50 dark:bg-zinc-800 dark:text-zinc-200 dark:ring-zinc-500/50`}
        title="Evaluated and logged every candle; never trades"
      >
        <span aria-hidden="true">◌</span>SHADOW – log only
      </span>
    );
  }
  return <StatusPill level="warn">mode {mode === undefined ? 'missing' : JSON.stringify(mode)}</StatusPill>;
}

function compactJson(v: unknown): ReactNode {
  if (v === null || v === undefined) return <Na />;
  const s = JSON.stringify(v);
  return <code className="whitespace-normal break-all text-[11px]">{s.length > 200 ? `${s.slice(0, 200)}…` : s}</code>;
}

function RegistryBody({ m }: { m: ModelsV2 }) {
  const strategies: StrategyEntry[] | null = Array.isArray(m.strategies) ? m.strategies : null;
  const paperCount = strategies ? strategies.filter((s) => strategyMode(s?.mode) === 'paper').length : 0;
  const status = m.strategy_status && typeof m.strategy_status === 'object' ? m.strategy_status : null;
  const statusEntries = status ? Object.entries(status) : [];
  const ids = new Set((strategies ?? []).map((s) => str(s?.id)).filter((x): x is string => x !== null));
  const unmatched = statusEntries.filter(([k]) => !ids.has(k));

  return (
    <div className="space-y-3">
      {strategies === null ? (
        <p className="text-sm">
          Registry: <Na />
        </p>
      ) : paperCount === 0 ? (
        <Callout tone="warn" title="No validated strategy — the bot is holding cash">
          No registry entry is approved for paper trading, so every decision is HOLD. Shadow strategies (if any) are only
          evaluated and logged.
        </Callout>
      ) : (
        <Callout tone="info" title={`${paperCount} strateg${paperCount === 1 ? 'y' : 'ies'} approved for PAPER trading`}>
          An approval is honoured only while its research gate result still passes; otherwise the bot ignores it (fail
          closed).
        </Callout>
      )}

      {strategies !== null && strategies.length === 0 ? (
        <EmptyState>The strategy registry is empty (config/approved_strategies.json).</EmptyState>
      ) : strategies !== null ? (
        <TableWrap>
          <thead>
            <tr>
              <th className={TH}>ID</th>
              <th className={TH}>Mode</th>
              <th className={TH}>Family</th>
              <th className={TH}>TF</th>
              <th className={TH}>Allowed regimes</th>
              <th className={TH}>Params</th>
              <th className={TH}>Status</th>
            </tr>
          </thead>
          <tbody>
            {strategies.map((s, i) => {
              const id = str(s?.id);
              return (
                <tr key={`${id ?? '?'}|${i}`}>
                  <td className={`${TD} font-mono`}>{id ?? <Na />}</td>
                  <td className={TD}>
                    <ModeBadge mode={s?.mode} />
                  </td>
                  <td className={`${TD} font-mono`}>{str(s?.family) ?? <Na />}</td>
                  <td className={`${TD} font-mono`}>{str(s?.tf) ?? <Na />}</td>
                  <td className={`${TD} min-w-[8rem] whitespace-normal`}>
                    {Array.isArray(s?.allowed_regimes) ? (
                      s.allowed_regimes.length ? (
                        (s.allowed_regimes as unknown[]).map(String).join(', ')
                      ) : (
                        'any'
                      )
                    ) : (
                      <Na />
                    )}
                  </td>
                  <td className={`${TD} min-w-[10rem] max-w-[18rem] whitespace-normal`}>{compactJson(s?.params)}</td>
                  <td className={`${TD} min-w-[10rem] whitespace-normal`}>
                    {id !== null && status && id in status ? <JsonValue value={status[id]} /> : <Na />}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </TableWrap>
      ) : null}

      {unmatched.length > 0 ? (
        <div>
          <SubHeading>Strategy status (other entries)</SubHeading>
          <JsonValue value={Object.fromEntries(unmatched)} />
        </div>
      ) : null}
    </div>
  );
}

function ResearchBody({ m }: { m: ModelsV2 }) {
  const overall = str(m.research_overall);
  return (
    <div className="space-y-2 rounded-md border border-dashed border-violet-400/60 p-3">
      <EvidenceBadge info={evidenceInfo('backtest')} />
      <KV
        rows={[
          [
            'Overall verdict',
            overall ? (
              <code className="break-all text-sm font-semibold">{overall}</code>
            ) : (
              <span>
                <Na /> <span className="text-xs text-zinc-500 dark:text-zinc-400">(no research gate result)</span>
              </span>
            ),
          ],
          ['Generated', <Time value={m.research_generated_at} />],
        ]}
      />
      <p className="text-xs text-zinc-500 dark:text-zinc-400">
        Pre-registered research gates evaluated on historical data. A research pass is necessary for a paper approval but
        says nothing about real-money results.
      </p>
    </div>
  );
}

function metricText(v: unknown): string {
  if (typeof v === 'number') return formatNumber(v, 4) ?? '—';
  if (typeof v === 'string' || typeof v === 'boolean') return String(v);
  if (v === null || v === undefined) return '—';
  return JSON.stringify(v);
}

function CandidatesBody({ m }: { m: ModelsV2 }) {
  const list = Array.isArray(m.freqai_candidates) ? m.freqai_candidates : null;
  const shown = list ? list.slice(0, 25) : [];
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        <Tile label="Promoted" value={<Int value={m.promoted} />} />
        <Tile label="Rejected" value={<Int value={m.rejected} />} />
        <div className="col-span-2 sm:col-span-1">
          <Tile
            label="Last training"
            value={
              <span className="text-sm font-medium">
                <Time value={m.last_training} />
              </span>
            }
          />
        </div>
      </div>
      {list === null ? (
        <p className="text-sm">
          Candidates: <Na />
        </p>
      ) : list.length === 0 ? (
        <EmptyState>No FreqAI candidate has been evaluated yet.</EmptyState>
      ) : (
        <TableWrap>
          <thead>
            <tr>
              <th className={TH}>Time</th>
              <th className={TH}>Pair</th>
              <th className={TH}>Decision</th>
              <th className={TH}>Reasons</th>
              <th className={TH}>Metrics</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((rec, i) => {
              const decision = rec?.decision;
              const reasons = reasonList(rec?.reasons);
              const metrics =
                rec?.metrics && typeof rec.metrics === 'object' ? Object.entries(rec.metrics as Record<string, unknown>) : null;
              return (
                <tr key={i}>
                  <td className={TD}>
                    <Time value={rec?.ts} />
                  </td>
                  <td className={`${TD} font-mono`}>{str(rec?.pair) ?? <Na />}</td>
                  <td className={TD}>
                    {typeof decision === 'string' ? (
                      <StatusPill level={decision === 'promoted' ? 'ok' : decision === 'rejected' ? 'error' : 'unknown'}>
                        {decision}
                      </StatusPill>
                    ) : (
                      <Na />
                    )}
                  </td>
                  <td className={`${TD} min-w-[12rem] whitespace-normal break-words`}>
                    {reasons === null ? <Na /> : reasons.length === 0 ? 'none given' : reasons.join('; ')}
                  </td>
                  <td className={`${TD} min-w-[12rem] whitespace-normal`}>
                    {metrics === null ? (
                      <Na />
                    ) : metrics.length === 0 ? (
                      'none'
                    ) : (
                      <span className="text-[11px]">
                        {metrics.map(([k, v]) => (
                          <span key={k} className="mr-2 inline-block">
                            <code>{k}</code>={metricText(v)}
                          </span>
                        ))}
                      </span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </TableWrap>
      )}
      {list && list.length > shown.length ? (
        <p className="text-xs text-zinc-500 dark:text-zinc-400">
          Showing the latest {shown.length} of {list.length} records.
        </p>
      ) : null}
    </div>
  );
}

function ScheduleBody({ m }: { m: ModelsV2 }) {
  const next = m.next_scheduled && typeof m.next_scheduled === 'object' ? Object.entries(m.next_scheduled) : null;
  return (
    <div className="space-y-2">
      {next === null ? (
        <p className="text-sm">
          Next scheduled jobs: <Na />
        </p>
      ) : next.length === 0 ? (
        <EmptyState>No scheduled jobs reported (the scheduler has not written its state yet).</EmptyState>
      ) : (
        <KV
          rows={next
            .sort(([a], [b]) => a.localeCompare(b))
            .map(([job, ts]): [ReactNode, ReactNode] => [<code className="text-xs">{job}</code>, <JsonValue value={ts} />])}
        />
      )}
      <p className="text-xs text-zinc-500 dark:text-zinc-400">
        Jobs are run by the scheduler on the host; check them with <Cli>make status</Cli>.
      </p>
    </div>
  );
}

export function ModelsPage({ state }: { state: DashboardState }) {
  const slot = state.models;
  const badge = (m: ModelsV2) => <Evidence value={m.evidence} />;
  return (
    <div className="space-y-3">
      <Panel title="Strategy registry" slot={slot} endpoint={ENDPOINTS.models} badge={badge}>
        {(m) => <RegistryBody m={m} />}
      </Panel>
      <div className="grid items-start gap-3 lg:grid-cols-2">
        <Panel title="Research verdict" slot={slot}>
          {(m) => <ResearchBody m={m} />}
        </Panel>
        <Panel title="Training schedule" slot={slot}>
          {(m) => <ScheduleBody m={m} />}
        </Panel>
      </div>
      <Panel title="FreqAI candidates (promoted / rejected)" slot={slot} badge={badge}>
        {(m) => <CandidatesBody m={m} />}
      </Panel>
      <ModelPanel slot={state.model} maxAgeHours={undefined} />
    </div>
  );
}
