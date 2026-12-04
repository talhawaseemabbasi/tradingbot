import { describe, expect, it } from 'vitest';
import {
  DEFAULT_EXPERIMENT_NOTE,
  NOT_MEANINGFUL_TEXT,
  accountView,
  bannerText,
  cellMetrics,
  configIntegrity,
  errorsByExperiment,
  evidenceCell,
  evidenceColumns,
  experimentStatus,
  experimentVerdictLevel,
  failedChecks,
  formatMetric,
  formatSignificant,
  observationProgress,
  progressText,
  significanceNote,
  splitVerdict,
  tradeStatsUsable,
  type Metric,
  type MetricKind,
} from './experiments';

const STARTED = '2026-12-04T12:00:00+00:00';

/** Shape of a running account as backend/trademind/experiments.py reports it. */
function runningAccount(over: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    experiment_id: 'EXP_BO1H_v1',
    evidence: 'experimental paper',
    counts_as_production_validation: false,
    status: 'running',
    strategies: [{ id: 'exp_bo1h', family: 'C_breakout', tf: '1h', params: { n: 20 }, allowed_regimes: ['bull'] }],
    virtual_balance_usdt: 100,
    started_at: STARTED,
    config_hash: 'abc123',
    config_intact: true,
    code_changed_since_start: false,
    days_elapsed: 0.5,
    days_remaining_to_minimum: 89.5,
    closed_trades: 2,
    wins: 1,
    losses: 1,
    win_rate: 0.5,
    profit_factor: null,
    expectancy_usdt: 0.1,
    mean_trade_return: 0.001,
    trade_return_sd: null,
    realized_usdt: 0.2,
    realized_return: 0.002,
    max_drawdown_realized: 0.01,
    fees_usdt: 0.08,
    statistically_meaningful: false,
    open_positions: [],
    recent_trades: [],
    equity: 100.2,
    unrealized_usdt: null,
    max_drawdown_sampled: null,
    heartbeat_age_s: 42,
    halts: [],
    kill_switch: false,
    process_blocks: null,
    downtime_hours: 0,
    uptime_fraction: 1,
    outages: [],
    verdict: 'INCONCLUSIVE - minimum observation period not reached',
    errors: [],
    ...over,
  };
}

/** Not-started account: the backend fills trade aggregates with 0 / 0.0 and days_elapsed with 0. */
function notStartedAccount(): Record<string, unknown> {
  return runningAccount({
    status: 'not_started',
    started_at: null,
    config_intact: false,
    code_changed_since_start: false,
    days_elapsed: 0,
    days_remaining_to_minimum: null,
    closed_trades: 0,
    wins: 0,
    losses: 0,
    win_rate: null,
    expectancy_usdt: null,
    realized_usdt: 0,
    realized_return: 0,
    max_drawdown_realized: 0,
    fees_usdt: 0,
    equity: null,
    heartbeat_age_s: null,
    halts: null,
    downtime_hours: null,
    uptime_fraction: null,
    errors: ['no trade database yet', 'no risk state yet'],
  });
}

describe('banner', () => {
  it("uses the API's note when present and the fixed disclaimer otherwise", () => {
    expect(bannerText('  Research only.  ')).toBe('Research only.');
    for (const v of [null, undefined, '', '   ', 42]) expect(bannerText(v)).toBe(DEFAULT_EXPERIMENT_NOTE);
    expect(DEFAULT_EXPERIMENT_NOTE).toMatch(/NOT production validation/);
    expect(DEFAULT_EXPERIMENT_NOTE).toMatch(/100 USDT virtual/);
  });
});

describe('status badge mapping', () => {
  it('maps every API status to its level and label', () => {
    expect(experimentStatus('running')).toMatchObject({ kind: 'running', level: 'ok', label: 'running' });
    expect(experimentStatus('stale')).toMatchObject({ kind: 'stale', level: 'warn' });
    expect(experimentStatus('halted')).toMatchObject({ kind: 'halted', level: 'error' });
    expect(experimentStatus('not_started')).toMatchObject({ kind: 'not_started', level: 'info', label: 'not started' });
    expect(experimentStatus(' Not Started ').kind).toBe('not_started');
  });

  it('never shows an unknown or missing status as running', () => {
    expect(experimentStatus('paused')).toMatchObject({ kind: 'unknown', level: 'unknown', label: 'paused' });
    for (const v of [null, undefined, '', 1, {}]) {
      expect(experimentStatus(v)).toMatchObject({ kind: 'unknown', level: 'unknown', label: 'status unavailable' });
    }
  });
});

