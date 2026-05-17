"""Personal Telegram guest-mode bot.

Listens for `update.guest_message` from Telegram, filters by owner user id,
asks an LLM backend to generate a reply, and posts it back via
`answerGuestQuery`.

Two LLM backends are supported via the LLM_BACKEND env var:
  - "claude-code"   : use the locally-installed `claude` CLI via claude-agent-sdk
  - "anthropic-api" : use the Anthropic Messages API directly
"""
import asyncio
import logging
import os

import httpx
from aiohttp import web
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.environ["BOT_TOKEN"]
OWNER_USER_ID = int(os.environ["OWNER_USER_ID"])
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]
PORT = int(os.environ.get("PORT", "8080"))
LLM_BACKEND = os.environ.get("LLM_BACKEND", "claude-code").strip()

TG_API = f"https://api.telegram.org/bot{BOT_TOKEN}"
TELEGRAM_MSG_LIMIT = 4096
LLM_TIMEOUT_S = int(os.environ.get("LLM_TIMEOUT_S", "90"))

SYSTEM_PROMPT = (
    "You are a personal assistant replying inside a Telegram chat via the "
    "guest-bot feature. You can issue exactly one reply per invocation. "
    "Be concise and direct. Keep the reply under 4000 characters. "
    "Use plain text — no markdown headings, no code fences unless the user "
    "asked for code. If the user asked a factual or current-events question, "
    "use web search to verify before answering. Match the user's language."
)

log = logging.getLogger("tg-guest-bot")


# === LLM backend dispatch ============================================

if LLM_BACKEND == "claude-code":
    from claude_agent_sdk import ClaudeAgentOptions, query as _claude_query

    _ALLOWED_TOOLS = ["Read", "WebSearch", "WebFetch"]

    async def run_llm(prompt: str) -> str:
        options = ClaudeAgentOptions(
            system_prompt=SYSTEM_PROMPT,
            allowed_tools=_ALLOWED_TOOLS,
            max_turns=6,
        )
        chunks: list[str] = []
        async for msg in _claude_query(prompt=prompt, options=options):
            content = getattr(msg, "content", None)
            if isinstance(content, list):
                for block in content:
                    text = getattr(block, "text", None)
                    if text:
                        chunks.append(text)
        return "".join(chunks)

elif LLM_BACKEND == "anthropic-api":
    from anthropic import AsyncAnthropic

    _MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6")
    _MAX_TOKENS = int(os.environ.get("ANTHROPIC_MAX_TOKENS", "2000"))
    _client = AsyncAnthropic()

    async def run_llm(prompt: str) -> str:
        resp = await _client.messages.create(
            model=_MODEL,
            max_tokens=_MAX_TOKENS,
            system=[
                {
                    "type": "text",
                    "text": SYSTEM_PROMPT,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            tools=[
                {"type": "web_search_20250305", "name": "web_search", "max_uses": 5}
            ],
            messages=[{"role": "user", "content": prompt}],
        )
        chunks: list[str] = []
        for block in resp.content:
            if getattr(block, "type", None) == "text":
                chunks.append(block.text)
        return "".join(chunks)

else:
    raise SystemExit(
        f"Unknown LLM_BACKEND={LLM_BACKEND!r}. Use 'claude-code' or 'anthropic-api'."
    )


# === Telegram webhook handler ========================================

async def handle_webhook(request: web.Request) -> web.Response:
    if request.headers.get("X-Telegram-Bot-Api-Secret-Token") != WEBHOOK_SECRET:
        log.warning("bad secret header from %s", request.remote)
        return web.Response(status=401, text="bad secret")

    try:
        update = await request.json()
    except Exception:
        return web.Response(status=400, text="bad json")

    guest = update.get("guest_message")
    if not guest:
        return web.Response(text="ok")

    from_user = guest.get("from") or {}
    from_id = from_user.get("id")
    text = (guest.get("text") or guest.get("caption") or "").strip()
    query_id = guest.get("guest_query_id")

    if from_id != OWNER_USER_ID:
        log.info(
            "rejected non-owner: id=%s username=%s text=%r",
            from_id,
            from_user.get("username"),
            text[:120],
        )
        return web.Response(text="ok")

    if not query_id:
        log.error("owner update without guest_query_id: %s", update)
        return web.Response(text="ok")

    if not text:
        await answer_guest_query(query_id, "Hi! How can I help?")
        return web.Response(text="ok")

    asyncio.create_task(generate_and_reply(query_id, text))
    return web.Response(text="ok")


async def generate_and_reply(query_id: str, prompt: str) -> None:
    try:
        reply = await asyncio.wait_for(run_llm(prompt), timeout=LLM_TIMEOUT_S)
    except asyncio.TimeoutError:
        reply = "Taking too long — try again in a moment."
    except Exception:
        log.exception("LLM failed")
        reply = "Error processing your request."

    reply = (reply or "").strip() or "(empty reply)"
    if len(reply) > TELEGRAM_MSG_LIMIT:
        reply = reply[: TELEGRAM_MSG_LIMIT - 1] + "…"

    try:
        await answer_guest_query(query_id, reply)
    except Exception:
        log.exception("answerGuestQuery failed")


async def answer_guest_query(query_id: str, text: str) -> dict:
    payload = {
        "guest_query_id": query_id,
        "result": {
            "type": "article",
            "id": "reply",
            "title": "reply",
            "input_message_content": {"message_text": text},
        },
    }
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(f"{TG_API}/answerGuestQuery", json=payload)
        if r.status_code >= 400:
            log.error("answerGuestQuery %s: %s", r.status_code, r.text)
        r.raise_for_status()
        return r.json()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    log.info(
        "starting tg-guest-bot, owner=%s port=%s backend=%s",
        OWNER_USER_ID,
        PORT,
        LLM_BACKEND,
    )
    app = web.Application()
    app.router.add_post("/webhook", handle_webhook)
    app.router.add_get("/healthz", lambda _r: web.Response(text="ok"))
    web.run_app(app, host="0.0.0.0", port=PORT, print=None)


if __name__ == "__main__":
    main()
