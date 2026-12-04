import { describe, expect, it } from 'vitest';
import {
  DEFAULT_EXPERIMENT_NOTE,
  DEFAULT_RESERVED_NOTE,
  ERRORS_REASON,
  KNOWN_EVIDENCE_KEYS,
  NOT_MEANINGFUL_TEXT,
  NOT_STARTED_REASON,
  SIMULATED_LABEL,
  TIME_TO_EVIDENCE_LABEL,
  UNAVAILABLE_TEXT,
  accountEvidence,
  accountView,
  apiReasons,
  balanceView,
  bannerText,
  cellMetrics,
  checkpointView,
  configIntegrity,
  displayMetric,
  errorsByExperiment,
  evidenceCell,
  evidenceColumns,
  executionQualityView,
  experimentStatus,
  experimentVerdictLevel,
  failedChecks,
  formatMetric,
  formatSignificant,
  observationProgress,
  progressText,
  reasonFor,
  regimeList,
  significanceNote,
  slippageReason,
  splitVerdict,
  timeToEvidenceView,
  tradeStatsUsable,
  validationStatus,
  withheldReason,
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
  const KINDS: MetricKind[] = ['int', 'num2', 'num4', 'sig3', 'pct', 'signedPct', 'money', 'signedMoney', 'hours', 'days', 'text', 'code', 'time', 'verdict', 'status', 'validation', 'yesno'];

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
    for (const v of [a.closedTrades, a.wins, a.losses, a.realizedUsdt, a.realizedReturn, a.maxDrawdown, a.feesUsdt]) {
      expect(v).toBeNull();
    }
    expect(reasonFor(a, 'closed_trades')).toBe(NOT_STARTED_REASON);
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
      totalEquity: 100.2, // older responses: `equity` only
      unrealizedUsdt: null,
      maxDrawdown: null,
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
    expect(NOT_MEANINGFUL_TEXT).toBe('sample below the protocol minimum: not statistically meaningful');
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
    approved_prospective_paper: 'Approved paper trading',
    exchange_testnet: 'Exchange testnet (execution checks with test funds; not strategy performance)',
    real_money: 'Real-money trading',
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
      // A known type without an API label is headed by the dashboard's category name.
      { key: 'locked_holdout', label: 'Locked holdout', fromApi: false },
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
    for (const label of ['Days elapsed', 'Closed trades', 'Net P&L', 'Net return', 'Total equity']) {
      expect(byLabel[label]?.value).toBeNull();
    }
    expect(byLabel['Closed trades']?.title).toBe(NOT_STARTED_REASON);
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
    expect(broken['Net P&L']).toBeNull();
  });

  it('indexes account errors by experiment id', () => {
    const m = errorsByExperiment([runningAccount({ errors: ['x'] }), { experiment_id: 'B', errors: [] }, null, 'junk']);
    expect(m.get('EXP_BO1H_v1')).toEqual(['x']);
    expect(m.get('B')).toEqual([]);
    expect(m.size).toBe(2);
    expect(errorsByExperiment(null).size).toBe(0);
  });
});

// ---------------------------------------------------------------- prospective-protocol fields

