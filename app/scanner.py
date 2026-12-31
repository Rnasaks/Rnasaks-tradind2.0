"""Multi-timeframe Spot scanner; closed candles only; no orders."""
import logging
import time
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

import pandas as pd
from app.quant import score_setup
from app.qualification import structural_risk_reward
from app.context import market_context
from app.dual_market import top_usdt_symbols, fetch_ohlcv_with_provider

log = logging.getLogger(__name__)
FRAMES = ("1d", "4h", "1h", "15m")
MAX_SCAN_WORKERS = 2
# Two independent symbols failing with the explicit dual-provider outage
# signature indicate a systemic outage, not pair-specific missing history.
PROVIDER_OUTAGE_FAILURE_THRESHOLD = 2


def _frame_metrics(df):
    if len(df) < 205:
        raise ValueError(f"insufficient_closed_candles:{len(df)}")
    close, high, low, volume = df["Close"], df["High"], df["Low"], df["Volume"]
    ema50 = close.ewm(span=50, adjust=False).mean()
    ema200 = close.ewm(span=200, adjust=False).mean()
    prev = close.shift(1)
    tr = pd.concat([high-low, (high-prev).abs(), (low-prev).abs()], axis=1).max(axis=1)
    # Match Pine ta.atr(14): Wilder RMA seeded by the first 14-TR SMA.
    tr_values = tr.to_numpy(dtype=float)
    if len(tr_values) < 14:
        raise ValueError("insufficient_true_range_for_atr")
    atr_values = [float("nan")] * len(tr_values)
    atr_values[13] = float(pd.Series(tr_values[:14]).mean())
    for i in range(14, len(tr_values)):
        atr_values[i] = (atr_values[i - 1] * 13.0 + tr_values[i]) / 14.0
    atr = float(atr_values[-1])
    avg = float(volume.rolling(20).mean().iloc[-1])
    rvol = float(volume.iloc[-1] / avg) if avg > 0 else 0.0
    prior_high = float(high.iloc[-21:-1].max())
    prior_low = float(low.iloc[-21:-1].min())
    ema50_slope_up = bool(ema50.iloc[-1] > ema50.iloc[-2])
    ema200_slope_up = bool(ema200.iloc[-1] > ema200.iloc[-2])
    atr_pct_series = pd.Series(atr_values, index=df.index) / close
    atr_pct_baseline = float(atr_pct_series.rolling(50).mean().iloc[-1])
    expansion = bool(atr / float(close.iloc[-1]) > atr_pct_baseline)
    compression = bool(atr / float(close.iloc[-1]) < atr_pct_baseline)
    return {
        "close": float(close.iloc[-1]), "ema50": float(ema50.iloc[-1]),
        "ema200": float(ema200.iloc[-1]),
        "trend_up": bool(ema50.iloc[-1] > ema200.iloc[-1] and close.iloc[-1] > ema50.iloc[-1]),
        "ema50_slope_up": ema50_slope_up,
        "ema200_slope_up": ema200_slope_up, "atr": atr,
        "atr_pct": atr / float(close.iloc[-1]), "atr_pct_baseline": atr_pct_baseline,
        "expansion": expansion, "compression": compression, "rvol": rvol,
        "prior_high": prior_high, "prior_low": prior_low,
    }


def _execution_patterns(frame, metrics):
    """Canonical 15m patterns; all reference levels exclude the current candle."""
    last = frame.iloc[-1]
    prior_high, prior_low = metrics["prior_high"], metrics["prior_low"]
    close = float(last["Close"])
    open_ = float(last["Open"])
    low = float(last["Low"])
    sweep_reclaim = low < prior_low and close > prior_low and close > open_
    breakout = close > prior_high and metrics["rvol"] >= 1.5 and metrics["expansion"]
    retest = (
        low <= prior_high and close > prior_high and close > open_
        and metrics["rvol"] >= 1.0
    )
    return {
        "sweep_reclaim": bool(sweep_reclaim),
        "breakout": bool(breakout),
        "retest": bool(retest),
    }



