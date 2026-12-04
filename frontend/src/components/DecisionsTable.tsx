import type { Decision, ListResponse } from '../api';
import { flag, reasonList } from '../format';
import type { Slot } from '../useDashboard';
import { EmptyState, Na, StatusPill, TD, TH, TableWrap, Time } from './Display';
import { Panel } from './Panel';

function detailsTitle(details: unknown): string | undefined {
  if (!details || typeof details !== 'object' || Object.keys(details).length === 0) return undefined;
  const s = JSON.stringify(details);
  return s.length > 1000 ? `${s.slice(0, 1000)}…` : s;
}

function DecisionsBody({ items }: { items: Decision[] }) {
  if (items.length === 0) return <EmptyState>No risk decisions recorded yet.</EmptyState>;
  return (
    <TableWrap>
      <thead>
        <tr>
          <th className={TH}>Time</th>
          <th className={TH}>Pair</th>
          <th className={TH}>Stage</th>
          <th className={TH}>Result</th>
          <th className={TH}>Reasons</th>
        </tr>
      </thead>
      <tbody>
        {items.map((d, i) => {
          const approved = flag(d.approved);
          const reasons = reasonList(d.reasons);
          return (
            <tr key={`${d.id}|${i}`} title={detailsTitle(d.details)}>
              <td className={TD}>
                <Time value={d.ts} />
              </td>
              <td className={`${TD} font-mono`}>{d.pair ?? <Na />}</td>
              <td className={TD}>{d.stage ? <code>{d.stage}</code> : <Na />}</td>
              <td className={TD}>
                {approved === true ? (
                  <StatusPill level="ok">Approved</StatusPill>
                ) : approved === false ? (
                  <StatusPill level="error">Rejected</StatusPill>
                ) : (
                  <Na />
                )}
              </td>
              <td className={`${TD} min-w-[12rem] whitespace-normal break-words`}>
                {reasons === null ? (
                  <Na />
                ) : reasons.length === 0 ? (
                  <span className="text-zinc-500 dark:text-zinc-400">none</span>
                ) : (
                  reasons.join('; ')
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </TableWrap>
  );
}

export function DecisionsPanel({ slot }: { slot: Slot<ListResponse<Decision>> }) {
  return (
    <Panel
      title="Risk decisions (audit)"
      slot={slot}
      endpoint="/api/decisions?limit=100"
      right={(d) => <span>{d.items.length} shown, newest first</span>}
    >
      {(d) => <DecisionsBody items={d.items} />}
    </Panel>
  );
}
