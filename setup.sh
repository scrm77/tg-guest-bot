#!/usr/bin/env bash
# Interactive setup wizard for tg-guest-bot.
# Asks for the few values that vary per-user and writes a .env file.
set -euo pipefail

cd "$(dirname "$0")"

if [[ -f .env ]]; then
  read -rp ".env already exists. Overwrite? [y/N] " yn
  [[ "${yn:-N}" =~ ^[Yy] ]] || { echo "Aborted."; exit 0; }
fi

echo
echo "Personal Telegram guest-bot setup"
echo "================================="
echo

read -rp "Telegram BOT_TOKEN (from @BotFather, must have Guest Mode enabled): " BOT_TOKEN
read -rp "Your Telegram user ID (DM @userinfobot to find it): " OWNER_USER_ID
read -rp "Public domain for the webhook (e.g. bot.example.com): " PUBLIC_HOST
read -rp "Email for Let's Encrypt (press Enter to skip): " ACME_EMAIL

echo
echo "Choose LLM backend:"
echo "  1) claude-code   — use local 'claude' CLI (requires Claude Pro/Max + 'claude login')"
echo "  2) anthropic-api — use Anthropic API key (you pay per token)"
read -rp "[1/2] " backend_choice

case "${backend_choice}" in
  1)
    LLM_BACKEND="claude-code"
    default_claude_dir="$HOME/.claude"
    read -rp "Path to your Claude config dir [${default_claude_dir}]: " CLAUDE_CONFIG_DIR
    CLAUDE_CONFIG_DIR="${CLAUDE_CONFIG_DIR:-$default_claude_dir}"
    ANTHROPIC_API_KEY=""
    if [[ ! -f "${CLAUDE_CONFIG_DIR}/.credentials.json" ]]; then
      echo
      echo "⚠️  ${CLAUDE_CONFIG_DIR}/.credentials.json not found."
      echo "    Run 'claude login' first, then re-run this script."
      exit 1
    fi
    ;;
  2)
    LLM_BACKEND="anthropic-api"
    read -rp "Anthropic API key: " ANTHROPIC_API_KEY
    CLAUDE_CONFIG_DIR=""
    ;;
  *)
    echo "Invalid choice." >&2
    exit 1
    ;;
esac

WEBHOOK_SECRET=$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")

cat > .env <<EOF
BOT_TOKEN=${BOT_TOKEN}
OWNER_USER_ID=${OWNER_USER_ID}
WEBHOOK_SECRET=${WEBHOOK_SECRET}
PUBLIC_URL=https://${PUBLIC_HOST}
PUBLIC_HOST=${PUBLIC_HOST}
ACME_EMAIL=${ACME_EMAIL}
PORT=8080
LLM_BACKEND=${LLM_BACKEND}
CLAUDE_CONFIG_DIR=${CLAUDE_CONFIG_DIR}
ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY}
ANTHROPIC_MODEL=claude-sonnet-4-6
EOF
chmod 600 .env

mkdir -p .claude-empty

cat <<EOF

✅ .env written (chmod 600).

Next:
  1) Add DNS A-record: ${PUBLIC_HOST} → \$(this server's public IP)
  2) docker compose up -d        # builds image, starts bot + Caddy (auto-SSL)
  3) Wait ~30s for Caddy to issue the cert
  4) python3 register_webhook.py # tells Telegram where to send updates

Then tag your bot in any chat — only YOU (id ${OWNER_USER_ID}) will get a reply.
EOF
