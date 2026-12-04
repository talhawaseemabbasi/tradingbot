import { useLayoutEffect, useRef } from 'react';
import type { ListResponse } from '../api';
import type { Slot } from '../useDashboard';
import { EmptyState } from './Display';
import { Panel } from './Panel';

function lineClass(line: string): string {
  if (/\b(CRITICAL|ERROR)\b/.test(line)) return 'text-red-400';
  if (/\bWARN(ING)?\b/.test(line)) return 'text-amber-300';
  return '';
}

/** Monospace tail of the (already redacted) bot log. Sticks to the bottom unless scrolled up. */
function LogBox({ lines }: { lines: unknown[] }) {
  const ref = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);

  useLayoutEffect(() => {
    const el = ref.current;
    if (el && stickToBottom.current) el.scrollTop = el.scrollHeight;
  }, [lines]);

  return (
    <div
      ref={ref}
      role="log"
      aria-label="Bot log lines"
      tabIndex={0}
      onScroll={(e) => {
        const el = e.currentTarget;
        stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
      }}
      className="max-h-96 overflow-auto rounded-md bg-zinc-950 p-2 font-mono text-[11px] leading-relaxed text-zinc-200 ring-1 ring-zinc-800"
    >
      {lines.map((raw, i) => {
        const line = typeof raw === 'string' ? raw : JSON.stringify(raw);
        return (
          <div key={i} className={`whitespace-pre ${lineClass(line)}`}>
            {line || ' '}
          </div>
        );
      })}
    </div>
  );
}

export function LogsPanel({ slot }: { slot: Slot<ListResponse<string>> }) {
  return (
    <Panel
      title="Logs"
      slot={slot}
      endpoint="/api/logs?lines=200"
      right={(d) => <span>last {d.items.length} lines</span>}
    >
      {(d) => (d.items.length === 0 ? <EmptyState>No log lines available.</EmptyState> : <LogBox lines={d.items} />)}
    </Panel>
  );
}