describe('90-day minimum observation progress', () => {
  it('derives the minimum and fraction from the API values', () => {
    const p = observationProgress({ started_at: STARTED, status: 'running', days_elapsed: 0.5, days_remaining_to_minimum: 89.5 });
    expect(p).toMatchObject({ elapsed: 0.5, remaining: 89.5, minimum: 90, reached: false });
    expect(p.fraction).toBeCloseTo(0.5 / 90, 10);
    expect(progressText(p)).toBe('0.5 of 90 d');

    const half = observationProgress({ started_at: STARTED, days_elapsed: 45, days_remaining_to_minimum: 45 });
    expect(half.fraction).toBe(0.5);
    // Rounded API values still read as the 90-day minimum.
    expect(progressText(observationProgress({ started_at: STARTED, days_elapsed: 10.33, days_remaining_to_minimum: 79.67 }))).toBe(
      '10.3 of 90 d',
    );
  });

  it('is complete once nothing remains', () => {
    const p = observationProgress({ started_at: STARTED, days_elapsed: 95.25, days_remaining_to_minimum: 0 });
    expect(p).toEqual({ elapsed: 95.25, remaining: 0, minimum: null, fraction: 1, reached: true });
    expect(progressText(p)).toBe('95.3 d · minimum reached');
  });

  it('is unavailable before the start, never 0 % from the placeholder days_elapsed = 0', () => {
    const p = observationProgress({ started_at: null, status: 'not_started', days_elapsed: 0, days_remaining_to_minimum: null });
    expect(p).toEqual({ elapsed: null, remaining: null, minimum: null, fraction: null, reached: null });
    expect(progressText(p)).toBeNull();
    expect(observationProgress({ started_at: STARTED, status: 'not_started', days_elapsed: 1, days_remaining_to_minimum: 89 }).fraction).toBeNull();
  });

  it('never fills a missing or invalid input', () => {
    expect(observationProgress({ started_at: STARTED, days_elapsed: null, days_remaining_to_minimum: 80 })).toMatchObject({
      elapsed: null,
      remaining: 80,
      fraction: null,
      minimum: null,
    });
    expect(observationProgress({ started_at: STARTED, days_elapsed: 3, days_remaining_to_minimum: null })).toMatchObject({
      elapsed: 3,
      fraction: null,
      reached: null,
    });
    expect(observationProgress({ started_at: STARTED, days_elapsed: -1, days_remaining_to_minimum: 5 }).elapsed).toBeNull();
    expect(observationProgress({ started_at: STARTED, days_elapsed: 1, days_remaining_to_minimum: Number.NaN }).fraction).toBeNull();
  });
});

describe('verdicts', () => {
  it('colours by the leading word and keeps the explanation', () => {
    const v = 'INCONCLUSIVE - minimum observation period not reached';
    expect(splitVerdict(v)).toEqual({ head: 'INCONCLUSIVE', rest: 'minimum observation period not reached' });
    expect(experimentVerdictLevel(v)).toBe('warn');
    expect(experimentVerdictLevel('OBSERVED - evaluate against the pre-registered forward criteria')).toBe('info');
    expect(experimentVerdictLevel('FAIL')).toBe('error');
    expect(splitVerdict('PASS')).toEqual({ head: 'PASS', rest: null });
    expect(experimentVerdictLevel(null)).toBe('unknown');
    expect(splitVerdict('')).toBeNull();
  });
});

describe('config integrity', () => {
  it('is intact only with config_intact true, no code change and the validation flag false', () => {
    expect(configIntegrity(runningAccount())).toEqual({ level: 'ok', label: 'intact', issues: [] });
  });

  it('warns when the config or the code changed since start', () => {
    const cfg = configIntegrity(runningAccount({ config_intact: false }));
    expect(cfg.level).toBe('warn');
    expect(cfg.label).toBe('config changed');
    const code = configIntegrity(runningAccount({ code_changed_since_start: true }));
    expect(code).toMatchObject({ level: 'warn', label: 'code changed' });
    expect(configIntegrity(runningAccount({ config_intact: false, code_changed_since_start: true })).label).toBe(
      'config changed · code changed',
    );
    expect(configIntegrity(runningAccount({ config_intact: null })).level).toBe('unknown');
  });

  it("does not report a not-started account's config_intact = false as a change", () => {
    expect(configIntegrity(notStartedAccount())).toMatchObject({ level: 'unknown', label: 'not started' });
  });

  it('flags an account that claims to count as production validation', () => {
    expect(configIntegrity(runningAccount({ counts_as_production_validation: true })).level).toBe('error');
    expect(configIntegrity(runningAccount({ counts_as_production_validation: undefined })).level).toBe('error');
  });
});

