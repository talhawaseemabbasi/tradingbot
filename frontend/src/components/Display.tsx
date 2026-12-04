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

/** Headline number tile (no plot), used for KPI rows. */
export function Tile({
  label,
  value,
  unit,
  sub,
  title,
}: {
  label: ReactNode;
  value: ReactNode;
  unit?: string;
  sub?: ReactNode;
  title?: string;
}) {
  return (
    <div className="min-w-0 rounded-md border border-zinc-200 px-2.5 py-2 dark:border-zinc-800" title={title}>
      <div className="text-xs text-zinc-500 dark:text-zinc-400">{label}</div>
      <div className="mt-0.5 flex flex-wrap items-baseline gap-x-1 text-lg font-semibold leading-tight">
        {value}
        {unit ? <span className="text-xs font-normal text-zinc-500 dark:text-zinc-400">{unit}</span> : null}
      </div>
      {sub ? <div className="mt-0.5 text-xs text-zinc-500 dark:text-zinc-400">{sub}</div> : null}
    </div>
  );
}

/** The `errors` list a V2 response carries (reasons why some values are null). */
export function ApiErrors({ errors }: { errors: unknown }) {
  if (!Array.isArray(errors) || errors.length === 0) return null;
  return (
    <div className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
      <p className="text-xs font-semibold">The API reported problems; affected values are shown as —:</p>
      <ul className="mt-1 list-inside list-disc">
        {errors.map((e, i) => (
          <li key={i} className="break-words">
            {typeof e === 'string' ? e : JSON.stringify(e)}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** An operator CLI command, shown as plain text only (it is run on the host, never from here). */
export function Cli({ children }: { children: string }) {
  return (
    <code className="whitespace-nowrap rounded bg-zinc-100 px-1 py-px font-mono text-[0.85em] text-zinc-800 ring-1 ring-inset ring-zinc-300 dark:bg-zinc-800 dark:text-zinc-100 dark:ring-zinc-700">
      {children}
    </code>
  );
}

const CALLOUT: Record<'info' | 'warn' | 'error', string> = {
  info: 'border-sky-300 bg-sky-50 text-sky-900 dark:border-sky-800 dark:bg-sky-950/40 dark:text-sky-100',
  warn: 'border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-100',
  error: 'border-red-300 bg-red-50 text-red-900 dark:border-red-900 dark:bg-red-950/50 dark:text-red-100',
};

/** Prominent message block for an important state (e.g. "the bot is holding cash"). */
export function Callout({
  tone,
  title,
  children,
}: {
  tone: 'info' | 'warn' | 'error';
  title: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className={`rounded-md border px-3 py-2.5 ${CALLOUT[tone]}`}>
      <p className="text-sm font-semibold">{title}</p>
      {children ? <div className="mt-1 text-sm opacity-90">{children}</div> : null}
    </div>
  );
}

/** Plain string or —. */
export function Str({ value, mono = false }: { value: unknown; mono?: boolean }) {
  if (typeof value !== 'string' || !value.trim()) return <Na />;
  return <span className={`break-words ${mono ? 'font-mono' : ''}`}>{value}</span>;
}

/** Boolean as Yes / No with a status level, or —. */
export function YesNo({
  value,
  yes = 'Yes',
  no = 'No',
  yesLevel = 'ok',
  noLevel = 'error',
}: {
  value: unknown;
  yes?: string;
  no?: string;
  yesLevel?: Level;
  noLevel?: Level;
}) {
  if (value === true) return <StatusPill level={yesLevel}>{yes}</StatusPill>;
  if (value === false) return <StatusPill level={noLevel}>{no}</StatusPill>;
  return <Na />;
}
