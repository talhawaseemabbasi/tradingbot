import { useMemo, useState, type KeyboardEvent, type PointerEvent } from 'react';
import type { EquityPoint, ListResponse } from '../api';
import { formatLocal, formatMoney, formatUtc, isFiniteNumber, parseUtc } from '../format';
import type { Slot } from '../useDashboard';
import { DateTime, EmptyState, Money, Pct, Pnl, TD, TD_NUM, TH, TH_NUM, TableWrap, Time } from './Display';
import { Panel } from './Panel';

// SVG user space. The plot stretches to its box (preserveAspectRatio="none"); strokes use
// vector-effect="non-scaling-stroke" and the hover dot/labels are HTML so nothing distorts.
const W = 1000;
const H = 200;
const PAD_Y = 12;
const TABLE_ROWS = 50;

interface Pt {
  t: number;
  v: number;
  src: EquityPoint;
}

interface Geometry {
  xs: number[];
  ys: number[];
  path: string;
  min: number;
  max: number;
  yOfMin: number;
  yOfMax: number;
}

function buildGeometry(pts: Pt[]): Geometry | null {
  const first = pts[0];
  const last = pts[pts.length - 1];
  if (!first || !last || pts.length < 2) return null;
  const span = last.t - first.t;
  // Time-proportional x so gaps in the record stay visible; index spacing only if all ts are equal.
  const xs = pts.map((p, i) => (span > 0 ? ((p.t - first.t) / span) * W : (i / (pts.length - 1)) * W));
  let min = Infinity;
  let max = -Infinity;
  for (const p of pts) {
    min = Math.min(min, p.v);
    max = Math.max(max, p.v);
  }
  let lo = min;
  let hi = max;
  if (hi === lo) {
    const pad = Math.abs(lo) * 0.001 || 1;
    lo -= pad;
    hi += pad;
  }
  const y = (v: number): number => PAD_Y + (1 - (v - lo) / (hi - lo)) * (H - 2 * PAD_Y);
  const ys = pts.map((p) => y(p.v));
  const path = xs.map((x, i) => `${i === 0 ? 'M' : 'L'}${x.toFixed(2)},${(ys[i] ?? 0).toFixed(2)}`).join('');
  return { xs, ys, path, min, max, yOfMin: y(min), yOfMax: y(max) };
}

function nearestIndex(xs: number[], x: number): number {
  let lo = 0;
  let hi = xs.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if ((xs[mid] ?? 0) < x) lo = mid;
    else hi = mid;
  }
  return Math.abs((xs[lo] ?? 0) - x) <= Math.abs((xs[hi] ?? 0) - x) ? lo : hi;
}

function pointLabel(p: Pt): string {
  const d = new Date(p.t);
  return `${formatLocal(d)}: equity ${formatMoney(p.v)} USDT`;
}

