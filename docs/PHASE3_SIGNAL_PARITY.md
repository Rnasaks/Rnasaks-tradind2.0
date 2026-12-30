# Phase 3 — TradingView / Python Signal Parity

Status: **CORE IMPLEMENTATION IN PROGRESS; NOT RELEASE-VALIDATED**

Audit target: `phase1-signal-audit` at `e44f099f7057c1f5fb4a02a15f8b6e84349bf8a1`.

This document records observed behavior in the current Pine v6 script and Python scanner. It is a gap analysis, not a claim that the two engines currently agree.

## Confirmed parity gaps

| Area | TradingView Pine v6 | Python scanner | Required resolution |
|---|---|---|---|
| Execution range | 15m chart's prior `rangeLen` bars | 15m prior 20 bars for sweep, but breakout compares 15m close to the 1h prior high | Use one explicitly defined execution-timeframe range reference in both engines. |
| Breakout | 15m close above 15m prior high, RVOL >= 1.5, ATR expansion | 15m close above 1h prior high and RVOL >= 1.5; no matching expansion condition | Align timeframe, lookback, and volatility condition. |
| Retest | 15m low tests/reclaims 15m prior-20 high, bullish close, RVOL >= 1.0 | Now uses the same 15m level and conditions | Core execution rule aligned in source; still requires golden-fixture verification. |
| HTF trend | 1D + 4H close above EMA50, EMA50 above EMA200 and EMA50 rising; 1H execution trend | Scanner now uses the same 1D/4H EMA50 slope rule and separate 1H trend gate | Core rule aligned in source; chart-timeframe boundary behavior still needs TradingView export verification. |
| ATR | Pine `ta.atr(14)` (Wilder/RMA) | Python now uses SMA-seeded Wilder RMA | Formula and seed aligned in source; validate with exported TradingView values. |
| Structural stop | Now uses strict confirmed 2-left/2-right pivots over 120 bars and 0.25–3.0 ATR stop distance | Confirmed 2-left/2-right pivots over 120 bars and 0.25–3.0 ATR | Source logic aligned; validate edge cases and tie handling. |
| TP1 / R:R | Now uses nearest confirmed overhead pivot high; no synthetic fallback | Uses nearest confirmed overhead pivot high and actual pivot stop | Source logic aligned; validate identical pivot selection with fixtures. |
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


## Implementation commits

- Python scanner execution patterns now use the same 15m prior-20 range, bullish retest rule, breakout RVOL/ATR-expansion gates, and HTF/1H trend contract as the Pine source.
- Python ATR now uses SMA-seeded Wilder RMA to match Pine `ta.atr(14)`; Python score component rounding now matches Pine positive-value `math.round`.
- Pine now uses strict confirmed 2-left/2-right pivots over the latest 120 bars for stop and TP1, and no longer fabricates a 3R TP1 when overhead structure is absent.
- Added `tests/test_signal_parity.py` fixtures for ATR calculation, breakout reference, and retest confirmation.

## Known non-parity / release blockers

- External context is not equivalent: Python requires verified funding/OI and dominance context in its hard gate; Pine currently has TradingView dominance context but no matching funding/OI provider. Therefore final candidate eligibility is **not yet parity-equivalent**, even where core price-action rules match.
- TradingView Pine compilation and chart-export comparison have not been performed. No claim of zero mismatch is made.
- The 1H request.security behavior at 15m versus 1h chart boundaries must be checked with exported bars before enabling alerts.
- Python tests have been added but the latest GitHub Actions run has not yet been observed for this commit.
