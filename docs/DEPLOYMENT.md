# Render deployment and release prerequisites

## Runtime
- FastAPI runs as a Render Python web service on the dedicated `rnasaks-institutional-spot` release branch after the PR is merged into `render-free-advanced-scanner`.
- Binance public Spot is primary scanner data; OKX public Spot is fallback for scanner diagnostics only.
- TradingView Binance webhook validation is Binance-only and fails closed if Binance candles cannot be verified.
- No exchange execution keys, leverage, or live orders are supported.

## Required Render environment variables
Keep existing Telegram values and configure:
- `DATABASE_URL`: durable PostgreSQL/Neon connection string with SSL. Render Free local filesystem is ephemeral; SQLite on the free instance is not a durable paper ledger.
- `WEBHOOK_SECRET`: a unique random secret shared only with the Pine Script input.
- `CRON_SECRET`: separate random secret for `/cron/scan`.
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID` (the app also accepts `TELEGRAM_TARGET_CHAT_ID`)
- `TELEGRAM_WEBHOOK_SECRET`

Generate distinct secrets in a trusted local terminal:
```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```
Never commit secrets or send them in chat.

## TradingView setup (manual validation required)
1. Open `tradingview/spot_accumulation_breakout.pine` in TradingView Pine Editor.
2. Save and compile it in the Pine Editor; this repository cannot remotely certify TradingView's proprietary compiler.
3. Apply it to a Binance Spot chart on 15m or 1h.
4. Set `Webhook secret` to the exact Render `WEBHOOK_SECRET`.
5. Create an alert using **Any alert() function call**.
6. Webhook URL: `https://rnasaks-advanced-scanner-hpr0.onrender.com/webhook/tradingview`.

## Release gates before enabling lifecycle alerts
- GitHub CI must pass on the latest commit.
- Confirm `/health` and `/health/db` report healthy and durable PostgreSQL.
- Verify Telegram webhook registration and command flow.
- Verify TradingView Pine compilation and test SETUP_READY, ENTRY_TRIGGERED, TP1/TP2/TP3 and invalidation webhooks.
- Run a frozen-parameter chronological walk-forward study and untouched out-of-sample holdout with a sufficiently large trade sample, realistic fees/spread/slippage and gap assumptions.
- Integrate and verify news/token-unlock data before treating those risk warnings as covered.

The current EMA backtest is a research baseline, not a fill-accurate execution simulator or evidence of strategy edge. Do not describe a 78/100 rule score as a 78% win probability. Paper trading only; no live exchange execution.
