# Phase 3 — TradingView / Python Signal Parity

Status: **AUDIT COMPLETE; IMPLEMENTATION NOT YET VERIFIED**

Audit target: `phase1-signal-audit` at `e44f099f7057c1f5fb4a02a15f8b6e84349bf8a1`.

This document records observed behavior in the current Pine v6 script and Python scanner. It is a gap analysis, not a claim that the two engines currently agree.

## Confirmed parity gaps

| Area | TradingView Pine v6 | Python scanner | Required resolution |
|---|---|---|---|
| Execution range | 15m chart's prior `rangeLen` bars | 15m prior 20 bars for sweep, but breakout compares 15m close to the 1h prior high | Use one explicitly defined execution-timeframe range reference in both engines. |
| Breakout | 15m close above 15m prior high, RVOL >= 1.5, ATR expansion | 15m close above 1h prior high and RVOL >= 1.5; no matching expansion condition | Align timeframe, lookback, and volatility condition. |
| Retest | 15m low tests/reclaims 15m prior high | 15m low tests/reclaims 1h prior high | Define whether retest is an execution-timeframe or 1h level, then implement identically. |
| HTF trend | 1D + 4H EMA50 above EMA200; EMA50 rising | Same bias plus 1H execution trend; strict audit additionally requires EMA200 rising on 1D/4H | Add explicit matching 1H trend and EMA slope requirements to Pine, or remove them from the Python eligibility contract. |
| ATR | Pine `ta.atr(14)` (Wilder/RMA) | Pandas EWM with `alpha=1/14, adjust=False` | Match initialization and smoothing exactly; verify against fixed OHLC fixtures. |
| Structural stop | Lowest low of prior 10 bars | Latest confirmed 2-left/2-right pivot low within lookback and ATR distance limits | Replace the Pine proxy with the same confirmed-pivot algorithm. |
| TP1 / R:R | Uses 50-day daily high if above entry; otherwise assumes 3R; setup targets separately use 1.5/2.5/3.5 ATR-risk multiples | Requires a confirmed overhead swing high and computes actual reward/risk from pivot stop | Remove synthetic 3R fallback; calculate TP1 from the same confirmed overhead pivot. |
| Candle confirmation | New setup is gated by `barstate.isconfirmed` | Scanner relies on provider's `closed_only=True` input | Preserve both safeguards and test timestamp/candle identity. |
| Setup lifecycle | Pine emits stateful setup, entry, invalidation and target events | Scanner is a per-scan diagnostic row; lifecycle is managed elsewhere | Keep event lifecycle separate from candidate qualification and verify event inputs against the same setup snapshot. |

## Canonical parity contract

1. **Market data:** Binance Spot OHLCV is the canonical parity input. Compare identical symbol, timeframe, candle open/close timestamps, and OHLCV values. Do not compare different provider candles.
2. **Closed candles only:** no forming candle may contribute to indicators, structure, setup qualification, or event generation.
3. **Execution timeframe:** 15m and 1h are supported. The timeframe and all lookbacks must be explicit inputs, not implicit cross-timeframe substitutions.
4. **HTF bias:** 1D and 4H EMA50/EMA200 relationship and slope rules must be stated once and implemented identically. 1H execution trend is a separate, explicit gate.
5. **Patterns:** breakout, sweep-reclaim, and retest must use identical reference levels, comparisons, and volume/volatility gates.
6. **Structure:** only fully confirmed pivots may define structural stop and overhead TP1. No synthetic target or unverified R:R is permitted.
7. **Risk:** `risk = entry - stop`; `reward = TP1 - entry`; `R:R = reward / risk`. Reject non-positive risk/reward and require the configured minimum R:R.
8. **Scoring:** both engines must use the same normalized inputs, component weights, rounding, and hard rejection gates. A score is a deterministic rule score, not a win probability.
9. **Parity evidence:** fixed fixtures must compare indicator values, boolean gates, stop, TP1, R:R, score components, final score, and eligibility. Any unexplained mismatch blocks release.

## Current blockers

- Pine has not been compiled in TradingView in this environment.
- No shared golden OHLCV fixture or exported TradingView bar-by-bar comparison exists yet.
- The current scanner and Pine script use different structural stop/target definitions and different breakout/retest reference levels.
- A passing Python unit-test suite alone cannot establish TradingView parity.

## Exit criteria

- A single documented signal contract is implemented in both engines.
- Golden fixtures cover breakout, sweep-reclaim, retest, invalid structure, insufficient R:R, unconfirmed candle, and HTF disagreement.
- Python tests pass and a TradingView-exported comparison shows zero unexplained mismatches on the fixtures.
- Pine compilation is confirmed in TradingView before webhook activation.
- No merge or deployment until the parity and chronological out-of-sample release gates pass.
