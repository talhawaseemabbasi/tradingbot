"""Read-only, send-only notifications (Telegram Bot API ``sendMessage``).

This notifier never polls for updates and exposes no commands, so it cannot be used to control
the bot. Freqtrade's own interactive Telegram integration is disabled in the shipped configs.
Messages are redacted, rate-limited and sent from a background thread so a slow or failing
network can never delay or alter a trading decision.
"""

from __future__ import annotations

import logging
import os
import queue
import threading
import time
from typing import Any

import requests

from trademind.redact import redact_text

logger = logging.getLogger(__name__)


MODE_PREFIX = {"PAPER": "PAPER - SIMULATED, no real money", "LIVE": "LIVE - REAL MONEY"}
ACTION_REQUIRED = {"order_reconciliation_failed", "unexpected_balance", "db_integrity_failed", "backup_failed",
                   "unresolved_intent", "reconcile_failed", "bot_unresponsive", "experiment_problem", "disk_low",
                   "scheduler_job_failed", "data_stale"}


def tag(kind: str) -> str:
    if kind in ACTION_REQUIRED:
        return "ACTION REQUIRED "
    if kind.startswith("halt:") or kind in ("cooldown", "kill_switch", "process_block", "risk_limit"):
        return "RISK WARNING "
    return ""


class Notifier:
    def __init__(self, mode_label: str, token: str | None = None, chat_id: str | None = None,
                 min_interval_s: float = 1.0) -> None:
        self.mode_label = mode_label.upper()
        self.token = token if token is not None else os.environ.get("TRADEMIND_TELEGRAM_BOT_TOKEN")
        self.chat_id = chat_id if chat_id is not None else os.environ.get("TRADEMIND_TELEGRAM_CHAT_ID")
        self.enabled = bool(self.token and self.chat_id)
        self.min_interval_s = min_interval_s
        self._q: queue.Queue[str] = queue.Queue(maxsize=500)
        self._thread: threading.Thread | None = None
        if self.enabled:
            self._thread = threading.Thread(target=self._run, name="trademind-notifier", daemon=True)
            self._thread.start()

    def send(self, kind: str, message: str, details: dict[str, Any] | None = None) -> None:
        text = f"[{MODE_PREFIX.get(self.mode_label, self.mode_label)}] {tag(kind)}{kind}: {message}"
        if details:
            text += "\n" + "\n".join(f"{k}: {v}" for k, v in list(details.items())[:12])
        text = redact_text(text)[:3500]
        logger.info("notify %s", text.replace("\n", " | "))
        if not self.enabled:
            return
        try:
            self._q.put_nowait(text)
        except queue.Full:
            logger.warning("notification queue full; dropping message")

    def send_sync(self, kind: str, message: str) -> tuple[bool, str]:
        """Send one message now and report the outcome (used by `make telegram-test`). Never returns the token."""
        if not self.enabled:
            return False, "not configured (TRADEMIND_TELEGRAM_BOT_TOKEN / TRADEMIND_TELEGRAM_CHAT_ID missing)"
        text = redact_text(f"[{MODE_PREFIX.get(self.mode_label, self.mode_label)}] {tag(kind)}{kind}: {message}")[:3500]
        try:
            r = requests.post(f"https://api.telegram.org/bot{self.token}/sendMessage",
                              json={"chat_id": self.chat_id, "text": text}, timeout=15)
        except requests.RequestException as exc:
            return False, f"network error: {type(exc).__name__}"
        return r.status_code == 200, f"HTTP {r.status_code}"

    def _run(self) -> None:
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        while True:
            text = self._q.get()
            for attempt in range(3):
                try:
                    r = requests.post(url, json={"chat_id": self.chat_id, "text": text}, timeout=10)
                    if r.status_code == 429:
                        time.sleep(min(30, 2 ** (attempt + 2)))
                        continue
                    if r.status_code >= 400:
                        logger.warning("telegram send failed: HTTP %s", r.status_code)
                    break
                except requests.RequestException as exc:
                    logger.warning("telegram send error: %s", redact_text(str(exc)))
                    time.sleep(2**attempt)
            time.sleep(self.min_interval_s)
