#!/usr/bin/env python3
"""One-time, local Telegram setup (`make telegram-setup`). Standard library only.

1. Asks for the BotFather token with a HIDDEN prompt (not echoed, not in shell history, never printed or logged).
2. Checks it with Telegram (getMe) and finds your chat id from the message you sent your bot (getUpdates).
   This one-time read happens only here; the running notifier stays outbound-only (sendMessage).
3. After you confirm, writes TRADEMIND_TELEGRAM_BOT_TOKEN and TRADEMIND_TELEGRAM_CHAT_ID into .env (mode 600),
   replacing older values and leaving every other line untouched.
Error messages never contain the request URL (it embeds the token).
"""

from __future__ import annotations

import getpass
import json
import os
import re
import stat
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env"
TOKEN_RE = re.compile(r"^\d{6,12}:[A-Za-z0-9_-]{30,}$")


def call(token: str, method: str) -> dict:
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/{method}", timeout=15) as r:  # noqa: S310
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Telegram rejected the request (HTTP {e.code}). Check the token; it was not saved.") from None
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"Could not reach Telegram ({type(e).__name__}). Nothing was saved.") from None


def upsert_env(values: dict[str, str]) -> None:
    lines = ENV.read_text().splitlines() if ENV.exists() else []
    keep = [ln for ln in lines if not any(ln.startswith(f"{k}=") for k in values)]
    keep += [f"{k}={v}" for k, v in values.items()]
    ENV.write_text("\n".join(keep) + "\n")
    os.chmod(ENV, stat.S_IRUSR | stat.S_IWUSR)


def main() -> int:
    print("Telegram setup. First send any message (e.g. 'hi') to your new bot in the Telegram app.")
    token = getpass.getpass("Paste the BotFather token (hidden, will not be shown): ").strip()
    if not TOKEN_RE.match(token):
        print("That does not look like a bot token (format 123456789:ABC...). Nothing was saved.")
        return 1
    me = call(token, "getMe")
    if not me.get("ok"):
        print("Telegram did not accept the token. Nothing was saved.")
        return 1
    print(f"Bot OK: @{me['result'].get('username')}")
    ups = call(token, "getUpdates").get("result", [])
    chats = {}
    for u in ups:
        msg = u.get("message") or u.get("edited_message") or {}
        c = msg.get("chat") or {}
        if c.get("type") == "private":
            chats[c["id"]] = c.get("first_name") or c.get("username") or "you"
    if not chats:
        print("No private message found. Send your bot a message in Telegram, then run this again.")
        return 1
    if len(chats) > 1:
        print("Several people messaged this bot; using the most recent one.")
    chat_id, name = list(chats.items())[-1]
    print(f"Found your chat (name: {name}).")
    if input("Save token and chat id to .env? [y/N] ").strip().lower() != "y":
        print("Nothing was saved.")
        return 1
    upsert_env({"TRADEMIND_TELEGRAM_BOT_TOKEN": token, "TRADEMIND_TELEGRAM_CHAT_ID": str(chat_id)})
    print("Saved to .env (permissions 600). Next:\n"
          "  docker compose up -d --force-recreate tradebot tradebot-scheduler\n"
          "  make telegram-test")
    return 0


if __name__ == "__main__":
    sys.exit(main())
