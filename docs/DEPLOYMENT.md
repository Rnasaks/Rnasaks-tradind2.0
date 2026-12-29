# Deployment and operating guide

## Local
1. Python 3.11+; create a virtual environment.
2. `pip install -r requirements.txt`
3. Copy `.env.example` to `.env`; set a long random WEBHOOK_SECRET. Keep ALERTS_ENABLED=false initially.
4. Run tests: `pytest -q`
5. Start API: `uvicorn app.main:app --host 0.0.0.0 --port 8000`

## TradingView
Add the Pine v6 indicator, create an alert using **Any alert() function call**, and set the webhook URL to `https://YOUR_HOST/webhook/tradingview`. Replace the Pine secret input with the same secret configured on the server. The secret travels in the JSON body over HTTPS; rotate it if exposed. Use a dedicated low-privilege webhook secret, never an exchange key.

## Render
Use a persistent disk mounted at `/var/data`, set `DATABASE_PATH=/var/data/rnasaks.db`, build command `pip install -r requirements.txt`, start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Set secrets in the Render dashboard, not in Git. Free instances may sleep and are not a reliable 24/7 webhook receiver.

## Vercel
This project is a long-running FastAPI + SQLite + chart-rendering service. Vercel serverless functions are not a suitable durable SQLite/background-worker host. Use a persistent Python host for the API and database; Vercel may host a separate static dashboard only.

## GitHub Actions fallback scanner
Scheduled Actions can run a public-data scan, but schedules are not real-time, may be delayed, and free minutes/usage are limited. Do not represent it as a substitute for TradingView realtime alerts.

## Release gates
Do not enable production Telegram alerts until: unit tests pass; historical walk-forward and untouched holdout are run; fee/slippage sensitivity is reported; drawdown and trade count pass project-defined thresholds; webhook replay/dedup tests pass. Paper mode only. This release does not claim validated edge.
