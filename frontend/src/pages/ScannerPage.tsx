import type { ScannerItem, ScannerV2 } from '../api';
import { reasonList } from '../format';
import { decisionKind, type DecisionKind } from '../labels';
import { ENDPOINTS } from '../routing';
import type { DashboardState } from '../useDashboard';
import { DecisionBadge } from '../components/Badges';
import { ApiErrors, Cli, EmptyState, KV, Na, Num, Qty, Str, SubHeading, Time } from '../components/Display';
import { Panel } from '../components/Panel';

function List({ value, empty }: { value: unknown; empty: string }) {
  const list = reasonList(value);
  if (list === null) return <Na />;
  if (list.length === 0) return <span className="text-zinc-500 dark:text-zinc-400">{empty}</span>;
  return (
    <ul className="list-inside list-disc space-y-0.5">
      {list.map((r, i) => (
        <li key={i} className="break-words">
          {r}
        </li>
      ))}
    </ul>
  );
}

function PairCard({ it }: { it: ScannerItem }) {
  return (
    <li className="min-w-0 rounded-md border border-zinc-200 p-3 dark:border-zinc-800">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <span className="font-mono text-sm font-semibold">{typeof it.pair === 'string' ? it.pair : <Na />}</span>
        <DecisionBadge value={it.decision} />
      </div>
      <KV
        rows={[
          [
            'Last close',
            <span className="text-base font-semibold">
              <Qty value={it.last_close} />
            </span>,
          ],
          ['Regime', <Str value={it.regime} mono />],
          ['Strategy', <Str value={it.strategy} mono />],
          ['Candle', <Time value={it.candle_ts} />],
          ['Recorded', <Time value={it.recorded_at} />],
          ['Prediction', <Num value={it.prediction} digits={5} />],
          ['Uncertainty', <Num value={it.prediction_uncertainty} digits={5} />],
        ]}
      />
      <div className="mt-2.5 space-y-2 text-sm">
        <div>
          <SubHeading>Reasons</SubHeading>
          <List value={it.reasons} empty="none given" />
        </div>
        <div>
          <SubHeading>Shadow entries (logged only, never trade)</SubHeading>
          <List value={it.shadow_entries} empty="none" />
        </div>
      </div>
    </li>
  );
}

const ORDER: DecisionKind[] = ['buy', 'sell', 'suspend', 'hold', 'unknown'];

function counts(items: ScannerItem[]): string {
  const c: Record<DecisionKind, number> = { buy: 0, sell: 0, hold: 0, suspend: 0, unknown: 0 };
  for (const it of items) c[decisionKind(it.decision)] += 1;
  return ORDER.filter((k) => c[k] > 0)
    .map((k) => `${c[k]} ${k.toUpperCase()}`)
    .join(' · ');
}

function ScannerBody({ s }: { s: ScannerV2 }) {
  const items = [...s.items].sort((a, b) => String(a?.pair).localeCompare(String(b?.pair)));
  return (
    <div className="space-y-3">
      <ApiErrors errors={s.errors} />
      {items.length === 0 ? (
        <EmptyState>No scanner decisions recorded yet. The bot records one per pair on every closed candle.</EmptyState>
      ) : (
        <ul className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
          {items.map((it, i) => (
            <PairCard key={`${String(it?.pair)}|${i}`} it={it} />
          ))}
        </ul>
      )}
      <p className="text-xs text-zinc-500 dark:text-zinc-400">
        Latest decision per pair from the bot&apos;s decision engine. BUY = an approved strategy signalled and no risk
        block applied (the risk engine still sizes and confirms every order); SUSPEND = a global risk block is active;
        HOLD includes “no validated strategy”. Prediction / uncertainty are shown only when the model reports them.
        This page cannot act on a decision; operator commands such as <Cli>make status</Cli> run on the host.
      </p>
    </div>
  );
}

export function ScannerPage({ state }: { state: DashboardState }) {
  return (
    <Panel
      title="Market scanner"
      slot={state.scanner}
      endpoint={ENDPOINTS.scanner}
      right={(s) => <span>{s.items.length === 0 ? 'no pairs' : counts(s.items)}</span>}
    >
      {(s) => <ScannerBody s={s} />}
    </Panel>
  );
}