def _execution_pattern_diagnostics(frame, metrics, patterns):
    """Expose the exact closed-candle conditions behind each 15m pattern."""
    last = frame.iloc[-1]
    close = float(last["Close"])
    open_ = float(last["Open"])
    low = float(last["Low"])
    prior_high = float(metrics["prior_high"])
    prior_low = float(metrics["prior_low"])
    bullish_close = close > open_
    above_prior_high = close > prior_high
    swept_prior_low = low < prior_low
    close_above_prior_low = close > prior_low
    low_touched_prior_high = low <= prior_high
    breakout_rvol_ok = float(metrics["rvol"]) >= 1.5
    retest_rvol_ok = float(metrics["rvol"]) >= 1.0
    expansion_ok = bool(metrics["expansion"])
    return {
        "candle": {"open": open_, "high": float(last["High"]), "low": low, "close": close},
        "reference": {"prior_20_high": prior_high, "prior_20_low": prior_low},
        "metrics": {"rvol_20": round(float(metrics["rvol"]), 4), "atr_expansion": expansion_ok},
        "conditions": {
            "bullish_close": bullish_close,
            "close_above_prior_20_high": above_prior_high,
            "low_swept_prior_20_low": swept_prior_low,
            "close_above_prior_20_low": close_above_prior_low,
            "low_touched_prior_20_high": low_touched_prior_high,
            "confirmed_sweep_reclaim": bool(patterns["sweep_reclaim"]),
            "confirmed_retest_prior_20_high": bool(patterns["retest"]),
            "breakout_rvol_at_least_1_5": breakout_rvol_ok,
            "retest_rvol_at_least_1_0": retest_rvol_ok,
            "atr_expansion": expansion_ok,
        },
        "patterns": dict(patterns),
    }

