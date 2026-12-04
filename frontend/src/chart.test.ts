import { describe, expect, it } from 'vitest';
import { CHART_H, CHART_PAD_Y, CHART_W, buildGeometry, nearestIndex, toSeries } from './chart';

describe('toSeries', () => {
  it('keeps only valid points, sorted by time, and counts the dropped ones', () => {
    const items = [
      { ts: '2026-12-04T12:10:00Z', v: 3 },
      { ts: '2026-12-04T12:00:00Z', v: 1 },
      { ts: null, v: 2 },
      { ts: '2026-12-04T12:05:00Z', v: null },
      { ts: '2026-12-04T12:05:00Z', v: Number.NaN },
    ];
    const { points, dropped } = toSeries(items, (x) => x.ts, (x) => x.v);
    expect(points.map((p) => p.v)).toEqual([1, 3]);
    expect(dropped).toBe(3);
  });
});

describe('buildGeometry', () => {
  const pts = [
    { t: 0, v: 100 },
    { t: 1000, v: 110 },
    { t: 3000, v: 90 },
  ];

  it('needs at least two points', () => {
    expect(buildGeometry([])).toBeNull();
    expect(buildGeometry([{ t: 0, v: 1 }])).toBeNull();
  });

  it('places x by time and maps the max to the top, min to the bottom', () => {
    const g = buildGeometry(pts);
    expect(g).not.toBeNull();
    if (!g) return;
    expect(g.xs).toEqual([0, CHART_W / 3, CHART_W]);
    expect(g.yOfMax).toBeCloseTo(CHART_PAD_Y);
    expect(g.yOfMin).toBeCloseTo(CHART_H - CHART_PAD_Y);
    expect(g.min).toBe(90);
    expect(g.max).toBe(110);
    expect(g.path.startsWith('M0.00,')).toBe(true);
  });

  it('hangs drawdown from zero at the top when inverted and zero-based', () => {
    const dd = [
      { t: 0, v: 0 },
      { t: 1, v: 0.05 },
      { t: 2, v: 0.02 },
    ];
    const g = buildGeometry(dd, { zeroBased: true, invert: true });
    expect(g).not.toBeNull();
    if (!g) return;
    expect(g.yBase).toBeCloseTo(CHART_PAD_Y); // 0 at the top
    expect(g.yOfMax).toBeCloseTo(CHART_H - CHART_PAD_Y); // deepest drawdown at the bottom
    expect(g.area.endsWith('Z')).toBe(true);
  });

  it('draws a flat series without dividing by zero', () => {
    const g = buildGeometry([
      { t: 0, v: 0 },
      { t: 1, v: 0 },
    ], { zeroBased: true, invert: true });
    expect(g).not.toBeNull();
    expect(g?.ys.every((y) => Number.isFinite(y))).toBe(true);
  });
});

describe('nearestIndex', () => {
  it('finds the closest x', () => {
    const xs = [0, 10, 20, 30];
    expect(nearestIndex(xs, -5)).toBe(0);
    expect(nearestIndex(xs, 14)).toBe(1);
    expect(nearestIndex(xs, 16)).toBe(2);
    expect(nearestIndex(xs, 99)).toBe(3);
    expect(nearestIndex([], 1)).toBe(-1);
  });
});
