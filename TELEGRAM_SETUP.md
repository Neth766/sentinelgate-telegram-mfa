# Telegram Setup

SentinelGate talks to the **official Telegram Bot API** only. It supports three modes:

| `SG_TELEGRAM_MODE` | Use | Needs bot token |
|---|---|---|
| `dev_outbox` | Local development without a bot; messages go to the in-app **Telegram simulator** | No (refused in production) |
| `polling` | Local development with a real bot (`getUpdates`) | Yes |
| `webhook` | Production (HTTPS webhook with secret token) | Yes |

## 1. Create a bot
1. In Telegram, open **@BotFather** (check for the blue verification tick) and send `/newbot`.
2. Choose a display name and a username ending in `bot`.
3. BotFather replies with a token like `123456789:AA…`. **Treat it as a password.**
4. Optional: `/setdescription`, `/setuserpic`, and `/setjoingroups` → *Disable* (SentinelGate only uses private chats).

## 2. Configure (local polling)
Edit `backend\.env`:
```
SG_TELEGRAM_MODE=polling
SG_TELEGRAM_BOT_TOKEN=123456789:AA...
SG_TELEGRAM_BOT_USERNAME=your_bot_username
```
Restart the backend. A polling worker starts automatically. It removes any existing webhook first, because polling and webhooks are mutually exclusive. To run the worker as a separate process instead, use `python -m app.cli poll`.

Check health in **Admin → Configuration & health** (*Telegram Bot API: reachable*).

## 3. Production webhook
Requirements: a public HTTPS URL. Telegram accepts ports 443, 80, 88 and 8443, and needs a valid certificate.
```
SG_ENVIRONMENT=production
SG_PUBLIC_URL=https://auth.example.com
SG_TELEGRAM_MODE=webhook
SG_TELEGRAM_WEBHOOK_SECRET=<16-256 chars of A-Z a-z 0-9 _ ->
SG_COOKIE_SECURE=true
```
Generate a webhook secret:
```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```
Register it once:
```powershell
cd backend; .\.venv\Scripts\python -m app.cli set-webhook
.\.venv\Scripts\python -m app.cli webhook-info
```
Telegram then calls `https://auth.example.com/api/telegram/webhook` with the header `X-Telegram-Bot-Api-Secret-Token`. Requests without the correct header are rejected with 401 and audited.

If you deploy behind a reverse proxy, set `SG_TRUST_PROXY_HEADERS=true` **only** if the proxy overwrites `X-Forwarded-For`. Otherwise clients can spoof their IP. Location appears in messages only when a trusted edge sets `CF-IPCountry` or `X-Geo-Country`.

## 4. Users must start the bot
Bots cannot message a user first. The linking wizard's deep link (`https://t.me/<bot>?start=<token>`) makes the user press **Start**. If a user later blocks the bot, delivery fails with `blocked`. The UI explains how to unblock the bot, and recovery codes remain available.

## 5. Bot token rotation
Rotate immediately if the token may have leaked (committed to git, pasted in chat, exposed in logs or screenshots):
1. In @BotFather: `/mybots` → your bot → *API Token* → **Revoke current token**. The old token stops working at once.
2. Put the new token in `SG_TELEGRAM_BOT_TOKEN` (or your secret manager) and restart the service.
3. In webhook mode, run `python -m app.cli set-webhook` again. Also consider rotating `SG_TELEGRAM_WEBHOOK_SECRET`.
4. Review **Admin → Audit log** for `telegram.*` events and unexpected deliveries during the exposure window.
5. If the token was committed to git, purge it from history *and* rotate it. Purging alone is not enough.

Never place the token in frontend code, screenshots, issue reports or logs. SentinelGate scrubs token patterns from exceptions and log lines, and hides it from `repr()`.

## 6. Limits
Telegram's limits are roughly 1 message per second per chat and 30 per second overall. SentinelGate paces outbound messages, honours `retry_after` on HTTP 429, and retries transient 5xx and timeout errors up to 3 times with backoff.

## 7. Encryption reminder
Bot chats are cloud chats. Telegram encrypts them between the client and its servers, and can read them. Users should protect their Telegram account with a passcode and Telegram's own Two-Step Verification.