def analyze_symbol(symbol, context=None):
    # Fetch independent timeframes concurrently. The provider client serializes
    # requests per host and applies stricter pacing/cooldowns to OKX.
    with ThreadPoolExecutor(max_workers=len(FRAMES)) as pool:
        futures = {
            tf: pool.submit(fetch_ohlcv_with_provider, symbol, tf, 260, True)
            for tf in FRAMES
        }
        fetched = {}
        for tf in FRAMES:
            try:
                fetched[tf] = futures[tf].result()
            except Exception as exc:
                # Preserve the exact timeframe so a missing-history failure is
                # distinguishable from an exchange-wide provider outage.
                raise RuntimeError(
                    f"TIMEFRAME_DATA_FAILURE[{tf}]: {type(exc).__name__}: {str(exc)[:260]}"
                ) from exc
    frames = {tf: item[0] for tf, item in fetched.items()}
    providers = {tf: item[1] for tf, item in fetched.items()}
    m = {tf: _frame_metrics(frames[tf]) for tf in FRAMES}
    d1, h4, h1, m15 = (m[tf] for tf in FRAMES)
    htf = d1["trend_up"] and h4["trend_up"] and d1["ema50_slope_up"] and h4["ema50_slope_up"]
    # Canonical HTF rule: 1D + 4H EMA50>EMA200 and EMA50 rising.
    # 1H execution trend is a separate gate, matching the Pine contract.
    htf_strict = htf
    # Execution patterns use the same 15m prior-20-bar levels as Pine.
    patterns = _execution_patterns(frames["15m"], m15)
    pattern_diagnostics = _execution_pattern_diagnostics(frames["15m"], m15, patterns)
    sweep_reclaim = patterns["sweep_reclaim"]
    breakout = patterns["breakout"]
    retest = patterns["retest"]
    atr_pct = m15["atr_pct"]
    volatility_ok = 0.002 <= atr_pct <= 0.04
    trend_score = 1.0 if htf and h1["trend_up"] else 0.0
    liquidity_score = 1.0 if sweep_reclaim or retest else 0.7 if breakout else 0.0
    volume_score = min(1.0, max(0.0, (m15["rvol"] - 0.8) / 1.7))
    vol_score = 1.0 if m15["expansion"] else 0.5 if m15["compression"] else 0.0
    structural = structural_risk_reward(frames["15m"], m15["close"], m15["atr"])
    rr_ok = bool(structural["verified"] and structural["rr_tp1"] >= 1.5)
    context = context if context is not None else market_context()
    quant_score = score_setup({
        "confirmed": True,
        "htf_aligned": bool(htf_strict),
        "rr_tp1": structural["rr_tp1"] if structural["verified"] else 0.0,
        "trend_structure": trend_score,
        "liquidity_retest": liquidity_score,
        "volume_proxy": volume_score,
        "volatility": vol_score,
        "risk_reward": 1.0 if rr_ok else 0.0,
        "illiquid": m15["rvol"] < 0.5,
        "dominance_context_status": context["dominance_context_status"],
        "funding_oi_context_status": context["funding_oi_context_status"],
        "news_context_status": context["news_context_status"],
        "dominance_block": context.get("dominance_block", False),
        "funding_oi_block": context.get("funding_oi_block", False),
    }, threshold=78)
    components = {
        "trend_structure": trend_score, "liquidity_retest": liquidity_score,
        "volume_proxy": volume_score, "volatility": vol_score,
        "risk_reward": 1.0 if rr_ok else 0.0,
    }
    score_points = quant_score.components
    score = quant_score.total
    gates = {
        "htf_bias": bool(htf),
        "htf_strict_slope_alignment": bool(htf_strict),
        "execution_trend_1h": bool(h1["trend_up"]),
        "range_breakout": bool(breakout),
        "sweep_reclaim": bool(sweep_reclaim),
        "retest_proxy": bool(retest),
        "volatility": bool(volatility_ok),
        "score_threshold_78": bool(score >= 78),
        "risk_reward_verified": bool(structural["verified"]),
        "rr_tp1_at_least_1_5": rr_ok,
        "dominance_context_verified": context["dominance_context_status"] == "VERIFIED",
        "funding_oi_context_verified": context["funding_oi_context_status"] == "VERIFIED",
        "news_context_verified": context["news_context_status"] == "VERIFIED",
    }
    rejection_reasons = list(quant_score.reasons)
    for reason, failed in (
        ("HTF_BIAS_NOT_ALIGNED", not htf),
        ("HTF_EMA50_200_SLOPE_NOT_FULLY_ALIGNED", not htf_strict),
        ("EXECUTION_TREND_1H_NOT_BULLISH", not h1["trend_up"]),
        ("NO_QUALIFIED_EXECUTION_PATTERN", not (breakout or sweep_reclaim or retest)),
        ("ATR_VOLATILITY_OUT_OF_RANGE", not volatility_ok),
    ):
        if failed and reason not in rejection_reasons:
            rejection_reasons.append(reason)
    diagnostic_warnings = list(quant_score.warnings)
    if structural["reason"] and structural["reason"] not in rejection_reasons:
        rejection_reasons.append(structural["reason"])
    return {
        "symbol": symbol, "last_price": m15["close"], "htf_bias": bool(htf),
        "htf_strict_slope_alignment": bool(htf_strict),
        "htf_1d_ema50_slope_up": bool(d1["ema50_slope_up"]),
        "htf_1d_ema200_slope_up": bool(d1["ema200_slope_up"]),
        "htf_4h_ema50_slope_up": bool(h4["ema50_slope_up"]),
        "htf_4h_ema200_slope_up": bool(h4["ema200_slope_up"]),
        "trend_1d": d1["trend_up"], "trend_4h": h4["trend_up"], "trend_1h": h1["trend_up"],
        "rvol_15m": round(m15["rvol"], 2), "atr_pct_15m": round(atr_pct*100, 3),
        "range_breakout": bool(breakout), "sweep_reclaim": bool(sweep_reclaim),
        "execution_pattern_diagnostics": pattern_diagnostics,
        "retest_proxy": bool(retest), "volatility_ok": bool(volatility_ok),
        "confluence_score": int(score), "score_max_available": 100,
        "score_components": components, "score_component_points": score_points,
        "diagnostic_gates": gates, "rejection_reasons": rejection_reasons,
        "diagnostic_warnings": diagnostic_warnings + [
            value for value in (
                context.get("dominance_warning"),
                context.get("funding_oi_warning"),
                context.get("news_context_warning"),
            ) if value
        ],
        "market_context": context,
        "structural_stop": structural["stop"], "structural_tp1": structural["tp1"],
        "risk_reward_tp1": structural["rr_tp1"], "risk_reward_verified": bool(structural["verified"]),
        "execution_trend_1h": bool(h1["trend_up"]),
        "breakout_reference_15m": float(m15["prior_high"]),
        "sweep_reference_15m": float(m15["prior_low"]),
        "last_closed_candle_time_15m": str(frames["15m"].index[-1]),
        "providers": providers,
        "data_provider": "BINANCE" if set(providers.values()) == {"BINANCE"} else "MIXED_OR_OKX",
        "diagnostic_only": True, "entry_eligible": bool(quant_score.accepted),
        "entry_block_reason": None if quant_score.accepted else ";".join(rejection_reasons),
    }


