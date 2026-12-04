# TradeMind monitor (frontend)

Optional, **read-only** monitoring dashboard for the TradeMind paper-trading system.
Vite 5 + React 18 + TypeScript (strict) + Tailwind CSS 3. No chart or UI libraries.

## Read-only by design

- The client (`src/api.ts`) only issues `GET` requests against the endpoints in
  [`docs/API_CONTRACT.md`](../docs/API_CONTRACT.md). The backend has no write endpoints.
- There are no controls for orders, live mode, the kill switch or risk limits. Those are
  operated locally on the host via the CLI (e.g. `make status`, `make kill`); the UI only
  mentions those commands as plain text.
- Values the API reports as `null` are shown as `—` (tooltip "unavailable"). Nothing is
  estimated, interpolated or filled with sample data. If a refresh fails, the last good data
  for that panel stays visible, dimmed and labelled stale with its timestamp.

## Auth

On first load you are asked for the API token (`TRADEMIND_API_TOKEN`). It is kept in
`sessionStorage` only (cleared when the tab closes) and sent as `Authorization: Bearer <token>`.
Any `401` clears it and returns to the prompt. Decline if your browser offers to save it.

## Develop

```sh
npm install
npm run dev        # http://localhost:5173, proxies /api -> http://127.0.0.1:8090
```

The backend API must be running on `127.0.0.1:8090` for data to appear.

## Build / test

```sh
npm run build      # tsc -b && vite build  ->  dist/
npm test           # vitest unit tests for the formatting helpers
```

The backend serves `dist/` statically at `/`; the app uses relative `/api/...` URLs only.
Dependency versions are pinned exactly (`.npmrc` has `save-exact=true`).

## Layout

- `src/api.ts` – typed GET-only client and types mirroring the API contract
- `src/useDashboard.ts` – 15 s polling, per-endpoint state, mode resolution
- `src/format.ts` – number / time formatting and status thresholds (unit tested)
- `src/session.ts` – sessionStorage token helpers (all access wrapped in try/catch)
- `src/components/*` – mode banner, login, and one component per panel
