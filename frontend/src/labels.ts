/**
 * Pure classification helpers for the control-centre pages: evidence labels, decision / verdict
 * styling and limit utilisation. Unknown or missing input is always classified as "unknown",
 * never as the reassuring case.
 */
import { isFiniteNumber, type Level } from './format';

// ---------------------------------------------------------------- evidence

/**
 * Evidence categories, weakest to strongest. Every label in the UI uses one of these names:
 * Historical research, Locked holdout, Experimental shadow, Experimental paper trading,
 * Approved paper trading, Exchange testnet, Real-money trading. `backtest+paper` is the combined
 * label of the models endpoint; `unknown` is anything unrecognised.
 */
export type EvidenceKind =
  | 'backtest'
  | 'holdout'
  | 'shadow'
  | 'experimental'
  | 'paper'
  | 'testnet'
  | 'live'
  | 'backtest+paper'
  | 'unknown';

export interface EvidenceInfo {
  kind: EvidenceKind;
  /** Badge text, e.g. "Production paper account (approved strategies only, simulated fills)". */
  label: string;
  /** Category name only, e.g. "Approved paper trading" (narrow places such as column headers). */
  short: string;
  /** One-sentence explanation for the tooltip / small print. */
  detail: string;
  /** The raw value as received (for the tooltip), or null if missing. */
  raw: string | null;
}

const EVIDENCE: Record<Exclude<EvidenceKind, 'unknown'>, { label: string; short: string; detail: string }> = {
  backtest: {
    label: 'Historical research (backtest)',
    short: 'Historical research',
    detail:
      'Development research simulated on past market data (walk-forward backtest, simulated fills). Not account performance and no guarantee of future results.',
  },
  holdout: {
    label: 'Locked holdout',
    short: 'Locked holdout',
    detail:
      'Sealed out-of-sample data, opened only once for a frozen candidate that passed every development gate, with owner authorization.',
  },
  shadow: {
    label: 'Experimental shadow (signals only)',
    short: 'Experimental shadow',
    detail: 'Signals logged in real time without opening positions. No P&L, not validation.',
  },
  experimental: {
    label: 'Experimental paper trading (simulated fills)',
    short: 'Experimental paper trading',
    detail:
      'Research account with simulated fills and a virtual balance. Not approved validation and never promotes a strategy automatically.',
  },
  paper: {
    label: 'Production paper account (approved strategies only, simulated fills)',
    short: 'Approved paper trading',
    detail:
      'Production paper account: only owner-approved strategies may trade, with simulated fills and no real money. Not proof of live profitability.',
  },
  testnet: {
    label: 'Exchange testnet (test funds)',
    short: 'Exchange testnet',
    detail:
      'Exchange execution checks with test funds (order placement, fills, cancellation). Says nothing about strategy profitability.',
  },
  live: {
    label: 'Real-money trading',
    short: 'Real-money trading',
    detail: 'Results of the live account, traded with real money.',
  },
  'backtest+paper': {
    label: 'Historical research + Approved paper trading',
    short: 'Historical research + Approved paper trading',
    detail:
      'Research / validation results from historical data combined with paper-trading state (simulated fills). None of it is real-money performance.',
  },
};

/**
 * Accepted spellings per category: the API's `evidence` values ("paper", "live", "backtest",
 * "backtest+paper", "experimental paper") and the evidence-type keys of GET /api/v3/comparison.
 */
const EVIDENCE_ALIASES: Record<Exclude<EvidenceKind, 'unknown'>, readonly string[]> = {
  backtest: ['backtest', 'historical backtest', 'historical_backtest', 'historical research'],
  holdout: ['locked_holdout', 'locked holdout'],
  shadow: ['experimental_shadow', 'experimental shadow'],
  experimental: ['experimental paper', 'experimental_paper', 'experimental paper trading'],
  paper: ['paper', 'approved_prospective_paper', 'approved paper', 'approved paper trading'],
  testnet: ['exchange_testnet', 'exchange testnet', 'testnet'],
  live: ['live', 'real_money', 'real money', 'real-money trading'],
  'backtest+paper': ['backtest+paper', 'paper+backtest'],
};

const ALIAS_TO_KIND = new Map<string, EvidenceKind>(
  (Object.entries(EVIDENCE_ALIASES) as Array<[EvidenceKind, readonly string[]]>).flatMap(([kind, names]) =>
    names.map((n): [string, EvidenceKind] => [n, kind]),
  ),
);

function norm(v: unknown): string | null {
  return typeof v === 'string' && v.trim() ? v.trim().toLowerCase() : null;
}