/** A running account as GET /api/v3/experiments reports it since the prospective protocol (v4). */
function protocolAccount(over: Record<string, unknown> = {}): Record<string, unknown> {
  return runningAccount({
    experiment_id: 'EXP_BO1H_v1',
    version: 'v1',
    label: 'V2 breakout 1h (C_breakout n55, volume z 1.5, 2xATR stop)',
    simulated: true,
    closed_trades: 0,
    wins: 0,
    losses: 0,
    win_rate: null,
    profit_factor: null,
    expectancy_usdt: null,
    per_trade_sharpe: null,
    daily_sharpe_annualized: null,
    realized_usdt: 0,
    unavailable: {
      win_rate: 'needs >= 10 closed trades (has 0)',
      profit_factor: 'needs >= 10 closed trades (has 0)',
      expectancy_usdt: 'needs >= 10 closed trades (has 0)',
      per_trade_sharpe: 'needs >= 30 closed trades (has 0)',
      daily_sharpe_annualized: 'needs >= 90 daily observations (has 0)',
      empty: '  ',
    },
    equity: 100,
    total_equity_usdt: 100,
    tradable_equity_usdt: 99,
    available_usdt: 99,
    reserved_usdt: 1,
    in_positions_usdt: 0,
    reserved_note:
      '1% of the virtual balance is held back by Freqtrade (tradable_balance_ratio 0.99) for fees/rounding. It is part of equity, not a loss.',
    net_pnl_usdt: 0,
    net_return: 0,
    unrealized_usdt: 0,
    fees_usdt: 0,
    max_drawdown: 0,
    exposure_fraction: 0,
    decision_coverage: 1,
    candles_expected: 6,
    candles_evaluated: 6,
    coverage_basis: '15m execution candles',
    regime: { 'ETH/USDT': 'stress', 'BTC/USDT': 'bull' },
    execution_quality: {
      basis: 'simulated dry-run fills (Freqtrade); not exchange executions',
      entries_measured: 0,
      entry_slippage_bp_mean: null,
      exits_measured: 0,
      exit_slippage_bp_mean: null,
      exit_reasons: {},
    },
    checkpoints: [
      { id: 'weekly_summary', due: '2026-12-07T00:06+00:00', kind: 'descriptive' },
      { id: 'initial_90d', due: '2027-03-04T19:10+00:00', kind: 'operational + descriptive review', reached: false },
      { id: 'trades_30', due: 'at 30 closed trades (0/30)', kind: 'futility look (non-binding)', reached: false },
    ],
    next_checkpoint: { id: 'initial_90d', due: '2027-03-04T19:10+00:00', kind: 'operational + descriptive review', reached: false },
    validation_status: 'COLLECTING',
    verdict: 'NOT VALIDATED - collecting evidence: day 0.0 of >= 90, 0 of 200 closed trades for the single confirmatory test',
    ...over,
  });
}

describe('null metrics render as "unavailable" with the API reason', () => {
  it('shows "unavailable" plus the reason, never 0, for a null metric', () => {
    expect(displayMetric('pct', null, 'needs >= 10 closed trades (has 0)')).toEqual({
      text: UNAVAILABLE_TEXT,
      unavailable: true,
      reason: 'needs >= 10 closed trades (has 0)',
    });
    expect(UNAVAILABLE_TEXT).toBe('unavailable');
    for (const v of [null, undefined, Number.NaN]) {
      expect(displayMetric('money', v).text).toBe('unavailable');
      expect(displayMetric('money', v).reason).toBeNull();
    }
    // A real zero stays a zero and carries no reason.
    expect(displayMetric('pct', 0, 'ignored')).toEqual({ text: '0.00%', unavailable: false, reason: null });
    expect(displayMetric('int', 0)).toMatchObject({ text: '0', unavailable: false });
  });

  it("takes each null metric's reason from the API's unavailable map", () => {
    const a = accountView(protocolAccount());
    expect(a.winRate).toBeNull();
    expect(reasonFor(a, 'win_rate')).toBe('needs >= 10 closed trades (has 0)');
    expect(reasonFor(a, 'profit_factor')).toBe('needs >= 10 closed trades (has 0)');
    expect(reasonFor(a, 'per_trade_sharpe')).toBe('needs >= 30 closed trades (has 0)');
    expect(reasonFor(a, 'daily_sharpe_annualized')).toBe('needs >= 90 daily observations (has 0)');
    // Reported values have no reason; real zeros pass through.
    expect(a.closedTrades).toBe(0);
    expect(reasonFor(a, 'closed_trades')).toBeNull();
    expect(a.netPnlUsdt).toBe(0);
    expect(displayMetric('signedMoney', a.netPnlUsdt).text).toBe('0.00');
  });

  it('gives a generic reason when the API sends a null without one', () => {
    const a = accountView(protocolAccount({ exposure_fraction: null, decision_coverage: null, candles_expected: 0, candles_evaluated: 0 }));
    expect(reasonFor(a, 'exposure_fraction')).toMatch(/not reported by the API/);
    expect(reasonFor(a, 'decision_coverage')).toBe('no execution candle has closed since the start yet');
    expect(a.candlesExpected).toBe(0);
  });

  it('keeps only non-empty string reasons', () => {
    expect(apiReasons({ a: 'x', b: '  ', c: 3, d: null })).toEqual({ a: 'x' });
    expect(apiReasons(null)).toEqual({});
    expect(apiReasons(['a'])).toEqual({});
  });

  it('withholds the placeholder balances of a not-started account with a reason', () => {
    // The backend reports total equity = virtual balance + 0 + 0 and net P&L 0 before the start.
    const a = accountView(
      protocolAccount({
        status: 'not_started',
        started_at: null,
        total_equity_usdt: 100,
        available_usdt: 99,
        net_pnl_usdt: 0,
        decision_coverage: null,
        candles_expected: 0,
        candles_evaluated: 0,
        downtime_hours: null,
        next_checkpoint: null,
        checkpoints: [],
        validation_status: 'NOT_STARTED',
      }),
    );
    for (const k of ['total_equity_usdt', 'available_usdt', 'reserved_usdt', 'net_pnl_usdt', 'net_return', 'candles_expected', 'decision_coverage', 'win_rate']) {
      expect(reasonFor(a, k)).toBe(NOT_STARTED_REASON);
    }
    expect([a.totalEquity, a.availableUsdt, a.netPnlUsdt, a.candlesExpected, a.candlesEvaluated]).toEqual([null, null, null, null, null]);
    expect(reasonFor(a, 'downtime_hours')).toBe(NOT_STARTED_REASON);
    expect(reasonFor(a, 'days_elapsed')).toBe(NOT_STARTED_REASON);
    // Starting capital is configuration and stays visible.
    expect(a.virtualBalance).toBe(100);
    expect(a.validation.kind).toBe('not_started');
    expect(a.nextCheckpoint).toBeNull();
  });

  it('withholds observed values of a started account whose response lists errors', () => {
    const a = accountView(protocolAccount({ errors: ['risk state unreadable: OperationalError'] }));
    expect(withheldReason({ started_at: STARTED, status: 'running', errors: ['x'] })).toBe(ERRORS_REASON);
    expect(a.totalEquity).toBeNull();
    expect(a.decisionCoverage).toBeNull();
    expect(a.executionQuality).toBeNull();
    expect(reasonFor(a, 'total_equity_usdt')).toBe(ERRORS_REASON);
    expect(withheldReason({ started_at: STARTED, status: 'running', errors: [] })).toBeNull();
  });
});

