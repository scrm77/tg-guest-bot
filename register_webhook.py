"""One-shot script: tell Telegram where our webhook lives.

Run after deploy. Reads BOT_TOKEN, WEBHOOK_SECRET, PUBLIC_URL from .env.
"""
import os
import sys

import httpx
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.environ["BOT_TOKEN"]
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").rstrip("/")

if not PUBLIC_URL:
    sys.exit("PUBLIC_URL is empty — set it in .env (e.g. https://bot.example.com)")

TG_API = f"https://api.telegram.org/bot{BOT_TOKEN}"
WEBHOOK_URL = f"{PUBLIC_URL}/webhook"


def main() -> None:
    r = httpx.post(
        f"{TG_API}/setWebhook",
        json={
            "url": WEBHOOK_URL,
            "secret_token": WEBHOOK_SECRET,
            "allowed_updates": ["guest_message"],
            "drop_pending_updates": True,
        },
        timeout=15,
    )
    print("setWebhook:", r.status_code, r.text)
    r.raise_for_status()

    info = httpx.get(f"{TG_API}/getWebhookInfo", timeout=15)
    print("getWebhookInfo:", info.text)


if __name__ == "__main__":
    main()
