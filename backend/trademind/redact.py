"""Secret redaction for logs, notifications and API responses."""

from __future__ import annotations

import logging
import os
import re
from typing import Any

SENSITIVE_KEYS = re.compile(
    r"(secret|password|passwd|token|api[_-]?key|private|jwt|authorization|cookie|passphrase|^key$)",
    re.IGNORECASE,
)
# Values that look like credentials embedded in free text (key=..., Bearer ..., bot tokens).
_PATTERNS = [
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"),
    re.compile(r"(?i)((?:api[_-]?key|secret|password|token|passphrase)\s*[=:]\s*)[\"']?[^\s\"',}]+"),
    re.compile(r"(?<!\d)\d{6,12}:[A-Za-z0-9_-]{30,}(?![A-Za-z0-9_-])"),  # Telegram bot token shape, also inside /bot<token>/ URLs
]
REDACTED = "***REDACTED***"


def _env_secrets() -> list[str]:
    vals = []
    for k, v in os.environ.items():
        if v and len(v) >= 8 and SENSITIVE_KEYS.search(k):
            vals.append(v)
    return sorted(vals, key=len, reverse=True)


def redact_text(text: str) -> str:
    for secret in _env_secrets():
        text = text.replace(secret, REDACTED)
    for pat in _PATTERNS:
        if pat.groups:
            text = pat.sub(lambda m: m.group(1) + REDACTED, text)
        else:
            text = pat.sub(REDACTED, text)
    return text


def redact_obj(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            k: (REDACTED if isinstance(k, str) and SENSITIVE_KEYS.search(k) and v not in (None, "", False)
                else redact_obj(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [redact_obj(v) for v in obj]
    if isinstance(obj, str):
        return redact_text(obj)
    return obj


class RedactingFilter(logging.Filter):
    """Attach to handlers so every formatted record is scrubbed before it is written."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:
            return True
        record.msg = redact_text(msg)
        record.args = ()
        return True


def install_redaction(logger: logging.Logger | None = None) -> None:
    target = logger or logging.getLogger()
    flt = RedactingFilter()
    for h in target.handlers:
        if not any(isinstance(f, RedactingFilter) for f in h.filters):
            h.addFilter(flt)
