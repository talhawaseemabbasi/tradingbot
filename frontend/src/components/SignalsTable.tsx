import type { ListResponse, Signal } from '../api';
import { flag, isFiniteNumber } from '../format';
import type { Slot } from '../useDashboard';
import { EmptyState, Na, Num, StatusPill, TD, TD_NUM, TH, TH_NUM, TableWrap, Time } from './Display';
import { Panel } from './Panel';

function DoPredict({ value }: { value: unknown }) {
  if (!isFiniteNumber(value)) return <Na />;
  if (value === 1) return <span className="tabular-nums">1</span>;
  return (
    <StatusPill level="warn" title="FreqAI do_predict ≠ 1: inputs flagged as outside the training distribution">
      {value}
    </StatusPill>
  );
}

function SignalCell({ value }: { value: unknown }) {
  const f = flag(value);
  if (f === null) return <Na />;
  return f ? <StatusPill level="info">Entry</StatusPill> : <span className="text-zinc-500 dark:text-zinc-400">None</span>;
}

function SignalsBody({ items }: { items: Signal[] }) {
  if (items.length === 0) return <EmptyState>No signals recorded yet.</EmptyState>;
  return (
    <TableWrap>
      <thead>
        <tr>
          <th className={TH}>Pair</th>
          <th className={TH}>Candle</th>
          <th className={TH_NUM}>Prediction</th>
          <th className={TH_NUM}>Threshold</th>
          <th className={TH_NUM} title="FreqAI do_predict (1 = inputs within the training distribution)">
            do_predict
          </th>
          <th className={TH}>Signal</th>
        </tr>
      </thead>
      <tbody>
        {items.map((s, i) => (
          <tr key={`${s.pair}|${s.candle_ts}|${i}`}>
            <td className={`${TD} font-mono`}>{s.pair ?? <Na />}</td>
            <td className={TD}>
              <Time value={s.candle_ts} />
            </td>
            <td className={TD_NUM}>
              <Num value={s.prediction} digits={5} />
            </td>
            <td className={TD_NUM}>
              <Num value={s.threshold} digits={5} />
            </td>
            <td className={TD_NUM}>
              <DoPredict value={s.do_predict} />
            </td>
            <td className={TD}>
              <SignalCell value={s.signal} />
            </td>
          </tr>
        ))}
      </tbody>
    </TableWrap>
  );
}

export function SignalsPanel({ slot }: { slot: Slot<ListResponse<Signal>> }) {
  return (
    <Panel
      title="Signals"
      slot={slot}
      endpoint="/api/signals?limit=50"
      right={(d) => <span>{d.items.length} shown, newest first</span>}
    >
      {(d) => <SignalsBody items={d.items} />}
    </Panel>
  );
}
