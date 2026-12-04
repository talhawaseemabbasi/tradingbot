# Independent review checklist before any real-money pilot

Complete **every** item, with a second person reviewing where marked (R). `make live` enforces the
machine-checkable items. The rest are your responsibility. If any item is unchecked, stay on paper.

## A. Evidence
- [ ] `reports/gate_report.json` shows **overall PASS**, with no protocol changes after results were seen (R)
- [ ] Holdout evaluated once (`reports/holdout_access.jsonl` has a single config hash) (R)
- [ ] Results beat cash, buy-and-hold **risk-adjusted**, random entries and the EMA baseline on identical dates (R)
- [ ] Positive after the 2× cost stress test and the missed-fill stress test
- [ ] No lookahead bias flagged. Recursive-analysis variance reviewed.
- [ ] 60–90+ days of **continuous** paper trading (`make paper-report` → `continuous_days`), covering
      at least two market regimes, with enough closed trades to compare against the backtest (R)
- [ ] Paper fills, slippage, outages and restarts reviewed. Every critical event has a written explanation.
- [ ] You accept that past and paper results do not establish live profitability, and that the system can lose money.

## B. Legal and compliance (Pakistan-based operator)
- [ ] Current license or registration status of the exchange verified from the **regulator's own register**
      (e.g. PVARA) on the check date. A No-Objection Certificate (NOC), press release or exchange marketing
      is **not** a license. (R)
- [ ] Exchange terms allow API spot trading for residents of your jurisdiction. You don't bypass geo-restrictions (no VPN workarounds).
- [ ] Tax and reporting obligations reviewed by the owner, with an adviser if needed.
- [ ] `config/compliance.json` filled with verified facts and a check date. It expires after `max_age_days`.

## C. Exchange account and keys
- [ ] Dedicated subaccount (if supported) holding only the pilot capital
- [ ] API key: **trade-only**, **withdrawals disabled**, **IP-restricted** to the bot host
- [ ] Keys only in `.env.live` (mode 600, gitignored) or a secret manager. Never in configs, logs, chat or git.
- [ ] Exchange-native stop orders confirmed supported for spot on this exchange (place and cancel a test
      order by hand in the UI). Market order behaviour, minimum notional and lot sizes checked.
- [ ] 2FA on the exchange account. Manual UI access tested from a second device.

## D. Configuration
- [ ] `config.live.json` created from `config.live.example.json`: real exchange id, `dry_run: false`,
      `available_capital` ≤ `risk.live_max_capital`
- [ ] `config/risk.live.json`: `mode: live`, `live_max_capital` (a small pilot amount you can afford to lose
      entirely) and `live_max_loss_tolerance` set by you. Risk limits are not loosened from paper. (R)
- [ ] Strategy and model sections identical to the gated configuration (fingerprint check passes)
- [ ] API server on 127.0.0.1 only. Freqtrade Telegram disabled. Read-only notifier only.
- [ ] `make live-preflight` passes

## E. Operations
- [ ] Always-on host with stable power and network (a laptop that sleeps is not acceptable for live)
- [ ] Backups configured and a restore tested (`docs/RUNBOOK.md`)
- [ ] Runbook drills done on paper: kill switch, API outage (pull the network), restart reconciliation, failed stop
- [ ] Monitoring checked daily. A named person reviews alerts. Periodic human review is scheduled.

## F. Pilot terms
- [ ] Pilot capital, duration and stop conditions written down **before** starting (R)
- [ ] No capital increase without a new review. There is no auto-scaling.
- [ ] Any change to strategy, model, features or risk limits sends you back to research and paper.

Signed (operator): ____________  Date: ________   Reviewed by: ____________  Date: ________
