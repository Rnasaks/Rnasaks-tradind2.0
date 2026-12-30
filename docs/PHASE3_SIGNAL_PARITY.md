# Phase 3 — TradingView / Python Signal Parity

Status: **CORE RULES IMPLEMENTED; GOLDEN FIXTURE TESTED IN PYTHON; TRADINGVIEW PARITY NOT YET VERIFIED**

Branch: `phase1-signal-audit`

## Canonical parity contract

1. **Input identity:** compare identical symbol, exchange, timeframe, candle timestamps and OHLCV values. The committed fixture is deterministic and is a contract test, not live-market evidence.
2. **Closed candles:** only completed candles may contribute to indicators, structure, qualification or events.
3. **Execution range:** 15m prior 20 bars, excluding the current candle, define the prior high and low.
4. **Breakout:** current close > prior high, RVOL >= 1.5 and ATR expansion.
5. **Retest:** current low <= prior high, close > prior high, close > open and RVOL >= 1.0.
6. **Sweep-reclaim:** current low < prior low, close > prior low and close > open.
7. **HTF trend:** 1D and 4H close > EMA50 > EMA200, with rising EMA50. 1H execution trend is a separate gate.
8. **ATR:** 14-period Wilder RMA, SMA-seeded; ATR expansion compares current ATR/close with its 50-period SMA baseline.
9. **Structure:** strict 2-left/2-right confirmed pivots within the latest 120 execution candles. Pine pivot scan bounds were adjusted to match the Python 120-candle window. Stop must be below entry and 0.25–3.0 ATR away. TP1 is the nearest confirmed overhead pivot high. No synthetic target.
10. **Risk:** risk = entry - stop; reward = TP1 - entry; R:R = reward / risk. Non-positive risk/reward is invalid; qualification requires R:R >= 1.5.
11. **Scoring:** use identical normalized inputs, component weights, rounding and hard rejection gates. Score is a deterministic rule score, not a win probability.

## Golden fixture engine

Committed fixture: `tests/fixtures/golden_15m.json`

The fixture contains:
- A 25-candle 15m OHLCV baseline with four final-candle pattern cases.
- Expected breakout, retest and sweep-reclaim booleans.
- A structural pivot case with expected stop, TP1 and R:R.
- A negative structural case proving that missing overhead supply fails closed.

Python tests load this same fixture file and compare actual outputs with its expected contract. This provides deterministic regression coverage for the Python implementation and a stable source dataset for a manual TradingView comparison. It does **not** establish Pine parity by itself.

## Export comparison tool\n\nA deterministic CSV comparator is available at `tools/compare_tradingview_export.py`. It recalculates the Python 15m contract from exported OHLCV and compares the available Pine Data Window series, including ATR, RVOL, pattern booleans, structural stop/TP1 and R:R. It reports missing Pine columns as `NOT_COMPARABLE`; missing fields never count as passing. The input must contain at least 205 ordered, closed 15m OHLCV rows.\n\nRun:\n\n```bash\npython tools/compare_tradingview_export.py tradingview_export.csv --output parity_report.json\n```\n\nExit code `0` means every supported field was present and matched within tolerance. Exit code `2` means a mismatch or incomplete export. The tool cannot validate HTF provider context, Pine compilation, or profitability.\n\n## TradingView comparison procedure (manual gate)

1. Open `tradingview/spot_accumulation_breakout.pine` in Pine Editor and compile it in TradingView.
2. Load the exact fixture OHLCV sequence on a 15m chart, preserving candle order and closed-candle state. If direct fixture injection is unavailable, export chart data and record the exact symbol/timeframe/timestamp mapping before comparing; do not substitute unrelated live bars.
3. Export the Pine values from the TradingView Data Window / chart-data export. The Pine source now exposes `PARITY` series for priorLow, ATR14, ATR%, ATR baseline, RVOL20, ATR expansion, breakout, retest, sweep-reclaim, HTF bias, 1H execution trend, R:R, score, R:R gate, and dominance status/block. Existing visible plots expose priorHigh, structural stop and TP1.
4. Compare exported values against the fixture and Python outputs. Record any difference with candle timestamp, expected value, Pine value and Python value.
5. Do not enable production alerts or claim full parity until every mismatch is explained and Pine compilation plus exported-bar comparison are independently verified.

## Known release blockers

- Pine has not been compiled in TradingView by this workflow. The new Data Window parity series and 120-candle pivot-window correction are source changes only until TradingView compilation and export are confirmed.
- No TradingView-exported golden-fixture comparison is attached; zero Pine/Python mismatches have **not** been demonstrated.
- Pine and Python external context are not equivalent: Python requires verified funding/OI and dominance; Pine does not have a matching funding/OI provider. Final candidate eligibility is therefore not fully parity-equivalent.
- 1H `request.security` behavior at 15m versus 1h chart boundaries still requires exported-bar verification.
- News verification and chronological out-of-sample validation remain release gates.

## Validation evidence

- The Python golden fixture tests validate deterministic pattern booleans, structural stop, TP1, R:R and fail-closed missing-target behavior.
- GitHub Actions on latest verified commit `b08c082ace088da4ece051e15566a67d2ad7cbc2` completed successfully: **39 passed, 2 warnings** on Python 3.13 and **39 passed, 2 warnings** on Python 3.11. The general CI workflow also passed 39 tests.
- Python tests do not compile Pine and do not establish TradingView parity.

## Release policy

Keep PR #5 open and in draft. Do not merge, deploy, enable webhooks, or alter the existing Render deployment branch until the TradingView compile/export gate, external-context parity, and chronological out-of-sample validation are complete.
