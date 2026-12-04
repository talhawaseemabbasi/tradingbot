/**
 * Pure geometry for the inline-SVG time-series charts (no chart library).
 *
 * Points are plotted at their real timestamps so gaps in the record stay visible. Nothing is
 * interpolated or smoothed: the path is a polyline through the received points only.
 */
import { isFiniteNumber, parseUtc } from './format';

/** SVG user space; the plot stretches to its box with non-scaling strokes. */
export const CHART_W = 1000;
export const CHART_H = 200;
export const CHART_PAD_Y = 12;

export interface SeriesPoint {
  /** Epoch milliseconds. */
  t: number;
  v: number;
}

export interface Geometry {
  xs: number[];
  ys: number[];
  /** Polyline through the points. */
  path: string;
  /** Closed area between the polyline and the baseline (`yBase`). */
  area: string;
  min: number;
  max: number;
  yOfMin: number;
  yOfMax: number;
  /** y of the domain's low end (the bottom normally, the top when inverted). */
  yBase: number;
}

export interface GeometryOptions {
  /** Include 0 in the value domain (used for drawdown). */
  zeroBased?: boolean;
  /** Larger values are drawn lower (drawdown hangs down from 0 at the top). */
  invert?: boolean;
}

/**
 * Keep only points with a parseable timestamp and a finite value, sorted by time.
 * Returns the kept points and how many were dropped so the UI can say so.
 */
export function toSeries<T>(
  items: readonly T[],
  ts: (item: T) => unknown,
  value: (item: T) => unknown,
): { points: SeriesPoint[]; dropped: number } {
  const points: SeriesPoint[] = [];
  for (const it of items) {
    const d = parseUtc(ts(it));
    const v = value(it);
    if (d && isFiniteNumber(v)) points.push({ t: d.getTime(), v });
  }
  points.sort((a, b) => a.t - b.t);
  return { points, dropped: items.length - points.length };
}

export function buildGeometry(pts: readonly SeriesPoint[], opts: GeometryOptions = {}): Geometry | null {
  const first = pts[0];
  const last = pts[pts.length - 1];
  if (!first || !last || pts.length < 2) return null;
  const span = last.t - first.t;
  const xs = pts.map((p, i) => (span > 0 ? ((p.t - first.t) / span) * CHART_W : (i / (pts.length - 1)) * CHART_W));
  let min = Infinity;
  let max = -Infinity;
  for (const p of pts) {
    min = Math.min(min, p.v);
    max = Math.max(max, p.v);
  }
  let lo = opts.zeroBased ? Math.min(0, min) : min;
  let hi = opts.zeroBased ? Math.max(0, max) : max;
  if (hi === lo) {
    // Flat series: widen the domain symmetrically (or upwards from 0) so the line is drawable.
    const pad = Math.abs(lo) * 0.001 || (opts.zeroBased ? 0.01 : 1);
    if (opts.zeroBased && lo === 0) hi += pad;
    else {
      lo -= pad;
      hi += pad;
    }
  }
  const span01 = (v: number): number => (v - lo) / (hi - lo);
  const y = (v: number): number =>
    CHART_PAD_Y + (opts.invert ? span01(v) : 1 - span01(v)) * (CHART_H - 2 * CHART_PAD_Y);
  const ys = pts.map((p) => y(p.v));
  const path = xs.map((x, i) => `${i === 0 ? 'M' : 'L'}${x.toFixed(2)},${(ys[i] ?? 0).toFixed(2)}`).join('');
  const yBase = y(lo);
  const lastX = xs[xs.length - 1] ?? CHART_W;
  const firstX = xs[0] ?? 0;
  const area = `${path}L${lastX.toFixed(2)},${yBase.toFixed(2)}L${firstX.toFixed(2)},${yBase.toFixed(2)}Z`;
  return { xs, ys, path, area, min, max, yOfMin: y(min), yOfMax: y(max), yBase };
}

/** Index of the x closest to `x` (xs ascending). */
export function nearestIndex(xs: readonly number[], x: number): number {
  if (xs.length === 0) return -1;
  let lo = 0;
  let hi = xs.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if ((xs[mid] ?? 0) < x) lo = mid;
    else hi = mid;
  }
  return Math.abs((xs[lo] ?? 0) - x) <= Math.abs((xs[hi] ?? 0) - x) ? lo : hi;
}
