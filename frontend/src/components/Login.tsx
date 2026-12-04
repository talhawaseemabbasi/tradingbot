import { useEffect, useState, type FormEvent } from 'react';
import { api, describeError } from '../api';
import { resolveMode, type ModeResolution } from '../format';
import { ModeBanner } from './ModeBanner';

type HealthState = { kind: 'loading' } | { kind: 'ok'; mode: unknown } | { kind: 'error'; message: string };

/** Token prompt. The token is only kept in sessionStorage and sent as a Bearer header. */
export function Login({ message, onSubmit }: { message: string | null; onSubmit: (token: string) => void }) {
  const [value, setValue] = useState('');
  const [health, setHealth] = useState<HealthState>({ kind: 'loading' });

  // /api/health needs no auth: show backend reachability and mode before sign-in.
  useEffect(() => {
    const ctrl = new AbortController();
    api
      .health(ctrl.signal)
      .then((h) => setHealth({ kind: 'ok', mode: h.mode }))
      .catch((e: unknown) => {
        if (!ctrl.signal.aborted) setHealth({ kind: 'error', message: describeError(e) });
      });
    return () => ctrl.abort();
  }, []);

  const mode: ModeResolution =
    health.kind === 'ok'
      ? resolveMode([health.mode])
      : health.kind === 'loading'
        ? { kind: 'unknown', reason: 'checking /api/health…' }
        : { kind: 'unknown', reason: `/api/health failed (${health.message})` };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const token = value.trim();
    if (token) onSubmit(token);
  };

  return (
    <div className="min-h-screen">
      <ModeBanner mode={mode} />
      <main className="mx-auto flex max-w-md flex-col gap-4 px-4 py-10">
        <div>
          <h1 className="text-lg font-semibold">TradeMind control centre</h1>
          <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
            Read-only dashboard. It cannot place orders or change any setting.
          </p>
        </div>

        {message ? (
          <div
            role="alert"
            className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300"
          >
            {message}
          </div>
        ) : null}

        <form
          onSubmit={submit}
          className="flex flex-col gap-3 rounded-lg border border-zinc-200 bg-white p-4 shadow-sm dark:border-zinc-800 dark:bg-zinc-900"
        >
          <label htmlFor="api-token" className="text-sm font-medium">
            API token
          </label>
          <input
            id="api-token"
            type="password"
            // Discourage browser password managers from storing/autofilling the token
            // (Chrome ignores autocomplete="off" on password fields).
            autoComplete="new-password"
            data-1p-ignore="true"
            data-lpignore="true"
            data-bwignore="true"
            spellCheck={false}
            autoFocus
            value={value}
            onChange={(e) => setValue(e.target.value)}
            className="rounded-md border border-zinc-300 bg-white px-3 py-2 font-mono text-sm outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-600/30 dark:border-zinc-700 dark:bg-zinc-950"
            placeholder="TRADEMIND_API_TOKEN"
          />
          <button
            type="submit"
            disabled={!value.trim()}
            className="rounded-md bg-zinc-900 px-3 py-2 text-sm font-medium text-white hover:bg-zinc-700 disabled:cursor-not-allowed disabled:opacity-40 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-zinc-300"
          >
            Open dashboard
          </button>
          <p className="text-xs text-zinc-500 dark:text-zinc-400">
            Kept in this tab&apos;s sessionStorage only (cleared when the tab closes) and sent as an{' '}
            <code>Authorization: Bearer</code> header to <code>/api</code> on this origin. If your browser offers to
            save it as a password, decline.
          </p>
        </form>

        <p className="text-xs text-zinc-500 dark:text-zinc-400">
          Backend:{' '}
          {health.kind === 'loading'
            ? 'checking…'
            : health.kind === 'ok'
              ? 'reachable (/api/health ok)'
              : `unreachable – ${health.message}`}
        </p>
      </main>
    </div>
  );
}
