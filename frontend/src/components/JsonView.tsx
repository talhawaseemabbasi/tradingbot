import type { ReactNode } from 'react';
import { formatQty, parseUtc } from '../format';
import { KV, Na, Time } from './Display';

const MAX_DEPTH = 3;
const MAX_ITEMS = 50;

function truncated(s: string, n = 300): string {
  return s.length > n ? `${s.slice(0, n)}…` : s;
}

/**
 * Generic renderer for free-form API objects (security status, research summary, schedules …)
 * whose exact shape the contract does not fix. Numbers are printed as received (no unit or
 * percentage is assumed), null is —, timestamps are shown in local time with UTC in the title.
 */
export function JsonValue({ value, depth = 0 }: { value: unknown; depth?: number }): ReactNode {
  if (value === null || value === undefined) return <Na />;
  if (typeof value === 'number') {
    const s = formatQty(value);
    return s === null ? <Na /> : <span className="tabular-nums">{s}</span>;
  }
  if (typeof value === 'boolean') return <span>{value ? 'true' : 'false'}</span>;
  if (typeof value === 'string') {
    if (parseUtc(value) && /T\d{2}:\d{2}/.test(value)) return <Time value={value} />;
    return value.trim() ? <span className="break-words">{truncated(value, 600)}</span> : <Na />;
  }
  if (depth >= MAX_DEPTH) {
    return <code className="break-all text-xs">{truncated(JSON.stringify(value))}</code>;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-zinc-500 dark:text-zinc-400">none</span>;
    const shown = value.slice(0, MAX_ITEMS);
    return (
      <ul className="list-inside list-disc space-y-0.5">
        {shown.map((v, i) => (
          <li key={i} className="break-words">
            <JsonValue value={v} depth={depth + 1} />
          </li>
        ))}
        {value.length > shown.length ? (
          <li className="list-none text-xs text-zinc-500 dark:text-zinc-400">… {value.length - shown.length} more</li>
        ) : null}
      </ul>
    );
  }
  if (typeof value === 'object') {
    const entries = Object.entries(value as Record<string, unknown>);
    if (entries.length === 0) return <span className="text-zinc-500 dark:text-zinc-400">empty</span>;
    return (
      <KV
        rows={entries.slice(0, MAX_ITEMS).map(([k, v]): [ReactNode, ReactNode] => [
          <code className="text-xs">{k}</code>,
          <JsonValue value={v} depth={depth + 1} />,
        ])}
      />
    );
  }
  return <span>{String(value)}</span>;
}
