/**
 * Table cell class names and a minimal class merger (pure module, unit tested).
 *
 * Tailwind resolves conflicting utilities by their order in the generated stylesheet, not by their
 * order in the class attribute. `.whitespace-nowrap` is emitted after `.whitespace-normal`, so a cell
 * written as `${TD} whitespace-normal` (TD already containing `whitespace-nowrap`) still renders
 * nowrap. Text cells that must wrap use TD_WRAP / TH_WRAP, or `cls(...)`, which keep exactly one
 * whitespace utility (the last one given). Numeric cells (TD_NUM / TH_NUM) stay nowrap.
 */

const WHITESPACE = /^whitespace-/;

/**
 * Join class names; of the unprefixed `whitespace-*` utilities only the LAST one is kept, so a later
 * `whitespace-normal` really overrides an earlier `whitespace-nowrap`. Other classes pass through.
 */
export function cls(...parts: Array<string | false | null | undefined>): string {
  const tokens = parts
    .filter((p): p is string => typeof p === 'string' && p.length > 0)
    .join(' ')
    .split(/\s+/)
    .filter(Boolean);
  let lastWs = -1;
  tokens.forEach((t, i) => {
    if (WHITESPACE.test(t)) lastWs = i;
  });
  return tokens.filter((t, i) => !WHITESPACE.test(t) || i === lastWs).join(' ');
}

/** The single `whitespace-*` utility a class string ends up with (null if none). */
export function whitespaceOf(className: string): string | null {
  const ws = className.split(/\s+/).filter((t) => WHITESPACE.test(t));
  if (ws.length > 1) return 'conflict';
  return ws[0] ?? null;
}

export const TH =
  'sticky top-0 z-10 whitespace-nowrap border-b border-zinc-200 bg-white px-3 py-1.5 text-left font-medium text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400';
export const TH_NUM = `${TH} text-right`;
/** Header cell whose text may wrap. */
export const TH_WRAP = cls(TH, 'whitespace-normal');

export const TD = 'whitespace-nowrap border-b border-zinc-100 px-3 py-1.5 align-top dark:border-zinc-800/70';
/** Numeric cell: right-aligned, tabular digits, never wraps. */
export const TD_NUM = `${TD} text-right tabular-nums`;
/** Text cell that wraps long content (names, reasons, JSON) instead of widening the table. */
export const TD_WRAP = cls(TD, 'whitespace-normal break-words');
