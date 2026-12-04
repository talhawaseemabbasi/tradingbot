#!/usr/bin/env python3
"""Send ONE test message through the outbound-only TradeMind notifier (`make telegram-test`).

Runs inside the scheduler container, which receives TRADEMIND_TELEGRAM_BOT_TOKEN / TRADEMIND_TELEGRAM_CHAT_ID from .env.
Prints only whether it worked and the HTTP status - never the token or chat id. Exit 0 = delivered.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from trademind.notify import Notifier  # noqa: E402


def main() -> int:
    n = Notifier("paper")
    ok, detail = n.send_sync("telegram_test", "TradeMind test message. Alerts are outbound-only: this bot cannot accept "
                                              "commands and cannot place, change or cancel orders.")
    print(f"telegram configured: {'yes' if n.enabled else 'no'}; delivered: {'yes' if ok else 'no'} ({detail})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
