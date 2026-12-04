# Practical validation review (V5)

**Question:** is there a statistically defensible way to establish whether TradeMind can make money with real capital
within a practical timeframe, without weakening the gates or manufacturing results?

**Answer: no, not by watching the forward accounts. There is one fast way to *rule a strategy out*, and none to *rule
one in* in less than several years.** Details: `STATISTICAL_POWER_REVIEW.md` (numbers) and
`INDEPENDENT_EVIDENCE_PROPOSAL.md` (the one faster information source).

## 1. Where the evidence stands

* Development research (V1–V3): **0 of 77 pre-registered candidates passed.** The best, BO_V3@4h, is INCONCLUSIVE:
  * 143 trades, about 87 effective after dependence;
  * corrected p 0.039, with a plausible range of 0.013–0.069;
  * its Sharpe is below what the best of 301 trials would show by luck alone;
  * the 14 best trades make all of the profit.
* Forward (prospective) evidence: 5 simulated accounts, about 2 hours old, 0 trades.
* The holdout is not pristine (information-exposed; ML partially contaminated). Only data after 2026-12-04 can
  confirm anything.

## 2. Why forward validation takes years

* Information per trade is small (per-trade Sharpe 0.27 at best, realistically 0–0.2 after selection bias), and trades
  are rare (about 2 a month for BO_V3@4h).
* With the full historical edge: **about 6 years** (anytime-valid or group-sequential) to **7.6 years** (fixed 200-trade
  test). With a realistic shrunk edge: **10–35 years**.
* The 200-trade minimum is not too strict: 200 trades can only detect an edge at least as large as the historical
  estimate. Lowering it would make the test meaningless, not faster.
* Better statistics (sequential tests, confidence sequences) save about 20% under the most optimistic assumption.
  They cannot overcome the information limit.

## 3. What could legitimately go faster

| route | speed | what it can establish | status |
|---|---|---|---|
| A. **Pre-registered cross-market replication** of the frozen BO_V3@4h rule on previously unexamined liquid markets (2019–2025) | days | a fast **falsification**: if it fails, stop pursuing BO_V3@4h. If it passes, *supporting* evidence only (shared market history) | **proposal; needs your approval** (`INDEPENDENT_EVIDENCE_PROPOSAL.md`) |
| B. **Anytime-valid monitoring** of the forward accounts (section 4) | about 20% faster under the optimistic case; earlier futility stops | the same confirmatory question, monitored continuously with valid error control | **proposal; needs your approval** before any forward trade exists (currently 0) |
| C. Expand the live/paper universe to more coins to get more trades | faster trade count | **rejected**: changes the strategy and its risk, and is exactly the "expand the universe to increase trades" you excluded | not proposed |
| D. Lower trade minimums, re-run the holdout, or re-test failed candidates with friendlier methods | — | **rejected**: these manufacture evidence | not proposed |

## 4. Proposal B: anytime-valid forward monitoring (prospective-v5.0, NOT adopted)

* **What:** replace each account's single fixed-count test with a one-sided **normal-mixture sequential probability
  ratio test** (a confidence sequence). It is evaluated after every closed trade, with the same alpha 0.01 per account
  (Bonferroni over 5), mixture scale equal to the account's historical mean, a minimum of 30 trades before any decision,
  and **non-binding futility** when the 95% upper confidence bound is below 0.
* **Why it is valid:** its false-positive guarantee holds at any stopping time (it is designed for continuous
  monitoring). In simulation with the real fat-tailed returns, the false-positive rate was 0.03% versus the nominal 1%.
* **Why it is legitimate now and not later:** all 5 accounts have 0 closed trades. Adopting it after seeing forward
  trades would be retroactive and is forbidden.
* **What it does not change:** financial acceptance criteria (PF, drawdown, costs, coverage), the 90-day minimum,
  "a forward PASS never approves a strategy", and every live requirement.
* **Honest benefit:** median about 6.2 years instead of 7.6 for BO_V3@4h *if* the historical edge is real. It also lets
  a clearly failing account be retired earlier. It is a modest improvement, not a shortcut.
* **To adopt:** reply "approve prospective-v5.0"; it would then be committed as `config/prospective_v5.json` with a
  PROTOCOL_CHANGES entry before the first forward trade. Until then, prospective-v4.1 applies.

## 5. Realistic timelines (if everything goes well)

| path | earliest real-money *eligibility* (all 20 requirements) | strength of the profitability evidence |
|---|---|---|
| forward evidence only (current plan) | about 6–8 years with the full historical edge; never, practically, if the edge is half | strong (prospective) |
| A passes + a new owner-approved approval protocol + 60-day approved paper + testnet + review + compliance | months, **but only if you and an independent reviewer accept** historical cross-market replication as approval evidence. That is a policy choice the current gates do not make, and this system will not make it for you | moderate: out-of-sample in instruments, not in time |
| A fails | BO_V3@4h should be dropped as a real-money candidate within days of approval; no other candidate exists | — |

## 6. What this means for your goal

* There is currently **no strategy with credible evidence of profitability**, and no statistical technique can produce
  that evidence quickly from the forward accounts.
* The most valuable next step is Proposal A, mainly because it can **end the uncertainty about BO_V3@4h quickly if the
  edge is not real**, which the history (selection bias, concentration, regime dependence) makes quite possible.
* The forward accounts cost nothing to keep running. They are the only fully independent evidence, and they should keep
  running regardless.
* More software development will not change these conclusions. See `PROGRESS.md`: V5 closes the engineering scope;
  remaining items are owner actions, decisions and the passage of time.
