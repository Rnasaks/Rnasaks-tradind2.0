# RNASAKS Spot Intelligence System

Analysis-only crypto Spot research, TradingView alert validation, deterministic confluence scoring, annotated charting and paper lifecycle tracking.

## Safety boundaries
- Spot/cash-only research. No leverage, private exchange execution keys, order placement or withdrawals.
- Binance public Spot is the primary scanner data source. OKX public Spot is a secondary fallback for diagnostic scanning only.
- TradingView alerts identify Binance Spot candles and are cross-checked against Binance public OHLCV only. OKX data is never substituted to validate a Binance webhook.
- Paper trades are simulations. A confluence score is a deterministic rule score, not a probability or evidence of a profitable edge.

## Implemented architecture
- TradingView Pine Script v6: confirmed-bar setup/entry/TP/SL events, 1D/4H EMA bias, range breakout, retest and sweep-reclaim conditions, RVOL/ATR filters, BTC.D and USDT.D context fields.
- FastAPI webhook: secret authentication, confirmed-candle and age checks, Binance candle cross-check, event deduplication and setup cooldown.
- Quant scoring: 30/25/15/10/20 weighted 0-100 score, hard gates for HTF bias, R:R >= 1.5, dominance context, funding/OI context, liquidity and configured warnings.
- Public market data: Binance-first with OKX fallback for scanner OHLCV and top USDT Spot universe.
- Risk/paper: fixed-fractional sizing, fee/slippage/spread assumptions, cash buffer, concurrent-position cap, correlation cluster cap and loss-streak breaker.
- Lifecycle: SQLite/Postgres event journal, paper position state, TP1/TP2/TP3 and MFE/MAE.
- Charts: dark candlestick chart, EMA50/200, RVOL, demand/supply shading, Entry/SL/TP levels and provider label.
- Validation: chronological walk-forward/OOS release-gate function.

## Important limitations before any alert release
- Funding/OI is fetched from OKX public Swap endpoints as secondary sentiment context; it is not Spot execution data.
- BTC.D and USDT.D are supplied by TradingView symbols and must be available on the chart account.
- News and token-unlock feed is not connected yet. The system surfaces this as an explicit warning; it must not be represented as verified.
- The walk-forward gate is implemented, but a trustworthy historical dataset, net-of-fee trade outcomes and untouched holdout run still need to be produced before the system can be called validated.
- The Pine script has not been compiled by TradingView in this environment. Validate it in Pine Editor before creating the webhook alert.
- The current free Render instance has ephemeral local storage. Use a durable database or persistent disk before relying on long-term paper ledger/audit history.

## Run locally
```bash
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
pytest -q
```

## TradingView
Use `tradingview/spot_accumulation_breakout.pine` on Binance Spot 15m or 1h. Configure a long random webhook secret matching `WEBHOOK_SECRET` and create an alert with **Any alert() function call** to `/webhook/tradingview`.

Never commit secrets. Configure `WEBHOOK_SECRET`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, and `TELEGRAM_WEBHOOK_SECRET` only as service environment variables.