describe('total equity vs reserved balance', () => {
  it('shows total equity as reported (including the reserve) and the reserve separately with its note', () => {
    const b = balanceView(accountView(protocolAccount()));
    expect(b.starting.text).toBe('100.00');
    expect(b.total.text).toBe('100.00'); // not 99.00: the reserve is part of equity
    expect(b.available.text).toBe('99.00');
    expect(b.reserved.text).toBe('1.00');
    expect(b.inPositions.text).toBe('0.00');
    expect(b.reservedNote).toMatch(/part of equity, not a loss/);
  });

  it('prefers total_equity_usdt and falls back to equity only when it is absent', () => {
    expect(accountView(protocolAccount({ total_equity_usdt: 101.5, equity: 100 })).totalEquity).toBe(101.5);
    expect(accountView(protocolAccount({ total_equity_usdt: undefined, equity: 100.25 })).totalEquity).toBe(100.25);
    expect(accountView(protocolAccount({ tradable_equity_usdt: 99 })).tradableEquity).toBe(99);
  });

  it('uses a fixed "not a loss" note when the API sends none, and never fills a missing balance', () => {
    const b = balanceView(accountView(protocolAccount({ reserved_note: null, reserved_usdt: null, available_usdt: undefined })));
    expect(b.reservedNote).toBe(DEFAULT_RESERVED_NOTE);
    expect(DEFAULT_RESERVED_NOTE).toMatch(/not a loss/);
    expect(b.reserved).toMatchObject({ text: 'unavailable', unavailable: true });
    expect(b.available).toMatchObject({ text: 'unavailable', unavailable: true });
    expect(b.reserved.reason).toMatch(/not reported/);
    // Total equity is not recomputed from the other lines.
    expect(b.total.text).toBe('100.00');
  });
});