function EquityChart({ items }: { items: EquityPoint[] }) {
  const pts = useMemo(() => {
    const out: Pt[] = [];
    for (const p of items) {
      const d = parseUtc(p?.ts);
      if (d && isFiniteNumber(p.equity)) out.push({ t: d.getTime(), v: p.equity, src: p });
    }
    return out.sort((a, b) => a.t - b.t);
  }, [items]);
  const geom = useMemo(() => buildGeometry(pts), [pts]);
  const [active, setActive] = useState<number | null>(null);

  if (items.length === 0) return <EmptyState>No equity history recorded yet.</EmptyState>;
  if (!geom) {
    return (
      <EmptyState>
        Not enough equity history to draw a chart (need at least 2 valid points, have {pts.length}).
      </EmptyState>
    );
  }

  const skipped = items.length - pts.length;
  const firstPt = pts[0];
  const lastPt = pts[pts.length - 1];
  const activePt = active !== null ? pts[active] : undefined;
  const ax = active !== null ? (geom.xs[active] ?? 0) : 0;
  const ay = active !== null ? (geom.ys[active] ?? 0) : 0;

  const onPointer = (e: PointerEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    if (rect.width <= 0) return;
    const frac = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    setActive(nearestIndex(geom.xs, frac * W));
  };

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const lastIdx = pts.length - 1;
    const cur = active ?? lastIdx;
    let next: number | null = null;
    if (e.key === 'ArrowLeft') next = Math.max(0, cur - 1);
    else if (e.key === 'ArrowRight') next = Math.min(lastIdx, cur + 1);
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = lastIdx;
    else if (e.key === 'Escape') {
      setActive(null);
      return;
    }
    if (next !== null) {
      e.preventDefault();
      setActive(next);
    }
  };

  const summary =
    firstPt && lastPt
      ? `Equity chart, ${pts.length} points from ${formatLocal(new Date(firstPt.t))} to ${formatLocal(new Date(lastPt.t))}. ` +
        `Low ${formatMoney(geom.min)}, high ${formatMoney(geom.max)}, latest ${formatMoney(lastPt.v)} USDT. ` +
        'Use the left and right arrow keys to inspect points.'
      : 'Equity chart';

  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        {/* plot */}
        <div
          className="relative h-44 min-w-0 flex-1 cursor-crosshair touch-pan-y select-none rounded outline-none focus-visible:ring-2 focus-visible:ring-blue-600 sm:h-52"
          tabIndex={0}
          role="group"
          aria-label={summary}
          onPointerMove={onPointer}
          onPointerDown={onPointer}
          onPointerLeave={() => setActive(null)}
          onKeyDown={onKey}
          onFocus={() => setActive((a) => a ?? pts.length - 1)}
          onBlur={() => setActive(null)}
        >
          <svg
            viewBox={`0 0 ${W} ${H}`}
            preserveAspectRatio="none"
            className="absolute inset-0 h-full w-full overflow-visible"
            aria-hidden="true"
          >
            <line x1={0} x2={W} y1={geom.yOfMax} y2={geom.yOfMax} strokeWidth={1} vectorEffect="non-scaling-stroke" className="stroke-zinc-200 dark:stroke-zinc-700" />
            <line x1={0} x2={W} y1={geom.yOfMin} y2={geom.yOfMin} strokeWidth={1} vectorEffect="non-scaling-stroke" className="stroke-zinc-300 dark:stroke-zinc-600" />
            <path
              d={geom.path}
              fill="none"
              strokeWidth={2}
              strokeLinejoin="round"
              strokeLinecap="round"
              vectorEffect="non-scaling-stroke"
              className="stroke-[#257de0] dark:stroke-[#338ced]"
            />
          </svg>

          {activePt ? (
            <>
              <div
                className="pointer-events-none absolute inset-y-0 w-px bg-zinc-400 dark:bg-zinc-500"
                style={{ left: `${(ax / W) * 100}%` }}
              />
              <div
                className="pointer-events-none absolute h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-[#257de0] ring-2 ring-white dark:bg-[#338ced] dark:ring-zinc-900"
                style={{ left: `${(ax / W) * 100}%`, top: `${(ay / H) * 100}%` }}
              />
              <div
                className="pointer-events-none absolute top-1 z-20 w-max max-w-[14rem] rounded-md border border-zinc-200 bg-white/95 px-2 py-1.5 text-xs shadow-md dark:border-zinc-700 dark:bg-zinc-900/95"
                style={{
                  left: `${(ax / W) * 100}%`,
                  transform: ax > W * 0.55 ? 'translateX(calc(-100% - 10px))' : 'translateX(10px)',
                }}
              >
                <div className="mb-1 font-medium" title={formatUtc(new Date(activePt.t))}>
                  {formatLocal(new Date(activePt.t))}
                </div>
                <div className="grid grid-cols-[auto_auto] gap-x-3 gap-y-0.5">
                  <span className="text-zinc-500 dark:text-zinc-400">Equity</span>
                  <span className="text-right"><Money value={activePt.src.equity} /></span>
                  <span className="text-zinc-500 dark:text-zinc-400">HWM</span>
                  <span className="text-right"><Money value={activePt.src.hwm} /></span>
                  <span className="text-zinc-500 dark:text-zinc-400">Drawdown</span>
                  <span className="text-right"><Pct value={activePt.src.drawdown} /></span>
                  <span className="text-zinc-500 dark:text-zinc-400">Realized</span>
                  <span className="text-right"><Pnl value={activePt.src.realized} /></span>
                  <span className="text-zinc-500 dark:text-zinc-400">Unrealized</span>
                  <span className="text-right"><Pnl value={activePt.src.unrealized} /></span>
                  <span className="text-zinc-500 dark:text-zinc-400">Fees</span>
                  <span className="text-right"><Money value={activePt.src.fees} /></span>
                </div>
              </div>
            </>
          ) : null}
          <span className="sr-only" aria-live="polite">
            {activePt ? pointLabel(activePt) : ''}
          </span>
        </div>

        {/* right-hand value axis: only the observed high and low */}
        <div className="relative h-44 w-16 shrink-0 text-[11px] tabular-nums text-zinc-500 dark:text-zinc-400 sm:h-52 sm:w-20">
          <span className="absolute left-0 -translate-y-1/2" style={{ top: `${(geom.yOfMax / H) * 100}%` }} title="highest equity in range">
            {formatMoney(geom.max)}
          </span>
          {geom.max !== geom.min ? (
            <span className="absolute left-0 -translate-y-1/2" style={{ top: `${(geom.yOfMin / H) * 100}%` }} title="lowest equity in range">
              {formatMoney(geom.min)}
            </span>
          ) : null}
        </div>
      </div>

      <div className="flex justify-between gap-2 pr-[4.5rem] text-[11px] text-zinc-500 dark:text-zinc-400 sm:pr-[5.5rem]">
        <span>{firstPt ? <DateTime date={new Date(firstPt.t)} /> : null}</span>
        <span>{lastPt ? <DateTime date={new Date(lastPt.t)} /> : null}</span>
      </div>

      {skipped > 0 ? (
        <p className="text-xs text-amber-700 dark:text-amber-400">
          {skipped} point{skipped === 1 ? '' : 's'} not drawn (missing or invalid timestamp/equity).
        </p>
      ) : null}

      <details className="text-sm">
        <summary className="cursor-pointer text-xs text-zinc-500 dark:text-zinc-400">
          Data table (latest {Math.min(TABLE_ROWS, items.length)} of {items.length} points)
        </summary>
        <div className="mt-1.5">
          <TableWrap maxHeight="max-h-72">
            <thead>
              <tr>
                <th className={TH}>Time</th>
                <th className={TH_NUM}>Equity</th>
                <th className={TH_NUM}>Realized</th>
                <th className={TH_NUM}>Unrealized</th>
                <th className={TH_NUM}>Fees</th>
                <th className={TH_NUM}>HWM</th>
                <th className={TH_NUM}>Drawdown</th>
              </tr>
            </thead>
            <tbody>
              {items
                .slice(-TABLE_ROWS)
                .reverse()
                .map((p, i) => (
                  <tr key={`${p.ts}|${i}`}>
                    <td className={TD}><Time value={p.ts} /></td>
                    <td className={TD_NUM}><Money value={p.equity} /></td>
                    <td className={TD_NUM}><Pnl value={p.realized} /></td>
                    <td className={TD_NUM}><Pnl value={p.unrealized} /></td>
                    <td className={TD_NUM}><Money value={p.fees} /></td>
                    <td className={TD_NUM}><Money value={p.hwm} /></td>
                    <td className={TD_NUM}><Pct value={p.drawdown} /></td>
                  </tr>
                ))}
            </tbody>
          </TableWrap>
        </div>
      </details>
    </div>
  );
}

export function EquityPanel({ slot }: { slot: Slot<ListResponse<EquityPoint>> }) {
  return (
    <Panel
      title="Equity"
      slot={slot}
      endpoint="/api/equity?limit=2000"
      right={(d) => {
        const last = d.items[d.items.length - 1];
        return last ? (
          <span>
            latest <Money value={last.equity} /> USDT · drawdown <Pct value={last.drawdown} />
          </span>
        ) : null;
      }}
    >
      {(d) => <EquityChart items={d.items} />}
    </Panel>
  );
}
