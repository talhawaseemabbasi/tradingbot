import type { ModeResolution } from '../format';

/**
 * Prominent trading-mode banner, driven only by the `mode` field the API reports.
 * PAPER is neutral blue; LIVE is red; anything uncertain is said out loud, never assumed.
 */
export function ModeBanner({ mode }: { mode: ModeResolution }) {
  const base = 'w-full px-4 py-2 text-center text-sm font-bold tracking-wide sm:text-base';
  switch (mode.kind) {
    case 'paper':
      return (
        <div role="status" className={`${base} bg-blue-700 text-white`}>
          PAPER TRADING – simulated funds
        </div>
      );
    case 'live':
      return (
        <div role="alert" className={`${base} bg-red-700 text-white`}>
          <span aria-hidden="true">● </span>LIVE – REAL MONEY
        </div>
      );
    case 'conflict':
      return (
        <div role="alert" className={`${base} bg-red-700 text-white`}>
          MODE UNCLEAR – endpoints report different modes ({mode.values.join(', ')}). Treat as LIVE until resolved.
        </div>
      );
    case 'unknown':
      return (
        <div
          role="alert"
          className={`${base} ${mode.lastKnown === 'live' ? 'bg-red-700 text-white' : 'bg-amber-400 text-zinc-950'}`}
        >
          MODE UNKNOWN – {mode.reason}
        </div>
      );
  }
}
