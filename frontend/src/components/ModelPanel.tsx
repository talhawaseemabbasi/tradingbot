import type { ReactNode } from 'react';
import type { ModelPairStatus, ModelStatus } from '../api';
import {
  MODEL_AGE_WARN_H,
  formatHours,
  formatNumber,
  fromUnix,
  isFiniteNumber,
  modelAgeLevel,
  reasonList,
} from '../format';
import type { Slot } from '../useDashboard';
import { DateTime, EmptyState, KV, Na, StatusPill, SubHeading, TD, TH, TableWrap, Time } from './Display';
import { Panel } from './Panel';

/** FreqAI's trained timestamp is a unix integer; an ISO string is also accepted. */
function TrainedTs({ value }: { value: unknown }) {
  if (isFiniteNumber(value)) {
    const d = fromUnix(value);
    return d ? <DateTime date={d} extraTitle={`raw trained_ts ${value}`} /> : <span>{value}</span>;
  }
  return <Time value={value} />;
}

function Reasons({ value }: { value: unknown }) {
  const list = reasonList(value);
  if (list === null) return <Na />;
  if (list.length === 0) return <span className="text-zinc-500 dark:text-zinc-400">none given</span>;
  return (
    <ul className="list-inside list-disc space-y-0.5">
      {list.map((r, i) => (
        <li key={i} className="break-words">
          {r}
        </li>
      ))}
    </ul>
  );
}

function metricValue(v: unknown): ReactNode {
  if (v === null || v === undefined) return <Na />;
  if (typeof v === 'number') return formatNumber(v, 4) ?? <Na />;
  if (typeof v === 'string' || typeof v === 'boolean') return String(v);
  const s = JSON.stringify(v);
  return <code className="text-xs">{s.length > 160 ? `${s.slice(0, 160)}…` : s}</code>;
}

function PairCard({ pair, s, maxAgeHours }: { pair: string; s: ModelPairStatus; maxAgeHours: unknown }) {
  const age = s?.age_hours;
  const level = modelAgeLevel(age, maxAgeHours);
  const hasApproved = s?.approved_trained_ts !== null && s?.approved_trained_ts !== undefined;
  const ageNote =
    level === 'error'
      ? ` (> max ${String(maxAgeHours)} h)`
      : level === 'warn'
        ? ` (> ${MODEL_AGE_WARN_H} h)`
        : '';
  const metrics = s?.metrics && typeof s.metrics === 'object' ? Object.entries(s.metrics) : [];

  return (
    <li className="rounded-md border border-zinc-200 p-2.5 dark:border-zinc-800">
      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
        <span className="font-mono text-sm font-semibold">{pair}</span>
        {!hasApproved ? (
          <StatusPill level="warn">No approved model reported</StatusPill>
        ) : isFiniteNumber(age) ? (
          <StatusPill level={level}>
            {formatHours(age)} old{ageNote}
          </StatusPill>
        ) : (
          <StatusPill level="unknown">Age unavailable</StatusPill>
        )}
      </div>
      <KV
        rows={[
          ['Model trained at', <TrainedTs value={s?.approved_trained_ts} />],
          ['Approved at', <Time value={s?.approved_at} />],
          ['Age', formatHours(age) ?? <Na />],
          ['Last rejection', <Time value={s?.last_rejection_at} />],
          ['Rejection reasons', <Reasons value={s?.last_rejection_reasons} />],
        ]}
      />
      {metrics.length > 0 ? (
        <details className="mt-1.5 text-sm">
          <summary className="cursor-pointer text-xs text-zinc-500 dark:text-zinc-400">
            Approval metrics ({metrics.length})
          </summary>
          <div className="mt-1.5">
            <KV rows={metrics.map(([k, v]): [ReactNode, ReactNode] => [<code className="text-xs">{k}</code>, metricValue(v)])} />
          </div>
        </details>
      ) : null}
    </li>
  );
}

function field(rec: Record<string, unknown>, key: string): unknown {
  return rec[key];
}

function ModelBody({ m, maxAgeHours }: { m: ModelStatus; maxAgeHours: unknown }) {
  const pairs = m.pairs && typeof m.pairs === 'object' ? Object.entries(m.pairs).sort(([a], [b]) => a.localeCompare(b)) : null;
  const history = Array.isArray(m.history) ? m.history : null;
  const shown = history ? history.slice(0, 10) : [];

  return (
    <div className="space-y-3">
      {pairs === null ? (
        <p className="text-sm">
          Pairs: <Na />
        </p>
      ) : pairs.length === 0 ? (
        <EmptyState>No model has been approved or rejected yet.</EmptyState>
      ) : (
        <ul className="space-y-2">
          {pairs.map(([pair, s]) => (
            <PairCard key={pair} pair={pair} s={s} maxAgeHours={maxAgeHours} />
          ))}
        </ul>
      )}

      <p className="text-xs text-zinc-500 dark:text-zinc-400">
        Age warning above {MODEL_AGE_WARN_H} h
        {isFiniteNumber(maxAgeHours) ? `; error above the configured max_model_age_hours (${maxAgeHours} h)` : ''}.
      </p>

      <div>
        <SubHeading>Registry history</SubHeading>
        {history === null ? (
          <p className="text-sm">
            <Na />
          </p>
        ) : history.length === 0 ? (
          <EmptyState>No registry records yet.</EmptyState>
        ) : (
          <details className="text-sm">
            <summary className="cursor-pointer text-xs text-zinc-500 dark:text-zinc-400">
              Latest {shown.length} of {history.length} records
            </summary>
            <div className="mt-1.5">
              <TableWrap maxHeight="max-h-72">
                <thead>
                  <tr>
                    <th className={TH}>Time</th>
                    <th className={TH}>Pair</th>
                    <th className={TH}>Decision</th>
                    <th className={TH}>Reasons</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((rec, i) => {
                    const decision = field(rec, 'decision');
                    return (
                      <tr key={i}>
                        <td className={TD}>
                          <Time value={field(rec, 'ts')} />
                        </td>
                        <td className={`${TD} font-mono`}>{typeof field(rec, 'pair') === 'string' ? String(field(rec, 'pair')) : <Na />}</td>
                        <td className={TD}>
                          {typeof decision === 'string' ? (
                            <StatusPill level={decision === 'promoted' ? 'ok' : 'warn'}>{decision}</StatusPill>
                          ) : (
                            <Na />
                          )}
                        </td>
                        <td className={`${TD} whitespace-normal`}>
                          <Reasons value={field(rec, 'reasons')} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </TableWrap>
            </div>
          </details>
        )}
      </div>
    </div>
  );
}

export function ModelPanel({ slot, maxAgeHours }: { slot: Slot<ModelStatus>; maxAgeHours: unknown }) {
  return (
    <Panel title="Approved FreqAI model per pair" slot={slot} endpoint="/api/model">
      {(m) => <ModelBody m={m} maxAgeHours={maxAgeHours} />}
    </Panel>
  );
}
