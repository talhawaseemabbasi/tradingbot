import { describe, expect, it } from 'vitest';
import {
  decisionKind,
  eligibilityLevel,
  evidenceConflictsWithMode,
  evidenceFromMode,
  evidenceInfo,
  meterFillPct,
  ratioOf,
  strategyMode,
  utilisationLevel,
  utilisationText,
  verdictLevel,
} from './labels';

describe('evidence labels', () => {
  it('labels paper and live explicitly', () => {
    expect(evidenceInfo('paper')).toMatchObject({ kind: 'paper', label: 'PAPER (simulated fills)', raw: 'paper' });
    expect(evidenceInfo('live')).toMatchObject({ kind: 'live', label: 'LIVE (real money)' });
    expect(evidenceInfo(' LIVE ').kind).toBe('live');
  });

  it('labels research numbers as historical backtest', () => {
    expect(evidenceInfo('backtest').label).toBe('Historical backtest');
    expect(evidenceInfo('historical backtest').kind).toBe('backtest');
    expect(evidenceInfo('backtest+paper')).toMatchObject({
      kind: 'backtest+paper',
      label: 'Historical backtest + PAPER (simulated fills)',
    });
  });

  it('labels V3 research accounts as experimental paper, not as paper or unknown', () => {
    expect(evidenceInfo('experimental paper')).toMatchObject({
      kind: 'experimental',
      label: 'EXPERIMENTAL PAPER (simulated fills)',
      raw: 'experimental paper',
    });
    expect(evidenceInfo('experimental_paper').kind).toBe('experimental');
    expect(evidenceInfo('experimental paper').detail).toMatch(/not production validation/i);
    expect(evidenceInfo('experimental').kind).toBe('unknown');
    expect(evidenceConflictsWithMode('experimental paper', 'paper')).toBe(false);
  });

  it('never assumes a reassuring label for missing or unexpected values', () => {
    for (const v of [null, undefined, '', 'demo', 'testnet', 1, {}]) {
      const info = evidenceInfo(v);
      expect(info.kind).toBe('unknown');
      expect(info.label).toBe('EVIDENCE UNKNOWN');
    }
  });

  it('derives evidence from mode only for exactly paper / live', () => {
    expect(evidenceFromMode('paper').kind).toBe('paper');
    expect(evidenceFromMode('live').label).toBe('LIVE (real money)');
    expect(evidenceFromMode('paper').detail).toContain('mode field');
    expect(evidenceFromMode('backtest').kind).toBe('unknown');
    expect(evidenceFromMode(undefined).kind).toBe('unknown');
  });

  it('flags evidence that contradicts the response mode', () => {
    expect(evidenceConflictsWithMode('live', 'paper')).toBe(true);
    expect(evidenceConflictsWithMode('paper', 'live')).toBe(true);
    expect(evidenceConflictsWithMode('paper', 'paper')).toBe(false);
    expect(evidenceConflictsWithMode('live', 'live')).toBe(false);
    expect(evidenceConflictsWithMode('backtest+paper', 'paper')).toBe(false);
  });
});

describe('decisions, verdicts, eligibility', () => {
  it('classifies decisions case-insensitively', () => {
    expect(decisionKind('BUY')).toBe('buy');
    expect(decisionKind('sell')).toBe('sell');
    expect(decisionKind(' Hold ')).toBe('hold');
    expect(decisionKind('SUSPEND')).toBe('suspend');
    expect(decisionKind('LONG')).toBe('unknown');
    expect(decisionKind(null)).toBe('unknown');
  });

  it('colours verdicts', () => {
    expect(verdictLevel('PASS')).toBe('ok');
    expect(verdictLevel('DEV_PASS')).toBe('ok');
    expect(verdictLevel('FAIL')).toBe('error');
    expect(verdictLevel('INCONCLUSIVE')).toBe('warn');
    expect(verdictLevel('pass')).toBe('ok');
    expect(verdictLevel('MAYBE')).toBe('unknown');
    expect(verdictLevel(undefined)).toBe('unknown');
  });

  it('only treats exactly ELIGIBLE as eligible', () => {
    expect(eligibilityLevel('NOT ELIGIBLE')).toBe('error');
    expect(eligibilityLevel('not_eligible')).toBe('error');
    expect(eligibilityLevel('ELIGIBLE')).toBe('ok');
    expect(eligibilityLevel('ELIGIBLE?')).toBe('unknown');
    expect(eligibilityLevel(null)).toBe('unknown');
  });

  it('reads strategy registry modes', () => {
    expect(strategyMode('paper')).toBe('paper');
    expect(strategyMode('SHADOW')).toBe('shadow');
    expect(strategyMode('live')).toBe('unknown');
  });
});

describe('utilisation', () => {
  it('maps utilisation to a colour level', () => {
    expect(utilisationLevel(0)).toBe('ok');
    expect(utilisationLevel(0.49)).toBe('ok');
    expect(utilisationLevel(0.5)).toBe('warn');
    expect(utilisationLevel(0.79)).toBe('warn');
    expect(utilisationLevel(0.8)).toBe('error');
    expect(utilisationLevel(1.7)).toBe('error');
    expect(utilisationLevel(null)).toBe('unknown');
    expect(utilisationLevel(Number.NaN)).toBe('unknown');
  });

  it('describes utilisation in words', () => {
    expect(utilisationText(0.1)).toBe('within limit');
    expect(utilisationText(0.6)).toBe('elevated');
    expect(utilisationText(0.9)).toBe('near limit');
    expect(utilisationText(1)).toBe('limit reached');
    expect(utilisationText(undefined)).toBe('unavailable');
  });

  it('clamps the meter fill and never invents one', () => {
    expect(meterFillPct(0.25)).toBe(25);
    expect(meterFillPct(1.5)).toBe(100);
    expect(meterFillPct(-0.2)).toBe(0);
    expect(meterFillPct(null)).toBeNull();
  });

  it('computes value / limit only for a positive finite limit', () => {
    expect(ratioOf(2, 4)).toBe(0.5);
    expect(ratioOf(0, 4)).toBe(0);
    expect(ratioOf(2, 0)).toBeNull();
    expect(ratioOf(2, null)).toBeNull();
    expect(ratioOf(null, 4)).toBeNull();
  });
});
