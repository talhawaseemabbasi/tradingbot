import type { EventItem, ListResponse } from '../api';
import { severityLevel, type Level } from '../format';
import type { Slot } from '../useDashboard';
import { EmptyState, StatusPill, Time } from './Display';
import { Panel } from './Panel';

const BORDER: Record<Level, string> = {
  error: 'border-l-red-600',
  warn: 'border-l-amber-500',
  info: 'border-l-sky-500',
  ok: 'border-l-emerald-600',
  unknown: 'border-l-zinc-400',
};

function EventsBody({ items }: { items: EventItem[] }) {
  if (items.length === 0) return <EmptyState>No events or alerts recorded yet.</EmptyState>;
  return (
    <ul className="-mx-3 max-h-[28rem] space-y-1 overflow-auto px-3">
      {items.map((e, i) => {
        const level = severityLevel(e.severity);
        return (
          <li key={`${e.id}|${i}`} className={`border-l-4 py-1 pl-2.5 ${BORDER[level]}`}>
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
              <StatusPill level={level}>{typeof e.severity === 'string' ? e.severity : 'unknown'}</StatusPill>
              {e.kind ? <code className="font-semibold">{e.kind}</code> : null}
              <span className="text-zinc-500 dark:text-zinc-400">
                <Time value={e.ts} />
              </span>
            </div>
            <p className="mt-0.5 break-words text-sm">{e.message ?? ''}</p>
          </li>
        );
      })}
    </ul>
  );
}

function counts(items: EventItem[]): string {
  const c = { critical: 0, warning: 0, info: 0 };
  for (const e of items) {
    const sev: string = typeof e.severity === 'string' ? e.severity : '';
    if (sev === 'critical' || sev === 'warning' || sev === 'info') c[sev] += 1;
  }
  return `${c.critical} critical · ${c.warning} warning · ${c.info} info`;
}

export function EventsPanel({ slot }: { slot: Slot<ListResponse<EventItem>> }) {
  return (
    <Panel
      title="Events & alerts"
      slot={slot}
      endpoint="/api/events?limit=100"
      right={(d) => <span>{counts(d.items)}</span>}
    >
      {(d) => <EventsBody items={d.items} />}
    </Panel>
  );
}