describe('null renders as unavailable, never 0', () => {
  const KINDS: MetricKind[] = ['int', 'num2', 'num4', 'sig3', 'pct', 'signedPct', 'money', 'signedMoney', 'hours', 'days', 'text', 'code', 'time', 'verdict', 'status'];

  it('formats every missing value as null (rendered as —, "unavailable")', () => {
    for (const k of KINDS) {
      for (const v of [null, undefined, Number.NaN, Number.POSITIVE_INFINITY]) expect(formatMetric(k, v)).toBeNull();
    }
  });

  it('still shows a real zero as zero', () => {
    expect(formatMetric('int', 0)).toBe('0');
    expect(formatMetric('pct', 0)).toBe('0.00%');
    expect(formatMetric('signedMoney', 0)).toBe('0.00');
    expect(formatMetric('hours', 0)).toBe('0.0 h');
    expect(formatMetric('days', 12.5)).toBe('12.5 d');
    expect(formatMetric('num4', 0.0028)).toBe('0.0028');
    expect(formatSignificant(0.10812)).toBe('0.108');
    expect(formatSignificant(0.000412)).toBe('0.000412');
  });

  it("withholds the backend's placeholder zeros of an account that has not started", () => {
    const a = accountView(notStartedAccount());
    expect(a.started).toBe(false);
    expect(a.statsUsable).toBe(false);
    for (const v of [a.closedTrades, a.wins, a.losses, a.realizedUsdt, a.realizedReturn, a.maxDrawdownRealized, a.feesUsdt]) {
      expect(v).toBeNull();
    }
    expect(a.progress.fraction).toBeNull();
    expect(a.status.kind).toBe('not_started');
    expect(a.errors).toEqual(['no trade database yet', 'no risk state yet']);
  });

  it('withholds trade aggregates of a started account whose response lists errors', () => {
    expect(tradeStatsUsable({ started_at: STARTED, status: 'running', errors: [] })).toBe(true);
    expect(tradeStatsUsable({ started_at: STARTED, status: 'running', errors: ['trade DB unreadable: OperationalError'] })).toBe(false);
    expect(accountView(runningAccount({ errors: ['trade DB unreadable: OperationalError'] })).realizedUsdt).toBeNull();
  });

  it('passes real values and nulls of a running account through unchanged', () => {
    const a = accountView(runningAccount());
    expect(a).toMatchObject({
      id: 'EXP_BO1H_v1',
      closedTrades: 2,
      winRate: 0.5,
      profitFactor: null, // no losing trade sum < 0 -> undefined, not 0
      realizedUsdt: 0.2,
      realizedReturn: 0.002,
      equity: 100.2,
      unrealizedUsdt: null,
      maxDrawdownSampled: null,
      downtimeHours: 0,
      uptimeFraction: 1,
      heartbeatAgeS: 42,
      verdict: 'INCONCLUSIVE - minimum observation period not reached',
    });
    expect(a.strategies).toEqual([{ id: 'exp_bo1h', family: 'C_breakout', tf: '1h', regimes: ['bull'], params: { n: 20 } }]);
    expect(a.integrity.level).toBe('ok');
  });

  it('tolerates a malformed account entry', () => {
    const a = accountView(null);
    expect(a.id).toBeNull();
    expect(a.closedTrades).toBeNull();
    expect(a.strategies).toBeNull();
    expect(a.status.kind).toBe('unknown');
  });

  it('warns about small samples unless the API says the sample is meaningful', () => {
    expect(significanceNote(false)).toBe(NOT_MEANINGFUL_TEXT);
    expect(NOT_MEANINGFUL_TEXT).toBe('n < 30 trades: not statistically meaningful');
    expect(significanceNote(true)).toBeNull();
    expect(significanceNote(undefined)).toMatch(/not reported/);
  });
});