def scan_universe(limit=50, include_report=False):
    started = time.monotonic()
    limit = max(1, min(int(limit), 100))
    # Scan beyond the requested target so recently listed or provider-unsupported
    # pairs do not reduce the number of data-complete symbols in the final set.
    pool_size = min(100, max(limit, limit + max(10, limit // 2)))
    symbols = top_usdt_symbols(pool_size)
    results = []
    # One market-wide context snapshot per scan, not one external context
    # lookup per symbol. Context is cached and shared read-only across workers.
    shared_context = market_context()
    failures = Counter()
    failure_details = []
    failure_timeframes = Counter()
    attempted = 0
    provider_outage_failures = 0
    provider_outage_suspected = False
    provider_outage_detected = False
    next_index = 0
    pending = {}

    def submit_next(pool):
        nonlocal next_index
        while (next_index < len(symbols)
               and len(results) + len(pending) < limit
               and len(pending) < MAX_SCAN_WORKERS):
            symbol = symbols[next_index]
            next_index += 1
            pending[pool.submit(analyze_symbol, symbol, shared_context)] = symbol

    with ThreadPoolExecutor(max_workers=MAX_SCAN_WORKERS) as pool:
        submit_next(pool)
        while pending and len(results) < limit and not provider_outage_detected:
            done, _ = wait(tuple(pending), return_when=FIRST_COMPLETED)
            for future in done:
                symbol = pending.pop(future)
                attempted += 1
                try:
                    row = future.result()
                    if len(results) < limit:
                        results.append(row)
                except Exception as exc:
                    reason = str(exc).splitlines()[0][:160] or type(exc).__name__
                    failures[f"{type(exc).__name__}: {reason}"] += 1
                    failure_details.append({"symbol": symbol, "error_type": type(exc).__name__, "reason": reason})
                    if reason.startswith("TIMEFRAME_DATA_FAILURE["):
                        timeframe = reason.split("[", 1)[1].split("]", 1)[0]
                        failure_timeframes[timeframe] += 1
                    if "All market-data providers failed;" in reason:
                        provider_outage_failures += 1
                        provider_outage_suspected = True
                        if provider_outage_failures >= PROVIDER_OUTAGE_FAILURE_THRESHOLD:
                            provider_outage_detected = True
                            log.error(
                                "provider outage detected after %s independent symbol failures; "
                                "stopping scan backfill to avoid repeated provider requests",
                                provider_outage_failures,
                            )
                    log.warning("scan failed %s: %s", symbol, reason)
            if len(results) < limit and not provider_outage_suspected:
                submit_next(pool)

        # The executor waits for already-running requests. Record their outcomes
        # too, but never return more than the requested number of symbols.
        remaining = list(pending.items())
    for future, symbol in remaining:
        if future.cancelled():
            continue
        attempted += 1
        try:
            row = future.result()
            if len(results) < limit:
                results.append(row)
        except Exception as exc:
            reason = str(exc).splitlines()[0][:160] or type(exc).__name__
            failures[f"{type(exc).__name__}: {reason}"] += 1
            failure_details.append({"symbol": symbol, "error_type": type(exc).__name__, "reason": reason})
            if reason.startswith("TIMEFRAME_DATA_FAILURE["):
                timeframe = reason.split("[", 1)[1].split("]", 1)[0]
                failure_timeframes[timeframe] += 1
            log.warning("scan failed %s: %s", symbol, reason)

    results.sort(key=lambda r: (r["confluence_score"], r["rvol_15m"]), reverse=True)
    symbol_sources = Counter()
    timeframe_sources = {tf: Counter() for tf in FRAMES}
    for row in results[:limit]:
        symbol_sources[row.get("data_provider", "UNKNOWN")] += 1
        providers = row.get("providers") or {}
        for tf in FRAMES:
            timeframe_sources[tf][providers.get(tf, "UNKNOWN")] += 1

    provider_summary = {
        "symbol_sources": dict(sorted(symbol_sources.items())),
        "timeframe_sources": {
            tf: dict(sorted(counts.items())) for tf, counts in timeframe_sources.items()
        },
        "symbols_with_provider_metadata": sum(
            1 for row in results[:limit] if isinstance(row.get("providers"), dict)
        ),
    }
    report = {
        "results": results[:limit],
        "provider_summary": provider_summary,
        "requested_symbols": limit,
        "candidate_pool_size": len(symbols),
        "attempted_symbols": attempted,
        "successful_symbols": len(results[:limit]),
        "failed_symbols": sum(failures.values()),
        "unscanned_symbols": max(0, len(symbols) - attempted),
        "universe_exhausted": len(results) < limit and attempted >= len(symbols),
        "provider_outage_detected": provider_outage_detected,
        "provider_outage_suspected": provider_outage_suspected,
        "failure_reasons": dict(failures),
        "failure_details": failure_details[:100],
        "failure_timeframes": dict(sorted(failure_timeframes.items())),
        "duration_seconds": round(time.monotonic() - started, 2),
        "workers": MAX_SCAN_WORKERS,
    }
    return report if include_report else report["results"]
