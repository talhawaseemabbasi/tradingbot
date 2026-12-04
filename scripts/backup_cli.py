#!/usr/bin/env python3
"""make backup / make restore helper.

  backup_cli.py backup all|paper|ai_shadow|live|experiments/<ID>   consistent snapshot(s) + immediate verification
  backup_cli.py verify                                            integrity of the latest snapshot of every account
  backup_cli.py restore-test                                      restore latest snapshots into a temp dir and open them
  backup_cli.py restore <mode> <snapshot_dir>                     restore (the bot for that account must be stopped)
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from trademind import ops  # noqa: E402
from trademind.backup import backup, restore  # noqa: E402


def _valid_mode(m: str) -> bool:
    return m in ("paper", "live", "ai_shadow") or (m.startswith("experiments/EXP_") and "/" not in m[12:] and ".." not in m)


def main() -> int:
    a = sys.argv[1:]
    if not a or a[0] not in ("backup", "verify", "restore-test", "restore"):
        print(__doc__)
        return 2
    if a[0] == "backup":
        modes = list(ops.state_dirs(ROOT)) if len(a) < 2 or a[1] == "all" else [a[1]]
        bad = [m for m in modes if not _valid_mode(m)]
        if bad:
            print(f"unknown account(s): {bad}")
            return 2
        rc = 0
        for m in modes:
            snap = backup(ROOT, m)
            probs = ops.verify_snapshot(snap)
            print(f"{'OK  ' if not probs else 'FAIL'} {m:28} {snap.relative_to(ROOT)} {'; '.join(probs)}")
            rc |= bool(probs)
        return rc
    if a[0] == "verify":
        res = ops.verify_latest_backups(ROOT)
        for m, r in res["accounts"].items():
            print(f"{'OK  ' if r['ok'] else 'FAIL'} {m:28} {r.get('snapshot') or ''} {'; '.join(r.get('problems', [])) or r.get('problem', '')}")
        return 0 if res["ok"] else 1
    if a[0] == "restore-test":
        res = ops.restore_test(ROOT)
        for m, r in res["accounts"].items():
            print(f"{'OK  ' if r['ok'] else 'FAIL'} {m:28} {r.get('snapshot', '')} {r.get('tables', r.get('problem', ''))}")
        print("restore test (temporary directory; live state untouched):", "PASS" if res["ok"] else "FAIL")
        return 0 if res["ok"] else 1
    if len(a) < 3 or not _valid_mode(a[1]):
        print("usage: backup_cli.py restore <mode> <snapshot_dir>")
        return 2
    files = restore(ROOT, a[1], ROOT / a[2])
    print(f"restored {files}; the previous state was moved aside. Start the bot: it reconciles before any entry.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
