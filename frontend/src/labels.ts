/**
 * Pure classification helpers for the control-centre pages: evidence labels, decision / verdict
 * styling and limit utilisation. Unknown or missing input is always classified as "unknown",
 * never as the reassuring case.
 */
import { isFiniteNumber, type Level } from './format';

// ---------------------------------------------------------------- evidence

export type EvidenceKind = 'paper' | 'live' | 'backtest' | 'backtest+paper' | 'experimental' | 'unknown';

export interface EvidenceInfo {
  kind: EvidenceKind;
  /** Short badge text, e.g. "PAPER (simulated fills)". */
  label: string;
  /** One-sentence explanation for the tooltip / small print. */
  detail: string;
  /** The raw value as received (for the tooltip), or null if missing. */
  raw: string | null;
}

const EVIDENCE: Record<Exclude<EvidenceKind, 'unknown'>, { label: string; detail: string }> = {
  paper: {
    label: 'PAPER (simulated fills)',
    detail: 'Paper trading with simulated fills. Not real money and not proof of live profitability.',
  },
  live: {
    label: 'LIVE (real money)',
    detail: 'Results of the live account, traded with real money.',
  },
  backtest: {
    label: 'Historical backtest',
    detail: 'Simulated on past market data. Not account performance and no guarantee of future results.',
  },
  'backtest+paper': {
    label: 'Historical backtest + PAPER (simulated fills)',
    detail:
      'Research / validation results from historical data combined with paper-trading state. None of it is real-money performance.',
  },
  experimental: {
    label: 'EXPERIMENTAL PAPER (simulated fills)',
    detail:
      'Research account with simulated fills and a virtual balance. Not production validation and never promotes a strategy automatically.',
  },
};

function norm(v: unknown): string | null {
  return typeof v === 'string' && v.trim() ? v.trim().toLowerCase() : null;
}

/** Badge information for an `evidence` value reported by the API. */
export function evidenceInfo(v: unknown): EvidenceInfo {
  const raw = typeof v === 'string' ? v : v === null || v === undefined ? null : JSON.stringify(v);
  const n = norm(v);
  let kind: EvidenceKind = 'unknown';
  if (n === 'paper') kind = 'paper';
  else if (n === 'live') kind = 'live';
  else if (n === 'backtest' || n === 'historical backtest') kind = 'backtest';
  else if (n === 'backtest+paper' || n === 'paper+backtest') kind = 'backtest+paper';
  else if (n === 'experimental paper' || n === 'experimental_paper') kind = 'experimental';
  if (kind === 'unknown') {
    return {
      kind,
      label: 'EVIDENCE UNKNOWN',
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
