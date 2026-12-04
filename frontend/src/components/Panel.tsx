import { Component, useId, type ErrorInfo, type ReactNode } from 'react';
import type { Slot } from '../useDashboard';
import { DateTime } from './Display';

interface BoundaryProps {
  resetKey: unknown;
  children: ReactNode;
}

interface BoundaryState {
  error: Error | null;
}

/** Keeps a rendering problem in one panel (e.g. an unexpected response shape) from blanking the page. */
export class PanelErrorBoundary extends Component<BoundaryProps, BoundaryState> {
  state: BoundaryState = { error: null };

  static getDerivedStateFromError(error: unknown): BoundaryState {
    return { error: error instanceof Error ? error : new Error(String(error)) };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('Panel render failed', error, info.componentStack);
  }

  componentDidUpdate(prev: BoundaryProps): void {
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null });
  }

  render() {
    if (this.state.error) {
      return (
        <p role="alert" className="text-sm text-red-700 dark:text-red-400">
          This panel could not display the API response: {this.state.error.message}
        </p>
      );
    }
    return this.props.children;
  }
}

interface PanelProps<T> {
  title: string;
  slot: Slot<T>;
  endpoint?: string;
  right?: (data: T) => ReactNode;
  className?: string;
  children: (data: T) => ReactNode;
}

/**
 * Card wrapper with per-panel loading / error / stale handling. When a refresh fails but older
 * data exists, the old data stays visible but dimmed, with the error and its timestamp above it.
 */
export function Panel<T>({ title, slot, endpoint, right, className = '', children }: PanelProps<T>) {
  const headingId = useId();
  const data = slot.data;
  return (
    <section
      aria-labelledby={headingId}
      className={`min-w-0 rounded-lg border border-zinc-200 bg-white shadow-sm dark:border-zinc-800 dark:bg-zinc-900 ${className}`}
    >
      <header className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-zinc-100 px-3 py-2 dark:border-zinc-800">
        <h2 id={headingId} className="text-sm font-semibold">
          {title}
        </h2>
        <div className="flex min-w-0 flex-wrap items-center gap-2 text-xs text-zinc-500 dark:text-zinc-400">
          {data !== null && right ? right(data) : null}
          {endpoint ? <code className="hidden text-[11px] sm:inline">{endpoint}</code> : null}
        </div>
      </header>
      <div className="p-3">
        {slot.error ? (
          <div
            role="alert"
            className="mb-3 rounded-md border border-red-300 bg-red-50 px-2.5 py-2 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300"
          >
            <span className="font-semibold">Failed to load{endpoint ? ` ${endpoint}` : ''}:</span> {slot.error}
            {data !== null && slot.okAt ? (
              <span className="mt-0.5 block text-xs">
                Showing stale data from the last successful fetch at <DateTime date={slot.okAt} />.
              </span>
            ) : null}
          </div>
        ) : null}
        {data !== null ? (
          <PanelErrorBoundary resetKey={slot.okAt?.getTime()}>
            <div className={slot.error ? 'opacity-60' : undefined}>{children(data)}</div>
          </PanelErrorBoundary>
        ) : slot.error ? null : (
          <p className="text-sm text-zinc-500 dark:text-zinc-400">Loading…</p>
        )}
      </div>
    </section>
  );
}