describe('evidence comparison', () => {
  const LABELS = {
    historical_backtest: 'Historical backtest (development walk-forward, simulated fills)',
    locked_holdout: 'Locked holdout (sealed, not opened)',
    experimental_shadow: 'Experimental shadow (signals only, no positions)',
    experimental_paper: 'Experimental paper (research account, simulated fills)',
    approved_prospective_paper: 'Approved prospective paper',
    real_money: 'Real money',
  };

  it('takes column headers and their order from the API labels map', () => {
    const cols = evidenceColumns(LABELS, []);
    expect(cols.map((c) => c.key)).toEqual(Object.keys(LABELS));
    expect(cols.map((c) => c.label)).toEqual(Object.values(LABELS));
    expect(cols.every((c) => c.fromApi)).toBe(true);
    // A relabelled type shows the API's wording, not a built-in one.
    expect(evidenceColumns({ real_money: 'Live account (locked)' }, [])[0]).toEqual({
      key: 'real_money',
      label: 'Live account (locked)',
      fromApi: true,
    });
  });

  it('keeps evidence types the labels map forgot, headed by the raw key', () => {
    const rows = [{ candidate: 'X@4h', name: 'X', historical_backtest: { available: false, reason: 'r' }, new_type: { available: false } }];
    const cols = evidenceColumns({ historical_backtest: 'Historical', locked_holdout: '' }, rows);
    expect(cols).toEqual([
      { key: 'historical_backtest', label: 'Historical', fromApi: true },
      { key: 'locked_holdout', label: 'locked_holdout', fromApi: false },
      { key: 'new_type', label: 'new_type', fromApi: false },
    ]);
    expect(evidenceColumns(null, null)).toEqual([]);
  });

  it('shows "unavailable" plus the reason when available is false', () => {
    expect(evidenceCell({ available: false, status: 'SEALED - not opened', reason: 'owner authorization required' })).toEqual({
      available: false,
      status: 'SEALED - not opened',
      reason: 'owner authorization required',
    });
    expect(evidenceCell({ available: false })).toMatchObject({ available: false, reason: 'no reason given by the API' });
    expect(evidenceCell(undefined)).toMatchObject({ available: false, reason: 'not reported by the API' });
    // Without an explicit available: true, metrics are never shown.
    expect(evidenceCell({ trades: 3 })).toMatchObject({ available: false, reason: 'availability not reported by the API' });
    expect(evidenceCell({ available: true, trades: 3 })).toEqual({ available: true, data: { available: true, trades: 3 } });
  });

  it('extracts failed checks (false or "False")', () => {
    expect(failedChecks({ sample_size: false, holm: 'False', pf: true, dd: 'True', other: 'false', n: 0, x: null })).toEqual([
      'sample_size',
      'holm',
      'other',
    ]);
    expect(failedChecks({ a: true })).toEqual([]);
    expect(failedChecks(null)).toBeNull();
    expect(failedChecks(['sample_size'])).toBeNull();
  });

  it('shapes each cell from its own object only, never mixing evidence types', () => {
    const hist = { available: true, status: 'INCONCLUSIVE', trades: 149, expectancy_r: 0.0028, holm_p: 0.108, profit_factor: null };
    const m = cellMetrics('historical_backtest', hist) as Metric[];
    expect(m.map((x) => [x.label, x.value])).toEqual([
      ['Status', 'INCONCLUSIVE'],
      ['Trades', 149],
      ['Expectancy (R)', 0.0028],
      ['Holm p', 0.108],
      ['Profit factor', null],
    ]);
    expect(formatMetric('num2', m[4]?.value)).toBeNull();

    const shadow = cellMetrics('experimental_shadow', { available: true, shadow_id: 'c_breakout_4h', signals_logged: 3 });
    expect(shadow?.map((x) => x.value)).toEqual(['c_breakout_4h', 3]);
    expect(cellMetrics('locked_holdout', { available: true, status: 'OPENED' })).toBeNull();
  });

  it("withholds a not-started paper cell's placeholder zeros", () => {
    const cell = {
      available: true,
      experiment_id: 'EXP_ADAPT4H_v1',
      status: 'not_started',
      started_at: null,
      days_elapsed: 0,
      days_remaining_to_minimum: null,
      closed_trades: 0,
      win_rate: null,
      profit_factor: null,
      realized_usdt: 0,
      realized_return: 0,
      equity: null,
      max_drawdown_sampled: null,
      downtime_hours: null,
      verdict: 'INCONCLUSIVE - minimum observation period not reached',
    };
    const byLabel = Object.fromEntries((cellMetrics('experimental_paper', cell) as Metric[]).map((x) => [x.label, x]));
    for (const label of ['Days elapsed', 'Closed trades', 'Realized', 'Realized return']) {
      expect(byLabel[label]?.value).toBeNull();
    }
    expect(byLabel['Closed trades']?.title).toMatch(/placeholders/);
    expect(byLabel['Verdict']?.value).toBe(cell.verdict);
  });

  it('shows a started paper cell as reported, unless its account lists errors', () => {
    const cell = { available: true, experiment_id: 'EXP_BO4H_v1', status: 'running', started_at: STARTED, days_elapsed: 1.5, closed_trades: 0, realized_usdt: 0 };
    const ok = Object.fromEntries((cellMetrics('experimental_paper', cell, []) as Metric[]).map((x) => [x.label, x.value]));
    expect(ok['Closed trades']).toBe(0);
    expect(ok['Days elapsed']).toBe(1.5);
    const broken = Object.fromEntries(
      (cellMetrics('experimental_paper', cell, ['trade DB unreadable: OperationalError']) as Metric[]).map((x) => [x.label, x.value]),
    );
    expect(broken['Closed trades']).toBeNull();
    expect(broken['Realized']).toBeNull();
  });

  it('indexes account errors by experiment id', () => {
    const m = errorsByExperiment([runningAccount({ errors: ['x'] }), { experiment_id: 'B', errors: [] }, null, 'junk']);
    expect(m.get('EXP_BO1H_v1')).toEqual(['x']);
    expect(m.get('B')).toEqual([]);
    expect(m.size).toBe(2);
    expect(errorsByExperiment(null).size).toBe(0);
  });
});
