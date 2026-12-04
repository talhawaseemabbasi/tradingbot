import { decisionKind, evidenceConflictsWithMode, evidenceInfo, verdictLevel, type DecisionKind, type EvidenceInfo, type EvidenceKind } from '../labels';
import { StatusPill } from './Display';

const VIOLET = 'bg-violet-100 text-violet-900 ring-violet-600/40 dark:bg-violet-950 dark:text-violet-200 dark:ring-violet-400/50';

const EVIDENCE_CLASS: Record<EvidenceKind, string> = {
  backtest: VIOLET,
  holdout: 'bg-slate-200 text-slate-900 ring-slate-500/50 dark:bg-slate-800 dark:text-slate-100 dark:ring-slate-400/50',
  shadow: 'bg-zinc-100 text-zinc-800 ring-zinc-500/40 dark:bg-zinc-800 dark:text-zinc-200 dark:ring-zinc-400/40',
  experimental: 'bg-teal-100 text-teal-900 ring-teal-600/40 dark:bg-teal-950 dark:text-teal-200 dark:ring-teal-400/50',
  paper: 'bg-sky-100 text-sky-900 ring-sky-600/40 dark:bg-sky-950 dark:text-sky-200 dark:ring-sky-400/50',
  testnet: 'bg-orange-100 text-orange-900 ring-orange-600/40 dark:bg-orange-950 dark:text-orange-200 dark:ring-orange-400/50',
  live: 'bg-red-700 text-white ring-red-300/60',
  'backtest+paper': VIOLET,
  unknown: 'bg-amber-400 text-zinc-950 ring-amber-600/60',
};

const EVIDENCE_ICON: Record<EvidenceKind, string> = {
  backtest: '◷',
  holdout: '▣',
  shadow: '◌',
  experimental: '△',
  paper: '◇',
  testnet: '⬡',
  live: '●',
  'backtest+paper': '◷',
  unknown: '?',
};

/**
 * Prominent evidence label for every performance figure, one per category: Historical research,
 * Locked holdout, Experimental shadow, Experimental paper trading, Approved paper trading, Exchange
 * testnet, Real-money trading, or EVIDENCE UNKNOWN. `compact` shows the category name only and may wrap.
 */
export function EvidenceBadge({ info, mode, compact = false }: { info: EvidenceInfo; mode?: unknown; compact?: boolean }) {
  const conflict = mode !== undefined && evidenceConflictsWithMode(info.raw, mode);
  const title = `${info.label}: ${info.detail}${info.raw !== null ? ` · API evidence value: ${info.raw}` : ''}`;
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      <span
        className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-bold uppercase tracking-wide ring-1 ring-inset ${compact ? 'whitespace-normal' : 'whitespace-nowrap'} ${EVIDENCE_CLASS[info.kind]}`}
        title={title}
      >
        <span aria-hidden="true">{EVIDENCE_ICON[info.kind]}</span>
        <span className="sr-only">Evidence: </span>
        {compact ? info.short : info.label}
      </span>
      {conflict ? (
        <StatusPill level="error" title="The response's evidence label and its mode field disagree">
          evidence ≠ mode ({String(mode)})
        </StatusPill>
      ) : null}
    </span>
  );
}

/** Convenience: badge straight from an API `evidence` value. */
export function Evidence({ value, mode }: { value: unknown; mode?: unknown }) {
  return <EvidenceBadge info={evidenceInfo(value)} mode={mode} />;
}

const DECISION_STYLE: Record<DecisionKind, { icon: string; cls: string; title: string }> = {
  buy: {
    icon: '▲',
    cls: 'bg-emerald-600 text-white ring-emerald-300/50',
    title: 'BUY: an approved strategy signalled an entry and no risk block applied (the risk engine still sizes and confirms).',
  },
  sell: {
    icon: '▼',
    cls: 'bg-red-600 text-white ring-red-300/50',
    title: "SELL: an open position's own strategy signalled an exit.",
  },
  hold: {
    icon: '■',
    cls: 'bg-zinc-200 text-zinc-800 ring-zinc-400/60 dark:bg-zinc-700 dark:text-zinc-100 dark:ring-zinc-500/60',
    title: 'HOLD: no action (including when no validated strategy exists).',
  },
  suspend: {
    icon: '‖',
    cls: 'bg-amber-400 text-zinc-950 ring-amber-600/60',
    title: 'SUSPEND: a global risk block applies (kill switch, halt, stale data, unreconciled state, …).',
  },
  unknown: {
    icon: '?',
    cls: 'bg-transparent text-zinc-600 ring-zinc-400 dark:text-zinc-300 dark:ring-zinc-500',
    title: 'Unrecognised decision value',
  },
};

/** BUY / SELL / HOLD / SUSPEND badge: colour + icon + word, never colour alone. */
export function DecisionBadge({ value }: { value: unknown }) {
  const kind = decisionKind(value);
  const s = DECISION_STYLE[kind];
  const text = kind === 'unknown' ? (typeof value === 'string' && value ? value : 'unknown') : kind.toUpperCase();
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded px-2 py-0.5 text-xs font-bold tracking-wide ring-1 ring-inset ${s.cls}`}
      title={s.title}
    >
      <span aria-hidden="true">{s.icon}</span>
      {text}
    </span>
  );
}

/** PASS / FAIL / INCONCLUSIVE (and DEV_PASS) verdict pill. */
export function VerdictPill({ value }: { value: unknown }) {
  const text = typeof value === 'string' && value.trim() ? value : value === null || value === undefined ? 'unavailable' : JSON.stringify(value);
  return <StatusPill level={verdictLevel(value)}>{text}</StatusPill>;
}
