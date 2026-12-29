# RNASAKS Spot Intelligence System

Strict analysis-only crypto spot research and paper-trading platform.

## Safety boundary
- Binance Spot public market data only; no exchange credentials, order placement, margin, leverage, or withdrawals.
- Telegram is notification/control-plane only. Commands can pause analysis and inspect paper state; they cannot execute trades.
- All trade plans are hypothetical paper plans. A confluence score is not a win probability.

## Initial architecture
FastAPI webhook ingress (TradingView), deterministic validation/scoring, SQLite event journal, ccxt public OHLCV cross-check, mplfinance chart rendering, Telegram lifecycle notifications, paper portfolio/risk engine, and walk-forward research gates.

## Status
Repository initialized. Implementation is being added incrementally. Live alerts remain disabled until secrets are configured and out-of-sample validation gates pass.

## Quick start
See `docs/DEPLOYMENT.md` and `.env.example`. Never commit credentials.