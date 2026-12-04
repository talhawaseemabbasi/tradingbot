# TradeMind control centre (frontend)

Optional, **read-only** multi-page dashboard for the TradeMind paper-trading system.
Vite 5 + React 18 + TypeScript (strict) + Tailwind CSS 3. No chart, UI or router libraries; charts
are inline SVG. Dark-mode-first (`<html class="dark">`, Tailwind `darkMode: 'class'`).

## Read-only by design

- The client (`src/api.ts`) only issues `GET` requests against the endpoints in
  [`docs/API_CONTRACT.md`](../docs/API_CONTRACT.md) (v1 table and "V2 endpoints"). The backend has no
  write endpoints.
- There are no controls for orders, live mode, the kill switch or risk limits. Those are operated
  locally on the host via the CLI (`make status`, `make kill`, `make live-check`); the UI only shows
  those commands as plain text. The only buttons are "Refresh" (re-GET) and "Forget token".
- Values the API reports as `null` are shown as `—` (tooltip "unavailable"). Nothing is estimated,
  interpolated or filled with sample data. Empty lists get explicit empty states ("No paper trades
  yet", "No validated strategy — the bot is holding cash", …).
- V2 responses list problems in `errors`. When that list is non-empty, aggregates the backend computed
  over a missing input (e.g. `trades: 0`, `net: 0.0`, exposure `0` while Freqtrade is unreachable) are
  shown as unavailable, not as zero.
- If a refresh fails, the last good data for that panel stays visible, dimmed and labelled stale with
  its timestamp. Data cached from an earlier visit to a page is dimmed the same way until refreshed.

## Evidence labels

Every performance figure carries a badge derived from the API's `evidence` field (or, in the evidence
comparison, the evidence-type key). The categories are distinct and named the same everywhere
(`src/labels.ts`): **Historical research** (`backtest`, `historical_backtest`), **Locked holdout**
(`locked_holdout`), **Experimental shadow** (`experimental_shadow`, signals only), **Experimental paper
trading** (`experimental paper`, the V3 research accounts), **Approved paper trading** (`paper`, the
production paper account, `approved_prospective_paper`), **Exchange testnet** (`exchange_testnet`,
execution checks only, not strategy performance) and **Real-money trading** (`live`, `real_money`).
Anything unexpected is `EVIDENCE UNKNOWN`. V1 endpoints without `evidence` use the response's `mode`
(same rule as the backend). Research / validation results on the Deployment and AI-model pages are
labelled "Historical research" and drawn in a separate dashed-violet section, apart from account
performance.

## Pages (hash routing, `#/<page>`)

Only the active page's endpoints are polled (every 15 s), plus `/api/health` for the mode banner.

| Page | Hash | Endpoints |
|---|---|---|
| Overview | `#/overview` | `/api/overview`, `/api/v2/performance`, `/api/v2/positions` |
| Performance | `#/performance` | `/api/v2/performance` |
| Market scanner | `#/scanner` | `/api/v2/scanner` |
| Trades | `#/trades` | `/api/v2/positions`, `/api/trades` |
| AI model centre | `#/models` | `/api/v2/models`, `/api/model` |
| Risk centre | `#/risk` | `/api/v2/risk`, `/api/decisions`, `/api/events` |
| System health | `#/system` | `/api/v2/system`, `/api/logs` |
| Deployment centre | `#/deployment` | `/api/v2/deployment`, `/api/v2/reports` |
| Experiments | `#/experiments` | `/api/v3/experiments`, `/api/v3/comparison` |

Derived figures (shown with their formula): allocated capital = sum of open-position stakes;
available capital = equity − unrealized − allocated (the backend defines equity = start + realized +
unrealized); total net return = net P&L ÷ starting balance; scheduler heartbeat age = browser clock −
last heartbeat. Each is shown as `—` unless every input is present.

Thresholds: heartbeat warn > 180 s, error > 600 s; limit utilisation warn ≥ 50 %, error ≥ 80 %;
market data stale beyond 2 candles of its timeframe (same rule as the backend data-quality check).

## Experiments page

Shows the V3 forward research accounts (separate dry-run bots, 100 USDT virtual each) under a fixed
"NOT production validation" banner (text from the API's `note` when present), one card per account,
and an evidence comparison with one column per evidence type (including `exchange_testnet`), headed by
the API's own `labels` map.

Each card carries a "SIMULATED · experimental paper / not approved validation" label and shows the
strategy name and version, starting capital, total equity (including the reserve) with available /
reserved / in-positions balances (the API's `reserved_note` explains that the reserve is not a loss),
net P&L and return, completed trades, win rate, profit factor, max drawdown, days running, data
coverage (`decision_coverage` with candles evaluated / expected), downtime and uptime, the next
evaluation checkpoint, and the financial validation status (`validation_status` badge, never green,
plus the verdict text). Secondary figures: fees, unrealized / realized P&L, exposure, Sharpe ratios,
regime per pair, execution quality, and the API's time-to-evidence figure, labelled as an ESTIMATE
from historical trade frequency (shown only when the API sends it).

A null metric is shown as "unavailable" with its reason (the API's `unavailable[metric]`, or why it is
withheld); nothing is computed or estimated in the UI. For an account that has not started, or whose
response lists `errors`, the backend's placeholders (trade aggregates of `0`, total equity = starting
balance) are shown as unavailable; a not-started account's `config_intact: false` is reported as "not
started", not as a config change. Observation progress uses only the API's `days_elapsed` and
`days_remaining_to_minimum`. A comparison cell whose `available` is not `true` shows "unavailable"
plus the API's `reason`; numbers are never combined across columns. Pure helpers live in
`src/experiments.ts`.

Table cells: use `TD_WRAP` / `TH_WRAP` (`src/tableClasses.ts`) for text that should wrap. Appending
`whitespace-normal` to `TD` does not work: Tailwind emits `.whitespace-nowrap` after
`.whitespace-normal`, so nowrap wins regardless of class order.

## Auth and errors

On first load you are asked for the API token (`TRADEMIND_API_TOKEN`). It is kept in
`sessionStorage` only (cleared when the tab closes) and sent as `Authorization: Bearer <token>`.
Any `401` clears it and returns to the prompt. A `429` is shown as "Rate limited, retrying" (polling
continues); 5xx / network errors are shown per panel.

## Develop

```sh
npm install
npm run dev        # http://localhost:5173, proxies /api -> http://127.0.0.1:8090
```

The backend API must be running on `127.0.0.1:8090` for data to appear.

## Build / test

```sh
npm run build      # tsc -b && vite build  ->  dist/
npm test           # vitest unit tests for the pure helpers
```

The backend serves `dist/` statically at `/`; the app uses relative `/api/...` URLs only.
Dependency versions are pinned exactly (`.npmrc` has `save-exact=true`).

## Layout

- `src/api.ts` – typed GET-only client and types mirroring the API contract (v1 + V2)
- `src/routing.ts` – pages, hash parsing, endpoints per page (unit tested)
- `src/useDashboard.ts` – 15 s polling of the active page's endpoints, per-endpoint state, mode resolution
- `src/format.ts` – number / time formatting and status thresholds (unit tested)
- `src/labels.ts` – evidence labels, decision / verdict / eligibility / utilisation classification (unit tested)
- `src/derive.ts` – strictly derived values: capital split, returns, ages, data freshness (unit tested)
- `src/chart.ts` – inline-SVG chart geometry (unit tested)
- `src/session.ts` – sessionStorage token helpers (all access wrapped in try/catch)
- `src/pages/*` – one component per page
- `src/components/*` – mode banner, login, navigation, panels, badges, meters, charts, tables
