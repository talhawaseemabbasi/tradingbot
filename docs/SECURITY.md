# Security

## Secrets
* All secrets come from environment files that are never committed: `.env` (local API/dashboard credentials,
  generated randomly by `make setup`, mode 600) and `.env.live` (exchange keys, live only). `config.live.json`,
  `config/risk.live.json` and `config/compliance.json` are gitignored too.
* Configs contain no credentials. The live preflight refuses keys stored in config files.
* Never paste exchange keys into chats, tickets or logs. The project never asks for them.
* `make security` scans every git-tracked file for credential-shaped strings. It reports only a prefix of
  each match, never the secret itself.

## Exchange API keys (live, future)
Trade-only permissions, **withdrawals disabled**, IP restriction to the bot host, a dedicated subaccount holding
only the pilot capital, and 2FA on the account. The compliance record must confirm each item before activation.

## Network exposure
* Every published port binds to `127.0.0.1` (tested). Freqtrade REST: 8080 (paper) / 8081 (live); monitoring API: 8090.
* For remote viewing use an SSH tunnel (`ssh -L 8090:127.0.0.1:8090 host`) or a VPN. Never publish these ports.
* Freqtrade's interactive Telegram is disabled. TradeMind's notifier is **send-only** and never polls for commands.

## API
* Bearer token (≥ 24 chars, constant-time comparison), GET-only, and no endpoint can trade, change risk or
  toggle modes (tested). There is a per-client rate limit (`TRADEMIND_API_RATE_PER_MIN`, default 240/min → HTTP 429).
* Security headers on every response: nosniff, frame-deny, no-referrer, no-store.
* Responses, logs and notifications pass through redaction (environment secrets, bearer tokens, `key=value`
  credentials, Telegram token shapes).

## Strict configuration validation
* Risk config: pydantic with `extra=forbid` and bounded fields. Invalid config → the bot refuses to trade.
* Freqtrade config: Freqtrade's JSON schema (e.g. the JWT secret must be ≥ 32 chars).
* Strategy registry: unknown families or parameters outside the pre-registered grid are ignored (fail closed).
* Live: preflight checks spot-only, no margin, no force entry, no averaging down, localhost API, no Telegram
  commands, separate state/DB, capital cap, compliance, fingerprints.

## Audit trail
`risk_state.sqlite` keeps every risk decision (with reasons), every V2 decision (BUY/SELL/HOLD/SUSPEND),
events (halts, kill switch, reconciliation, connectivity, operator actions), entry intents and equity samples.
The model registry is append-only JSONL. Operator CLI actions (unkill, risk-reset, resolve-intent) need a TTY,
a typed phrase and a written reason, and are logged.

## Dependency scanning
`make security` runs `pip-audit` on `requirements.lock` and `npm audit` on the dashboard. Results go to
`reports/security_status.json` and are summarised in `reports/SECURITY_AUDIT.md`.

## Limits of this review
All of the above is self-review plus automated scans. It is **not** an independent external audit, which is a
separate live requirement (`reports/INDEPENDENT_REVIEW.json`).
