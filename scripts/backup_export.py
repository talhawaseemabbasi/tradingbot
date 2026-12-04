#!/usr/bin/env python3
"""Encrypted OFF-DEVICE backup export (manual; nothing is ever uploaded automatically).

  export  [--out DIR] [--include-env]   latest verified snapshot of every account + configs -> one encrypted file
  decrypt FILE --to DIR                 decrypt + unpack + verify the SHA-256 manifest (for restore or inspection)
  verify  FILE                          decrypt in memory and check the manifest only

Encryption: AES-256-GCM, key derived from YOUR passphrase with scrypt (n=2^15, r=8, p=1, random 16-byte salt).
The passphrase comes from TRADEMIND_BACKUP_PASSPHRASE or is asked interactively; it is never stored or printed.
Copy the resulting .tmbk file to storage you control (external drive, your own cloud folder). Losing the passphrase
means the archive cannot be decrypted. `.env` (local credentials) is excluded unless --include-env is given.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import io
import json
import os
import sys
import tarfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

MAGIC = b"TMBK1\n"
CONFIG_FILES = ["config.paper.json", "config/prospective_v4.json", "config/risk.example.json",
                "config/approved_strategies.json", "reports/research_v3/forward_ledger.json",
                "reports/research_v4/checkpoint_log.json", "reports/ops/outages.json",
                # audit logs / manifests (V6): model promotion log of the AI shadow, cross-market protocol + results, testnet evidence
                "user_data/models/trademind-ai-shadow-v1/trademind_registry.jsonl", "config/cross_market_v6.json",
                "reports/CROSS_MARKET_RESULTS.json", "reports/testnet/testnet_check.json",
                "reports/testnet/testnet_check_2026-12-04T2101Z_FAILED_original.json", "reports/EXPERIMENT_REGISTRY.json",
                "reports/VALIDATION_GATE.json"]


def _key(passphrase: str, salt: bytes) -> bytes:
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

    return Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(passphrase.encode())


def encrypt(data: bytes, passphrase: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt, nonce = os.urandom(16), os.urandom(12)
    return MAGIC + salt + nonce + AESGCM(_key(passphrase, salt)).encrypt(nonce, data, MAGIC)


def decrypt(blob: bytes, passphrase: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not blob.startswith(MAGIC):
        raise ValueError("not a TradeMind backup archive")
    salt, nonce, ct = blob[6:22], blob[22:34], blob[34:]
    return AESGCM(_key(passphrase, salt)).decrypt(nonce, ct, MAGIC)  # raises InvalidTag on a wrong passphrase/tamper


def _passphrase(confirm: bool) -> str:
    p = os.environ.get("TRADEMIND_BACKUP_PASSPHRASE")
    if p:
        return p
    p = getpass.getpass("Backup passphrase (min 12 characters): ")
    if len(p) < 12:
        raise SystemExit("passphrase too short (min 12 characters)")
    if confirm and getpass.getpass("Repeat passphrase: ") != p:
        raise SystemExit("passphrases differ")
    return p


def build_archive(root: Path, include_env: bool = False) -> tuple[bytes, dict[str, str]]:
    from trademind import ops

    files: list[tuple[Path, str]] = []
    for label, snap in ops.latest_snapshots(root).items():
        if snap is None:
            continue
        probs = ops.verify_snapshot(snap)
        if probs:
            raise SystemExit(f"refusing to export a snapshot that fails verification: {probs}")
        files += [(p, f"snapshots/{label}/{snap.name}/{p.name}") for p in sorted(snap.rglob("*")) if p.is_file()]
    files += [(root / rel, f"files/{rel}") for rel in CONFIG_FILES if (root / rel).exists()]
    for d in sorted((root / "config" / "experiments").glob("EXP_*")):
        files += [(p, f"files/config/experiments/{d.name}/{p.name}") for p in sorted(d.glob("*.json"))]
    if include_env and (root / ".env").exists():
        files.append((root / ".env", "files/.env"))
    manifest = {arc: hashlib.sha256(p.read_bytes()).hexdigest() for p, arc in files}
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for p, arc in files:
            tar.add(p, arcname=arc)
        meta = json.dumps({"created_at": datetime.now(UTC).isoformat(timespec="seconds"), "sha256": manifest,
                           "includes_env": include_env}, indent=2).encode()
        ti = tarfile.TarInfo("MANIFEST.json")
        ti.size = len(meta)
        tar.addfile(ti, io.BytesIO(meta))
    return buf.getvalue(), manifest


def _check(tar_bytes: bytes, dest: Path | None) -> int:
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tar:
        man = json.loads(tar.extractfile("MANIFEST.json").read())  # type: ignore[union-attr]
        bad = []
        for arc, digest in man["sha256"].items():
            data = tar.extractfile(arc).read()  # type: ignore[union-attr]
            if hashlib.sha256(data).hexdigest() != digest:
                bad.append(arc)
        if dest is not None:
            dest.mkdir(parents=True, exist_ok=True)
            tar.extractall(dest, filter="data")
    print(f"{len(man['sha256'])} files, created {man['created_at']}, env included: {man['includes_env']}; "
          f"manifest {'OK' if not bad else 'MISMATCH: ' + ', '.join(bad)}")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--out", default=str(ROOT / "user_data" / "exports"))
    e.add_argument("--include-env", action="store_true")
    d = sub.add_parser("decrypt")
    d.add_argument("file")
    d.add_argument("--to", required=True)
    v = sub.add_parser("verify")
    v.add_argument("file")
    a = ap.parse_args()
    if a.cmd == "export":
        data, man = build_archive(ROOT, a.include_env)
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"trademind-backup-{datetime.now(UTC).strftime('%Y%m%dT%H%MZ')}.tmbk"
        path.write_bytes(encrypt(data, _passphrase(confirm=True)))
        os.chmod(path, 0o600)
        print(f"wrote {path} ({path.stat().st_size / 1e6:.1f} MB, {len(man)} files, encrypted). Copy it off this computer.")
        return 0
    blob = Path(a.file).read_bytes()
    try:
        tar_bytes = decrypt(blob, _passphrase(confirm=False))
    except Exception as exc:  # noqa: BLE001
        print(f"cannot decrypt: {type(exc).__name__} (wrong passphrase or damaged file)")
        return 1
    return _check(tar_bytes, Path(a.to) if a.cmd == "decrypt" else None)


if __name__ == "__main__":
    sys.exit(main())