describe('financial validation status', () => {
  it('maps the protocol codes to badges', () => {
    expect(validationStatus('COLLECTING')).toMatchObject({ kind: 'collecting', level: 'info', label: 'collecting evidence', code: 'COLLECTING' });
    expect(validationStatus('COLLECTING').detail).toMatch(/NOT VALIDATED/);
    expect(validationStatus('FUTILITY')).toMatchObject({ kind: 'futility', level: 'error', label: 'futility flag' });
    expect(validationStatus('NOT_STARTED')).toMatchObject({ kind: 'not_started', level: 'unknown', label: 'not started' });
    expect(validationStatus(' not started ').kind).toBe('not_started');
    expect(validationStatus('READY_FOR_CONFIRMATORY_TEST')).toMatchObject({ kind: 'ready', level: 'warn' });
    expect(validationStatus('CONFIRMATORY_TEST_DONE')).toMatchObject({ kind: 'confirmatory_done', level: 'info' });
  });

  it('shows unknown codes as unknown and never as a pass', () => {
    expect(validationStatus('VALIDATED')).toMatchObject({ kind: 'unknown', level: 'unknown', label: 'VALIDATED', code: 'VALIDATED' });
    for (const v of [null, undefined, '', 7]) {
      expect(validationStatus(v)).toMatchObject({ kind: 'unknown', label: 'validation status unavailable', code: null });
    }
    for (const v of ['COLLECTING', 'FUTILITY', 'NOT_STARTED', 'READY_FOR_CONFIRMATORY_TEST', 'CONFIRMATORY_TEST_DONE', 'PASS', 'VALIDATED']) {
      expect(validationStatus(v).level).not.toBe('ok');
    }
  });

  it('colours a NOT VALIDATED verdict as a warning and keeps its explanation', () => {
    const v = 'NOT VALIDATED - collecting evidence: day 0.0 of >= 90, 0 of 200 closed trades for the single confirmatory test';
    expect(splitVerdict(v)?.head).toBe('NOT VALIDATED');
    expect(splitVerdict(v)?.rest).toMatch(/^collecting evidence: day 0\.0/);
    expect(experimentVerdictLevel(v)).toBe('warn');
  });
});

describe('account fields of the prospective protocol', () => {
  it('reads label, version, coverage, downtime and the next checkpoint as reported', () => {
    const a = accountView(protocolAccount());
    expect(a).toMatchObject({
      label: 'V2 breakout 1h (C_breakout n55, volume z 1.5, 2xATR stop)',
      version: 'v1',
      decisionCoverage: 1,
      candlesEvaluated: 6,
      candlesExpected: 6,
      coverageBasis: '15m execution candles',
      downtimeHours: 0,
      uptimeFraction: 1,
      exposureFraction: 0,
    });
    expect(a.validation.kind).toBe('collecting');
    expect(a.nextCheckpoint).toMatchObject({ id: 'initial_90d', due: '2027-03-04T19:10+00:00', reached: false });
    expect(a.nextCheckpoint?.dueTime?.toISOString()).toBe('2027-03-04T19:10:00.000Z');
    expect(a.checkpoints?.map((c) => c.id)).toEqual(['weekly_summary', 'initial_90d', 'trades_30']);
    expect(a.regime).toEqual([
      { pair: 'BTC/USDT', regime: 'bull' },
      { pair: 'ETH/USDT', regime: 'stress' },
    ]);
  });

  it('keeps a trade-count checkpoint as text, not a date', () => {
    const c = checkpointView({ id: 'trades_30', due: 'at 30 closed trades (0/30)', kind: 'futility look (non-binding)', reached: false });
    expect(c).toMatchObject({ due: 'at 30 closed trades (0/30)', dueTime: null, reached: false });
    expect(checkpointView({ id: 'weekly_summary', due: '2026-12-07T00:06+00:00' })?.reached).toBeNull();
    expect(checkpointView(null)).toBeNull();
    expect(regimeList(undefined)).toBeNull();
  });

  it('reports execution quality without filling unmeasured slippage', () => {
    const q = executionQualityView({ entries_measured: 0, entry_slippage_bp_mean: null, exits_measured: 3, exit_slippage_bp_mean: 1.25, exit_reasons: { roi: 1, stop_loss: 2 } });
    expect(q).toMatchObject({ entrySlippageBp: null, exitSlippageBp: 1.25, exitsMeasured: 3 });
    expect(q?.exitReasons).toEqual([
      { reason: 'stop_loss', count: 2 },
      { reason: 'roi', count: 1 },
    ]);
    expect(slippageReason(0, 'entries')).toBe('no entries measured yet');
    expect(slippageReason(null, 'exits')).toMatch(/not reported/);
    expect(executionQualityView('x')).toBeNull();
  });

  it("shows the time-to-evidence estimate only when the API sends one, labelled as an estimate", () => {
    expect(accountView(protocolAccount()).timeToEvidence).toBeNull();
    const t = timeToEvidenceView({ expected_trades_per_month: 2.5, months_to_30_trades: 12, months_to_200_trades: null, assumption: 'research-period frequency' });
    expect(t).toEqual({ tradesPerMonth: 2.5, monthsTo30: 12, monthsTo200: null, assumption: 'research-period frequency' });
    expect(TIME_TO_EVIDENCE_LABEL).toMatch(/^ESTIMATE/);
    expect(TIME_TO_EVIDENCE_LABEL).toMatch(/not a result/);
  });

  it('labels every account SIMULATED · experimental paper and flags a contradicting API', () => {
    expect(SIMULATED_LABEL).toBe('SIMULATED · experimental paper');
    expect(accountEvidence({ simulated: true, evidence: 'experimental paper' })).toMatchObject({ text: SIMULATED_LABEL, consistent: true });
    expect(accountEvidence({ simulated: true, evidence: 'experimental paper' }).detail).toMatch(/not approved validation/);
    // Older responses without `simulated` are still consistent; an explicit false or another evidence is not.
    expect(accountEvidence({ evidence: 'experimental paper' }).consistent).toBe(true);
    expect(accountEvidence({ simulated: false, evidence: 'experimental paper' }).consistent).toBe(false);
    expect(accountEvidence({ simulated: true, evidence: 'paper' }).consistent).toBe(false);
    expect(accountView(protocolAccount()).evidence.consistent).toBe(true);
  });
});

