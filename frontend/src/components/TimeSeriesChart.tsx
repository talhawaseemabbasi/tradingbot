import { useMemo, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { CHART_H, CHART_W, buildGeometry, nearestIndex, type SeriesPoint } from '../chart';
import { formatLocal, formatUtc } from '../format';
import { DateTime, EmptyState, TD, TD_NUM, TH, TH_NUM, TableWrap } from './Display';

const TABLE_ROWS = 50;

// Single-series charts: one hue each, no legend (the heading names the series).
const COLORS = {
  blue: { stroke: 'stroke-[#257de0] dark:stroke-[#338ced]', fill: 'fill-[#257de0]/10 dark:fill-[#338ced]/15', dot: 'bg-[#257de0] dark:bg-[#338ced]' },
  red: { stroke: 'stroke-[#ec4647] dark:stroke-[#eb6263]', fill: 'fill-[#ec4647]/15 dark:fill-[#eb6263]/20', dot: 'bg-[#ec4647] dark:bg-[#eb6263]' },
} as const;

export interface TimeSeriesChartProps {
  /** Series name, e.g. "Equity". */
  name: string;
  /** Valid points, sorted by time (see `toSeries`). */
  points: SeriesPoint[];
  /** Points dropped because of a missing / invalid timestamp or value. */
  dropped: number;
  /** Total points received (for the empty state). */
  received: number;
  format: (v: number) => string | null;
  unit?: string;
  color: keyof typeof COLORS;
  /** Drawdown style: domain includes 0, larger values drawn lower, area filled from 0. */
  hanging?: boolean;
  emptyText: string;
}

/**
 * Inline-SVG line chart with crosshair tooltip, keyboard inspection (←/→/Home/End/Esc) and a
 * data table. Only received points are drawn; nothing is interpolated.
 */
export function TimeSeriesChart({
  name,
  points,
  dropped,
  received,
  format,
  unit = '',
  color,
  hanging = false,
  emptyText,
}: TimeSeriesChartProps) {
  const geom = useMemo(() => buildGeometry(points, { zeroBased: hanging, invert: hanging }), [points, hanging]);
  const [active, setActive] = useState<number | null>(null);
  const c = COLORS[color];
  const fmt = (v: number): string => `${format(v) ?? '—'}${unit ? ` ${unit}` : ''}`;

  if (received === 0) return <EmptyState>{emptyText}</EmptyState>;
  if (!geom) {
    return (
      <EmptyState>
        Not enough {name.toLowerCase()} history to draw a chart (need at least 2 valid points, have {points.length}).
      </EmptyState>
    );
  }

  const firstPt = points[0];
  const lastPt = points[points.length - 1];
  const activePt = active !== null ? points[active] : undefined;
  const ax = active !== null ? (geom.xs[active] ?? 0) : 0;
  const ay = active !== null ? (geom.ys[active] ?? 0) : 0;

  const onPointer = (e: PointerEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    if (rect.width <= 0) return;
    const frac = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    setActive(nearestIndex(geom.xs, frac * CHART_W));
  };

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const lastIdx = points.length - 1;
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
      ? `${name} chart, ${points.length} points from ${formatLocal(new Date(firstPt.t))} to ${formatLocal(new Date(lastPt.t))}. ` +
        `Low ${fmt(geom.min)}, high ${fmt(geom.max)}, latest ${fmt(lastPt.v)}. Use the left and right arrow keys to inspect points.`
      : `${name} chart`;

  // Axis labels: only observed values (and 0 for the drawdown baseline), never invented ticks.
  const axis: Array<{ y: number; text: string; title: string }> = hanging
    ? [
        { y: geom.yBase, text: format(0) ?? '0', title: `${name} baseline (0)` },
        ...(geom.max !== 0 ? [{ y: geom.yOfMax, text: format(geom.max) ?? '—', title: `largest ${name.toLowerCase()} in range` }] : []),
      ]
    : [
        { y: geom.yOfMax, text: format(geom.max) ?? '—', title: `highest ${name.toLowerCase()} in range` },
        ...(geom.max !== geom.min ? [{ y: geom.yOfMin, text: format(geom.min) ?? '—', title: `lowest ${name.toLowerCase()} in range` }] : []),
      ];

  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        <div
          className="relative h-40 min-w-0 flex-1 cursor-crosshair touch-pan-y select-none rounded outline-none focus-visible:ring-2 focus-visible:ring-blue-500 sm:h-48"
          tabIndex={0}
          role="group"
          aria-label={summary}
          onPointerMove={onPointer}
          onPointerDown={onPointer}
          onPointerLeave={() => setActive(null)}
          onKeyDown={onKey}
          onFocus={() => setActive((a) => a ?? points.length - 1)}
          onBlur={() => setActive(null)}
        >
          <svg
            viewBox={`0 0 ${CHART_W} ${CHART_H}`}
            preserveAspectRatio="none"
            className="absolute inset-0 h-full w-full overflow-visible"
            aria-hidden="true"
          >
            {axis.map((a, i) => (
              <line
                key={i}
                x1={0}
                x2={CHART_W}
                y1={a.y}
                y2={a.y}
                strokeWidth={1}
                vectorEffect="non-scaling-stroke"
                className="stroke-zinc-200 dark:stroke-zinc-700"
              />
            ))}
            {hanging ? <path d={geom.area} className={c.fill} stroke="none" /> : null}
            <path
              d={geom.path}
              fill="none"
              strokeWidth={2}
              strokeLinejoin="round"
              strokeLinecap="round"
              vectorEffect="non-scaling-stroke"
              className={c.stroke}
            />
          </svg>

          {activePt ? (
            <>
              <div
                className="pointer-events-none absolute inset-y-0 w-px bg-zinc-400 dark:bg-zinc-500"
                style={{ left: `${(ax / CHART_W) * 100}%` }}
              />
              <div
                className={`pointer-events-none absolute h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-white dark:ring-zinc-900 ${c.dot}`}
                style={{ left: `${(ax / CHART_W) * 100}%`, top: `${(ay / CHART_H) * 100}%` }}
              />
              <div
                className="pointer-events-none absolute top-1 z-20 w-max max-w-[13rem] rounded-md border border-zinc-200 bg-white/95 px-2 py-1.5 text-xs shadow-md dark:border-zinc-700 dark:bg-zinc-900/95"
                style={{
                  left: `${(ax / CHART_W) * 100}%`,
                  transform: ax > CHART_W * 0.55 ? 'translateX(calc(-100% - 10px))' : 'translateX(10px)',
                }}
              >
                <div className="mb-0.5 font-medium" title={formatUtc(new Date(activePt.t))}>
                  {formatLocal(new Date(activePt.t))}
                </div>
                <div className="flex justify-between gap-3">
                  <span className="text-zinc-500 dark:text-zinc-400">{name}</span>
                  <span className="tabular-nums">{fmt(activePt.v)}</span>
                </div>
              </div>
            </>
          ) : null}
          <span className="sr-only" aria-live="polite">
            {activePt ? `${formatLocal(new Date(activePt.t))}: ${name} ${fmt(activePt.v)}` : ''}
          </span>
        </div>

        <div className="relative h-40 w-16 shrink-0 text-[11px] tabular-nums text-zinc-500 dark:text-zinc-400 sm:h-48 sm:w-20">
          {axis.map((a, i) => (
            <span key={i} className="absolute left-0 -translate-y-1/2" style={{ top: `${(a.y / CHART_H) * 100}%` }} title={a.title}>
              {a.text}
            </span>
          ))}
        </div>
      </div>

      <div className="flex justify-between gap-2 pr-[4.5rem] text-[11px] text-zinc-500 dark:text-zinc-400 sm:pr-[5.5rem]">
        <span>{firstPt ? <DateTime date={new Date(firstPt.t)} /> : null}</span>
        <span>{lastPt ? <DateTime date={new Date(lastPt.t)} /> : null}</span>
      </div>

      {dropped > 0 ? (
        <p className="text-xs text-amber-700 dark:text-amber-400">
          {dropped} point{dropped === 1 ? '' : 's'} not drawn (missing or invalid timestamp/value).
        </p>
      ) : null}

      <details className="text-sm">
        <summary className="cursor-pointer text-xs text-zinc-500 dark:text-zinc-400">
          Data table (latest {Math.min(TABLE_ROWS, points.length)} of {points.length} points)
        </summary>
        <div className="mt-1.5">
          <TableWrap maxHeight="max-h-72">
            <thead>
              <tr>
                <th className={TH}>Time</th>
                <th className={TH_NUM}>
                  {name}
                  {unit ? ` (${unit})` : ''}
                </th>
              </tr>
            </thead>
            <tbody>
              {points
                .slice(-TABLE_ROWS)
                .reverse()
                .map((p, i) => (
                  <tr key={`${p.t}|${i}`}>
                    <td className={TD}>
                      <DateTime date={new Date(p.t)} />
                    </td>
                    <td className={TD_NUM}>{format(p.v) ?? '—'}</td>
                  </tr>
                ))}
            </tbody>
          </TableWrap>
        </div>
      </details>
    </div>
  );
}
