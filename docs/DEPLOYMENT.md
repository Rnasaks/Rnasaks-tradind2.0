# Vercel + Neon deployment

## Runtime model
- FastAPI runs as a Vercel Python Function.
- Neon PostgreSQL is the durable event and paper-ledger store.
- Telegram uses a webhook route; do not run polling or a long-lived bot process in a Function.
- Vercel Hobby scheduled scans run at most once per day. TradingView webhooks provide event-driven alerts when the user's TradingView plan supports webhook alerts.
- No exchange API keys or order execution code are used.

## Required Vercel environment variables
Set these in the Vercel project (Production and Preview as appropriate):
- `DATABASE_URL`: Neon pooled PostgreSQL connection string; require SSL.
- `WEBHOOK_SECRET`: random secret shared with the Pine input.
- `CRON_SECRET`: separate random secret for the scheduled scan endpoint.
- `TELEGRAM_BOT_TOKEN`: BotFather token.
- `TELEGRAM_ALLOWED_USER_IDS`: direct-message Telegram numeric user ID(s), comma-separated; used as the destination fallback if TELEGRAM_CHAT_ID is not set.
- `TELEGRAM_WEBHOOK_SECRET`: 1-256 chars, only A-Z/a-z/0-9/_/-.
- Optional `TELEGRAM_CHAT_ID`, `PAPER_EQUITY_USDT`, and risk/fee settings.

Generate secrets locally with:
```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```
Use a different value for each secret. Never commit secrets or expose them in browser-side variables.

## Deploy
Connect the GitHub repository to the Vercel project with the FastAPI framework preset. The supported entrypoint is `app/main.py` and `app.main:app`. Vercel's Python runtime reads `requirements.txt` / `pyproject.toml`.

## Register Telegram webhook
After the production deployment is ready, call:
```bash
curl -X POST "https://YOUR_PROJECT.vercel.app/telegram/register" \
  -H "X-Setup-Secret: $CRON_SECRET"
```
The endpoint registers `/telegram/webhook` with Telegram using `TELEGRAM_WEBHOOK_SECRET`. Then send `/start` to the bot from an authorized account.

## TradingView
1. Add `tradingview/spot_accumulation_breakout.pine` to TradingView Pine Editor and save it.
2. Apply it to Binance Spot chart on 15m or 1h.
3. Set the Pine input `Webhook secret` to the exact Vercel `WEBHOOK_SECRET`.
4. Create an alert using **Any alert() function call**.
5. Webhook URL: `https://YOUR_PROJECT.vercel.app/webhook/tradingview`.

## Routes
- `GET /` and `GET /health`: health and mode.
- `POST /webhook/tradingview`: authenticated TradingView event intake.
- `GET /cron/scan`: CRON_SECRET-protected public-data universe scan.
- `POST /telegram/webhook`: Telegram commands.
- `POST /telegram/register`: CRON_SECRET-protected webhook registration.
- Telegram commands: `/status`, `/signals`, `/perf`, `/pause`, `/resume`, `/tune`.

## Limitations and release gates
- Hobby scheduled scan is daily only, not a 15-minute scanner. The exact invocation can occur any time within the configured hour.
- Vercel Functions are request-driven and do not host an always-on polling process.
- Funding/OI, BTC.D/USDT.D, token unlock/news and order-book supply wall filters remain incomplete. Missing secondary context is not silently treated as verified.
- Paper lifecycle is not an exchange execution system. Results are not a validated edge.
- Before production alerts: run tests, verify Neon connectivity, test Telegram registration, test TradingView webhook replay/staleness, and run a walk-forward plus untouched holdout study.
