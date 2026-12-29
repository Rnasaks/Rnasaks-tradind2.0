# Research and release gates

A Pine alert is a candidate, not a trade instruction. The server must independently verify market data and reject invalid/stale/replayed events. Score components are rule scores, not calibrated probabilities.

Before enabling outbound Telegram trade-plan alerts:
1. Freeze the strategy and parameters before holdout evaluation.
2. Use chronological train/validation/untouched holdout splits; never random-shuffle time series.
3. Include taker fees, spread, slippage, partial fills, missed fills, and conservative stop-gap assumptions.
4. Report trade count, expectancy per trade, profit factor, max drawdown, exposure, turnover, and regime breakdown.
5. Run parameter sensitivity and walk-forward windows; reject unstable parameter neighborhoods.
6. Compare against buy-and-hold and simple EMA baselines.
7. Require minimum sample size and confidence intervals; no threshold is accepted solely because it maximizes historical return.
8. Paper trade prospectively before any real-world use.

This repository's initial EMA backtest is a baseline utility, not a full fill-accurate simulator. No strategy performance claim is made.