/** Badge information for an `evidence` value (or a comparison evidence-type key) reported by the API. */
export function evidenceInfo(v: unknown): EvidenceInfo {
  const raw = typeof v === 'string' ? v : v === null || v === undefined ? null : JSON.stringify(v);
  const n = norm(v);
  const kind: EvidenceKind = (n !== null ? ALIAS_TO_KIND.get(n) : undefined) ?? 'unknown';
  if (kind === 'unknown') {
    return {
      kind,
      label: 'EVIDENCE UNKNOWN',
      short: 'Evidence unknown',
      detail: `The API did not report a recognised evidence label (${raw === null ? 'missing' : JSON.stringify(raw)}). Treat these figures as unverified.`,
      raw,
    };
  }
  return { kind, ...EVIDENCE[kind], raw };
}

/**
 * Evidence for V1 endpoints that carry no `evidence` field: the backend derives evidence from
 * the trading mode ("live" -> live, otherwise paper), so the same mapping applies to `mode`.
 * Only exactly "paper" or "live" are accepted.
 */
export function evidenceFromMode(mode: unknown): EvidenceInfo {
  const n = norm(mode);
  if (n === 'paper' || n === 'live') {
    const info = evidenceInfo(n);
    return { ...info, detail: `${info.detail} (Derived from the response's mode field.)` };
  }
  return evidenceInfo(mode === undefined ? null : `mode=${String(mode)}`);
}

/** True when an endpoint's evidence contradicts its own mode (e.g. evidence "live" in paper mode). */
export function evidenceConflictsWithMode(evidence: unknown, mode: unknown): boolean {
  const e = evidenceInfo(evidence).kind;
  const m = norm(mode);
  if (e === 'live') return m !== 'live';
  if (e === 'paper') return m === 'live';
  return false;
}

// ---------------------------------------------------------------- decisions

export type DecisionKind = 'buy' | 'sell' | 'hold' | 'suspend' | 'unknown';

export function decisionKind(v: unknown): DecisionKind {
  switch (typeof v === 'string' ? v.trim().toUpperCase() : '') {
    case 'BUY':
      return 'buy';
    case 'SELL':
      return 'sell';
    case 'HOLD':
      return 'hold';
    case 'SUSPEND':
      return 'suspend';
    default:
      return 'unknown';
  }
}

// ---------------------------------------------------------------- verdicts / eligibility

/** Research / validation verdicts: PASS (and DEV_PASS) ok, FAIL error, INCONCLUSIVE warn. */
export function verdictLevel(v: unknown): Level {
  switch (typeof v === 'string' ? v.trim().toUpperCase() : '') {
    case 'PASS':
    case 'DEV_PASS':
      return 'ok';
    case 'FAIL':
      return 'error';
    case 'INCONCLUSIVE':
      return 'warn';
    default:
      return 'unknown';
  }
}

/** Live eligibility: only the exact string "ELIGIBLE" is ok; "NOT ELIGIBLE" is error. */
export function eligibilityLevel(v: unknown): Level {
  const s = typeof v === 'string' ? v.trim().toUpperCase().replace(/[_-]+/g, ' ') : '';
  if (s === 'ELIGIBLE') return 'ok';
  if (s === 'NOT ELIGIBLE') return 'error';
  return 'unknown';
}

/** Registry mode of a strategy entry. */
export function strategyMode(v: unknown): 'paper' | 'shadow' | 'unknown' {
  const n = norm(v);
  return n === 'paper' || n === 'shadow' ? n : 'unknown';
}

// ---------------------------------------------------------------- utilisation

export const UTIL_WARN = 0.5;
export const UTIL_ERROR = 0.8;

/** Utilisation (value / limit) to a level: < 50 % ok, 50–80 % warn, >= 80 % error. */
export function utilisationLevel(u: unknown): Level {
  if (!isFiniteNumber(u)) return 'unknown';
  if (u >= UTIL_ERROR) return 'error';
  if (u >= UTIL_WARN) return 'warn';
  return 'ok';
}

export function utilisationText(u: unknown): string {
  if (!isFiniteNumber(u)) return 'unavailable';
  if (u >= 1) return 'limit reached';
  if (u >= UTIL_ERROR) return 'near limit';
  if (u >= UTIL_WARN) return 'elevated';
  return 'within limit';
}

/** Bar fill in percent, clamped to 0–100; null when utilisation is unavailable. */
export function meterFillPct(u: unknown): number | null {
  if (!isFiniteNumber(u)) return null;
  return Math.min(100, Math.max(0, u * 100));
}

/** value / limit, only when both are finite and the limit is positive. */
export function ratioOf(value: unknown, limit: unknown): number | null {
  if (!isFiniteNumber(value) || !isFiniteNumber(limit) || limit <= 0) return null;
  return value / limit;
}
