import type { ReactNode } from 'react';
import {
  NA_TITLE,
  formatInt,
  formatLocal,
  formatMoney,
  formatNumber,
  formatPct,
  formatQty,
  formatSignedMoney,
  formatSignedPct,
  formatUtc,
  isFiniteNumber,
  parseUtc,
  signTone,
  type Level,
  type Tone,
} from '../format';

/** Rendered for every null / missing value. Never replaced by a made-up number. */
export function Na() {
  return (
    <span className="text-zinc-400 dark:text-zinc-500" title={NA_TITLE} aria-label={NA_TITLE}>
      —
    </span>
  );
}

function text(s: string | null, className = 'tabular-nums') {
  return s === null ? <Na /> : <span className={className}>{s}</span>;
}

export function Money({ value }: { value: unknown }) {
  return text(formatMoney(value));
}

export function Num({ value, digits = 2 }: { value: unknown; digits?: number }) {
  return text(formatNumber(value, digits));
}

export function Qty({ value }: { value: unknown }) {
  return text(formatQty(value));
}

export function Int({ value }: { value: unknown }) {
  return text(formatInt(value));
}

export function Pct({ value, className }: { value: unknown; className?: string }) {
  return text(formatPct(value), `tabular-nums ${className ?? ''}`);
}

export const TONE_CLASS: Record<Tone, string> = {
  gain: 'text-emerald-700 dark:text-emerald-400',
  loss: 'text-red-700 dark:text-red-400',
  flat: 'text-zinc-700 dark:text-zinc-300',
};

const TONE_WORD: Record<Tone, string> = { gain: 'Gain', loss: 'Loss', flat: 'Flat' };

/**
 * Profit / loss. Gains and losses get equally strong colour AND an explicit +/− sign, so the
 * direction never relies on colour alone. The raw value is in the tooltip.
 */
export function Pnl({ value, kind = 'money' }: { value: unknown; kind?: 'money' | 'ratio' }) {
  if (!isFiniteNumber(value)) return <Na />;
  const s = kind === 'money' ? formatSignedMoney(value) : formatSignedPct(value);
  const tone = signTone(kind === 'money' ? value : value * 100, 2);
  return (
    <span className={`font-medium tabular-nums ${TONE_CLASS[tone]}`} title={`${TONE_WORD[tone]} · raw value ${value}`}>
      {s}
    </span>
  );
}

/** Timestamp in browser-local time; UTC in the title attribute. */
export function Time({ value }: { value: unknown }) {
  if (value === null || value === undefined || value === '') return <Na />;
  const d = parseUtc(value);
  if (!d) {
    return (
      <span className="whitespace-nowrap" title="Unrecognised timestamp format (shown as received)">
        {String(value)}
      </span>
    );
  }
  return <DateTime date={d} />;
}

export function DateTime({ date, extraTitle }: { date: Date; extraTitle?: string }) {
  return (
    <time
      dateTime={date.toISOString()}
      title={extraTitle ? `${formatUtc(date)} · ${extraTitle}` : formatUtc(date)}
      className="whitespace-nowrap tabular-nums"
    >
      {formatLocal(date)}
    </time>
  );
}

const LEVEL_STYLE: Record<Level, { icon: string; cls: string }> = {
  ok: {
    icon: '✓',
    cls: 'bg-emerald-50 text-emerald-800 ring-emerald-600/25 dark:bg-emerald-950/60 dark:text-emerald-300 dark:ring-emerald-400/30',
  },
  warn: {
    icon: '!',
    cls: 'bg-amber-50 text-amber-900 ring-amber-600/30 dark:bg-amber-950/60 dark:text-amber-300 dark:ring-amber-400/30',
  },
  error: {
    icon: '✕',
    cls: 'bg-red-50 text-red-800 ring-red-600/25 dark:bg-red-950/60 dark:text-red-300 dark:ring-red-400/30',
  },
  unknown: {
    icon: '?',
    cls: 'bg-zinc-100 text-zinc-700 ring-zinc-500/25 dark:bg-zinc-800 dark:text-zinc-300 dark:ring-zinc-400/25',
  },
  info: {
    icon: 'i',
    cls: 'bg-sky-50 text-sky-800 ring-sky-600/25 dark:bg-sky-950/60 dark:text-sky-300 dark:ring-sky-400/30',
  },
};

/** Status badge: icon + label + colour, so state is never conveyed by colour alone. */
export function StatusPill({ level, children, title }: { level: Level; children: ReactNode; title?: string }) {
  const s = LEVEL_STYLE[level];
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded px-1.5 py-0.5 text-xs font-medium ring-1 ring-inset ${s.cls}`}
      title={title}
    >
      <span aria-hidden="true" className="font-bold">
        {s.icon}
      </span>
      {children}
    </span>
  );
}

export function EmptyState({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-md border border-dashed border-zinc-300 px-3 py-6 text-center text-sm text-zinc-500 dark:border-zinc-700 dark:text-zinc-400">
      {children}
    </p>
  );
}

/** Key/value grid used inside panels. */
export function KV({ rows }: { rows: Array<[ReactNode, ReactNode]> }) {
  return (
    <dl className="grid grid-cols-[minmax(0,auto)_minmax(0,1fr)] gap-x-3 gap-y-1.5 text-sm">
      {rows.map(([k, v], i) => (
        <div key={i} className="contents">
          <dt className="text-zinc-500 dark:text-zinc-400">{k}</dt>
          <dd className="min-w-0 break-words">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export function SubHeading({ children }: { children: ReactNode }) {
  return (
    <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-zinc-500 dark:text-zinc-400">
      {children}
    </h3>
  );
}

/** Scrollable table container: horizontal scroll stays inside the panel, never the page. */
export function TableWrap({ children, maxHeight = 'max-h-[28rem]' }: { children: ReactNode; maxHeight?: string }) {
  return (
    <div className={`-mx-3 overflow-auto ${maxHeight}`}>
      <table className="min-w-full border-separate border-spacing-0 text-xs">{children}</table>
    </div>
  );
}

export const TH =
  'sticky top-0 z-10 whitespace-nowrap border-b border-zinc-200 bg-white px-3 py-1.5 text-left font-medium text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400';
export const TH_NUM = `${TH} text-right`;
export const TD = 'whitespace-nowrap border-b border-zinc-100 px-3 py-1.5 align-top dark:border-zinc-800/70';
export const TD_NUM = `${TD} text-right tabular-nums`;
