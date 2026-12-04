import { decisionKind, evidenceConflictsWithMode, evidenceInfo, verdictLevel, type DecisionKind, type EvidenceInfo, type EvidenceKind } from '../labels';
import { StatusPill } from './Display';

const EVIDENCE_CLASS: Record<EvidenceKind, string> = {
  paper: 'bg-sky-100 text-sky-900 ring-sky-600/40 dark:bg-sky-950 dark:text-sky-200 dark:ring-sky-400/50',
  live: 'bg-red-700 text-white ring-red-300/60',
  backtest: 'bg-violet-100 text-violet-900 ring-violet-600/40 dark:bg-violet-950 dark:text-violet-200 dark:ring-violet-400/50',
  'backtest+paper':
    'bg-violet-100 text-violet-900 ring-violet-600/40 dark:bg-violet-950 dark:text-violet-200 dark:ring-violet-400/50',
  experimental: 'bg-teal-100 text-teal-900 ring-teal-600/40 dark:bg-teal-950 dark:text-teal-200 dark:ring-teal-400/50',
  unknown: 'bg-amber-400 text-zinc-950 ring-amber-600/60',
};

const EVIDENCE_ICON: Record<EvidenceKind, string> = {
  paper: '◇',
  live: '●',
  backtest: '◷',
  'backtest+paper': '◷',
  experimental: '△',
  unknown: '?',
};

/**
 * Prominent evidence label for every performance figure: PAPER (simulated fills),
 * LIVE (real money), Historical backtest, EXPERIMENTAL PAPER, or EVIDENCE UNKNOWN.
 */
export function EvidenceBadge({ info, mode }: { info: EvidenceInfo; mode?: unknown }) {
  const conflict = mode !== undefined && evidenceConflictsWithMode(info.raw, mode);
  const title = `${info.detail}${info.raw !== null ? ` · API evidence value: ${info.raw}` : ''}`;
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      <span
        className={`inline-flex items-center gap-1 whitespace-nowrap rounded px-1.5 py-0.5 text-[11px] font-bold uppercase tracking-wide ring-1 ring-inset ${EVIDENCE_CLASS[info.kind]}`}
        title={title}
      >
        <span aria-hidden="true">{EVIDENCE_ICON[info.kind]}</span>
        <span className="sr-only">Evidence: </span>
        {info.label}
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
