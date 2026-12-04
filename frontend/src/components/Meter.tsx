import type { ReactNode } from 'react';
import { formatPct, type Level } from '../format';
import { UTIL_ERROR, UTIL_WARN, meterFillPct, utilisationLevel, utilisationText } from '../labels';
import { Na, StatusPill } from './Display';

// Status palette (fixed): good / warning / critical. Always paired with the pill's icon + label.
const FILL: Record<Level, string> = {
  ok: 'bg-[#0aac23]',
  warn: 'bg-[#fbb315]',
  error: 'bg-[#dc3c3d]',
  unknown: 'bg-transparent',
  info: 'bg-[#338ced]',
};

/**
 * Utilisation meter: current value against its configured limit. The fill is the API's own
 * utilisation (value / limit), clamped to the track; the exact figures are printed below it.
 * Tick marks show the 50 % (warn) and 80 % (error) thresholds.
 */
export function Meter({
  label,
  utilisation,
  value,
  limit,
  note,
}: {
  label: string;
  utilisation: unknown;
  value: ReactNode;
  limit: ReactNode;
  note?: ReactNode;
}) {
  const level = utilisationLevel(utilisation);
  const fill = meterFillPct(utilisation);
  const pctText = formatPct(utilisation, 0);
  return (
    <div className="min-w-0 rounded-md border border-zinc-200 p-2.5 dark:border-zinc-800">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm font-medium">{label}</span>
        {pctText === null ? (
          <StatusPill level="unknown" title="utilisation unavailable">
            unavailable
          </StatusPill>
        ) : (
          <StatusPill level={level} title={`warn from ${UTIL_WARN * 100}% of limit, error from ${UTIL_ERROR * 100}%`}>
            {pctText} of limit · {utilisationText(utilisation)}
          </StatusPill>
        )}
      </div>
      <div
        role="meter"
        aria-label={`${label} utilisation`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={fill ?? undefined}
        aria-valuetext={pctText === null ? 'unavailable' : `${pctText} of limit`}
        className="relative mt-2 h-2.5 w-full overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800"
      >
        {fill !== null ? <div className={`h-full rounded-full ${FILL[level]}`} style={{ width: `${fill}%` }} /> : null}
        <span className="absolute inset-y-0 w-px bg-zinc-400/70 dark:bg-zinc-500/70" style={{ left: `${UTIL_WARN * 100}%` }} aria-hidden="true" />
        <span className="absolute inset-y-0 w-px bg-zinc-400/70 dark:bg-zinc-500/70" style={{ left: `${UTIL_ERROR * 100}%` }} aria-hidden="true" />
      </div>
      <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-zinc-500 dark:text-zinc-400">
        <span>
          current <span className="text-zinc-800 dark:text-zinc-200">{value ?? <Na />}</span>
        </span>
        <span>
          limit <span className="text-zinc-800 dark:text-zinc-200">{limit ?? <Na />}</span>
        </span>
      </div>
      {note ? <p className="mt-1 text-xs text-zinc-500 dark:text-zinc-400">{note}</p> : null}
    </div>
  );
}
