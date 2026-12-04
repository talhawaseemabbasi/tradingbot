#!/usr/bin/env python3
"""Security checks -> reports/security_status.json (+ console summary).

1. Secret scan of every git-tracked file (and .env.example) for credential-shaped strings.
2. Configuration hardening: dry-run default, localhost binding, no keys in configs, Telegram commands off,
   force-entry off, secrets files gitignored.
3. Dependency vulnerability scans: pip-audit (Python lock file) and npm audit (dashboard), when available.
Exit code 1 if a secret or a hardening failure is found. Vulnerability findings are reported, not hidden.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = {
    "private_key": re.compile(r"-----BEGIN (RSA |EC |OPENSSH |)PRIVATE KEY-----"),
    "telegram_bot_token": re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"),
    "long_hex_or_b64_secret_assignment": re.compile(
        r"(?i)(api[_-]?key|secret|password|passphrase|token)\"?[ \t]*[:=][ \t]*\"?([A-Za-z0-9+/_\-]{24,})"),
    "aws_access_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
}
ALLOW = re.compile(r"(change-me|example|placeholder|test-only|x{8,}|REPLACE|your_|<|\$\{)", re.IGNORECASE)


def tracked_files() -> list[Path]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=False).stdout.split()
    return [ROOT / f for f in out if (ROOT / f).is_file()]


def secret_scan(files: list[Path]) -> list[dict[str, str]]:
    hits = []
    for f in files:
        if f.suffix in (".png", ".jpg", ".feather", ".parquet", ".sqlite", ".zip") or f.name == "package-lock.json":
            continue
        try:
            text = f.read_text(errors="ignore")
        except OSError:  # unreadable file (permissions, vanished): nothing to scan
            continue
        for name, pat in PATTERNS.items():
            for m in pat.finditer(text):
                if ALLOW.search(m.group(0)) or "tests/" in str(f.relative_to(ROOT)):
                    continue
                hits.append({"file": str(f.relative_to(ROOT)), "pattern": name, "match": m.group(0)[:12] + "..."})
    return hits


def hardening() -> list[str]:
    fails = []
    paper = json.loads((ROOT / "config.paper.json").read_text())
    if paper.get("dry_run") is not True:
        fails.append("config.paper.json must be dry_run=true")
    if paper["api_server"]["listen_ip_address"] != "127.0.0.1":
        fails.append("paper API must bind 127.0.0.1")
    if paper["telegram"]["enabled"]:
        fails.append("interactive Freqtrade Telegram must stay disabled")
    if paper.get("force_entry_enable"):
        fails.append("force_entry_enable must be false")
    for name in ("config.paper.json", "config.live.example.json"):
        c = json.loads((ROOT / name).read_text())
        if c["exchange"].get("key") or c["exchange"].get("secret"):
            fails.append(f"{name} contains exchange credentials")
    gi = (ROOT / ".gitignore").read_text()
    for must in (".env", "config.live.json", "config/compliance.json", "config/risk.live.json"):
        if must not in gi:
            fails.append(f".gitignore missing {must}")
    compose = (ROOT / "docker-compose.yml").read_text()
    for port in re.findall(r'^\s*-\s*"([^"]+:\d+:\d+)"\s*$', compose, flags=re.M):
        if not port.startswith("127.0.0.1:"):
            fails.append(f"compose publishes {port} beyond localhost")
    return fails


def pip_audit() -> dict[str, object]:
    exe = shutil.which("pip-audit") or str(ROOT / ".venv" / "bin" / "pip-audit")
    if not Path(exe).exists():
        return {"status": "not_run", "reason": "pip-audit not installed"}
    r = subprocess.run([exe, "-r", str(ROOT / "requirements.lock"), "--format", "json", "--progress-spinner", "off"],
                       capture_output=True, text=True, timeout=900, check=False)
    try:
        data = json.loads(r.stdout)
        vulns = [{"package": d["name"], "version": d["version"], "id": v["id"], "fix": v.get("fix_versions")}
                 for d in data.get("dependencies", []) for v in d.get("vulns", [])]
        return {"status": "ok", "vulnerabilities": vulns, "count": len(vulns)}
    except Exception:
        return {"status": "error", "stderr": r.stderr[-500:]}


def npm_audit() -> dict[str, object]:
    if not shutil.which("npm") or not (ROOT / "frontend" / "package-lock.json").exists():
        return {"status": "not_run", "reason": "npm or lock file missing"}
    res = {}
    for scope, args in (("all", []), ("runtime_only", ["--omit=dev"])):
        r = subprocess.run(["npm", "audit", "--json", *args], cwd=ROOT / "frontend", capture_output=True, text=True,
                           timeout=300, check=False)
        try:
            meta = json.loads(r.stdout).get("metadata", {}).get("vulnerabilities", {})
            res[scope] = meta
        except Exception:
            res[scope] = {"error": r.stderr[-300:]}
    return {"status": "ok", **res}


def main() -> int:
    skip_net = "--offline" in sys.argv
    hits = secret_scan(tracked_files() + [ROOT / ".env.example"])
    fails = hardening()
    status = {
        "generated_at": datetime.now(UTC).isoformat(),
        "secret_scan": {"files_scanned": len(tracked_files()), "findings": hits},
        "hardening_failures": fails,
        "pip_audit": {"status": "skipped_offline"} if skip_net else pip_audit(),
        "npm_audit": {"status": "skipped_offline"} if skip_net else npm_audit(),
        "note": "Automated self-checks, not an independent security audit.",
    }
    status["overall"] = "FAIL" if hits or fails else "PASS_WITH_FINDINGS" if (
        (status["pip_audit"].get("count") or 0) > 0) else "PASS"
    (ROOT / "reports" / "security_status.json").write_text(json.dumps(status, indent=2, default=str))
    print(json.dumps({k: v for k, v in status.items() if k != "secret_scan"} | {"secret_findings": len(hits)}, indent=2,
                     default=str)[:4000])
    return 1 if hits or fails else 0


if __name__ == "__main__":
    sys.exit(main())
