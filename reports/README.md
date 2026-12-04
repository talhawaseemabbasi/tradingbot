# reports/

Only **measured** outputs live here. Nothing in this directory is hand-written performance data.

| File | Produced by | Contents |
|---|---|---|
| `data_manifest.json` | `make data` | per-file coverage, gaps, duplicates, alignment, staleness, SHA-256 |
| `research_report.md` / `research_metrics.json` | `make report` | comparison tables, regimes, bootstrap CIs, gates |
| `gate_report.json` | `make report` | preregistered gate results; read by the live preflight |
| `analysis_results.json` | `make analysis` | Freqtrade lookahead/recursive analysis summaries and log paths |
| `test_summary.json` / `junit.xml` | `make test` | test counts and failures (feeds the `tests_pass` gate) |
| `holdout_access.jsonl` | `make holdout` | append-only log of every locked-holdout evaluation |
| `paper_evidence.json` | `make paper-report` | paper-trading continuity, outages, incidents |
| `PROTOCOL_CHANGES.md` | by hand | every deviation from the preregistered protocol and why |
| `runs/` (gitignored) | `make backtest` / `make holdout` / `make analysis` | raw Freqtrade exports and logs |

Regenerate everything with:
`make data && make test && make backtest && make analysis && make report`
