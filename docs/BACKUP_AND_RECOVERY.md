# Backup and recovery

## What is protected

| data | where | how it is protected |
|---|---|---|
| trade DBs + risk state of every account (paper, AI shadow, 5 experiment accounts) | `user_data/state/**` | daily consistent snapshots (SQLite online backup API, safe while bots run), 14 kept per account |
| kill switch, strategy status, activation records | `user_data/state/<account>/*.json` | copied into each snapshot |
| experiment start ledger, checkpoint log, outage log, protocol, frozen configs | `reports/`, `config/` | committed to git; also included in the encrypted export |
| market data | `user_data/data` | **not backed up**: re-downloadable with `make data` |
| AI shadow models | `user_data/models` | model binaries **not backed up** (the shadow bot retrains; it never trades); its **promotion audit log** `trademind_registry.jsonl` **is** in the encrypted export (V6) |
| audit records: experiment ledger, checkpoint log, outage log, experiment registry, validation gate, cross-market protocol and results, testnet reports (incl. the preserved failed run) | `reports/`, `config/` | local git commits + encrypted export (V6) |
| `.env` (local credentials) | repo root | **not backed up by default**: keep a copy in your password manager. `--include-env` adds it to the encrypted export |
| logs | `user_data/logs` | rotated; not backed up |

## Automatic schedule (scheduler container)

| UTC | job | on failure |
|---|---|---|
| 00:20 daily | backup of every account, each snapshot verified immediately | `backup_failed` alert |
| 00:30 daily | `PRAGMA quick_check` of every live database | `db_integrity_failed` alert |
| 00:35 daily | full `integrity_check` of the latest snapshot of every account, plus freshness (under 30 h) | `backup_failed` alert |
| Sunday 00:45 | **restore test**: latest snapshots restored into a temporary directory and opened; live state untouched (`reports/ops/restore_test.json`) | `backup_failed` alert |

Jobs missed while the host was asleep run when the stack comes back. `make daily` shows the status of all of this.

## Manual commands

```bash
make backup                 # snapshot + verify every account now
make backup ACCOUNT=paper   # one account (paper | ai_shadow | experiments/EXP_...)
make backup-verify          # integrity of the latest snapshots
make restore-test           # restore into a temp dir and open the databases
```

## Off-device copy (encrypted, manual, nothing uploaded automatically)

Daily snapshots live on the same disk as the data, so a disk failure or theft would take both. Weekly (or before any
risky change):

```bash
make backup                                   # fresh snapshots first
make backup-export OUT=/Volumes/YourUSB        # asks for a passphrase twice (min 12 characters)
```
* Output: `trademind-backup-<UTC time>.tmbk`, permissions 600. It contains the latest **verified** snapshot of every
  account, the experiment configs, the ledgers and a SHA-256 manifest. The export refuses to include a snapshot that
  fails verification.
* Encryption: AES-256-GCM, with the key derived from your passphrase by scrypt (n=2^15, r=8, p=1, random salt). The
  passphrase is never stored. **If you lose it, the archive can't be decrypted.** Keep it in your password manager.
* Store the file somewhere you control: an external drive, or your own cloud folder (it is encrypted before it leaves
  this machine). TradeMind never uploads it.
* Check an archive without unpacking: `PYTHONPATH=backend .venv/bin/python scripts/backup_export.py verify <file>`.
* The default export directory `user_data/exports/` and `*.tmbk` are gitignored.

## Restoring

**Never open state databases from the host while containers run** (SQLite WAL across the Docker VM boundary). The
commands below run inside a container.

1. Pick the snapshot: `ls user_data/backups/<account>/` (folder names are UTC times).
2. Restore one account; this stops all bots first and moves the current state aside (`*.before-restore-*`):
   ```bash
   make restore ACCOUNT=paper BACKUP=user_data/backups/paper/20261204T2019Z
   make restore ACCOUNT=experiments/EXP_BO1H_v1 BACKUP=user_data/backups/experiments/EXP_BO1H_v1/20261204T2019Z
   ```
3. From an encrypted export: put the `.tmbk` file in `user_data/exports/`, then
   `docker compose run --rm --no-deps --entrypoint "" tradebot python scripts/backup_export.py decrypt user_data/exports/<file>.tmbk --to user_data/restore`
   (the image has the crypto library; it asks for the passphrase), then
   `docker compose run --rm --no-deps --entrypoint "" tradebot python scripts/backup_cli.py restore <account> <dir>`.
4. Start with `make paper`. Every bot reconciles before any entry; check with `make daily`.
5. **Experiment accounts:** a restore rolls the account back to the snapshot time, and simulated trades after it are
   lost. That is an incident: record it with
   `python3 scripts/experiments.py event EXP_... note "restored snapshot <ts> after <reason>; trades <from>-<to> lost"`.
   Never restore to undo losses. That would be a forbidden silent restart and would invalidate the experiment.
6. Live (future): never restore a paper state into the live directory or the reverse. After a live restore, reconcile
   against the exchange (docs/RUNBOOK.md section 3) before un-killing.

## Disaster recovery (new machine)

Clone the repository → put back `.env` from your password manager → `make setup` → decrypt the latest export and
restore each account (above) → `make data` → `make paper` → `make daily` → record ledger events for the gap. The
Linux migration in `docs/ALWAYS_ON_DEPLOYMENT.md` section 3 is the same procedure.