describe('exchange testnet evidence column', () => {
  it('is a known evidence type and gets its own column from the labels map', () => {
    expect(KNOWN_EVIDENCE_KEYS).toContain('exchange_testnet');
    const labels = { experimental_paper: 'Experimental paper trading', exchange_testnet: 'Exchange testnet (execution checks)', real_money: 'Real-money trading' };
    expect(evidenceColumns(labels, []).map((c) => c.key)).toEqual(['experimental_paper', 'exchange_testnet', 'real_money']);
    // Without an API label it is headed "Exchange testnet", not the raw key.
    const rows = [{ candidate: 'BO_V3@4h', exchange_testnet: { available: false, reason: 'testnet checks not run yet' } }];
    expect(evidenceColumns({}, rows)).toEqual([{ key: 'exchange_testnet', label: 'Exchange testnet', fromApi: false }]);
  });

  it('shows the reason when unavailable and its own fields when available', () => {
    expect(evidenceCell({ available: false, reason: 'testnet checks not run yet (needs owner-created testnet keys)' })).toEqual({
      available: false,
      status: null,
      reason: 'testnet checks not run yet (needs owner-created testnet keys)',
    });
    const m = cellMetrics('exchange_testnet', {
      available: true,
      all_passed: false,
      finished_at: '2026-12-04T18:00:00+00:00',
      scope: 'exchange execution behaviour with test funds - says nothing about strategy profitability',
    }) as Metric[];
    expect(m.map((x) => [x.label, x.value])).toEqual([
      ['All passed', false],
      ['Finished', '2026-12-04T18:00:00+00:00'],
      ['Scope', 'exchange execution behaviour with test funds - says nothing about strategy profitability'],
    ]);
    expect(formatMetric('yesno', false)).toBe('no');
    expect(formatMetric('yesno', true)).toBe('yes');
    expect(formatMetric('yesno', 'true')).toBeNull();
  });

  it("carries the paper cell's own unavailable reasons and validation status", () => {
    const cell = {
      available: true,
      experiment_id: 'EXP_BO1H_v1',
      status: 'running',
      started_at: STARTED,
      days_elapsed: 0.03,
      closed_trades: 0,
      win_rate: null,
      net_pnl_usdt: 0,
      max_drawdown: 0,
      validation_status: 'COLLECTING',
      unavailable: { win_rate: 'needs >= 10 closed trades (has 0)' },
    };
    const byLabel = Object.fromEntries((cellMetrics('experimental_paper', cell, []) as Metric[]).map((x) => [x.label, x]));
    expect(byLabel['Win rate']).toMatchObject({ value: null, title: 'needs >= 10 closed trades (has 0)' });
    expect(byLabel['Validation']).toMatchObject({ kind: 'validation', value: 'COLLECTING' });
    expect(byLabel['Max drawdown']?.value).toBe(0);
    expect(byLabel['Net P&L']?.value).toBe(0);
  });
});
