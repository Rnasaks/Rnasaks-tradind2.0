"""Multi-timeframe Binance Spot scanner. Diagnostics only; never generates orders."""
import logging
import math
import pandas as pd
from app.market import top_usdt_symbols, fetch_ohlcv

log = logging.getLogger(__name__)
FRAMES = ("1d", "4h", "1h", "15m")


def _frame_metrics(df):
    close = df["Close"]
    high = df["High"]
    low = df["Low"]
    volume = df["Volume"]
    ema50 = close.ewm(span=50, adjust=False).mean()
    ema200 = close.ewm(span=200, adjust=False).mean()
    previous_close = close.shift(1)
    true_range = pd.concat([
        high - low,
        (high - previous_close).abs(),
        (low - previous_close).abs(),
    ], axis=1).max(axis=1)
    atr = true_range.ewm(alpha=1/14, adjust=False).mean().iloc[-1]
    atr_pct = float(atr / close.iloc[-1]) if close.iloc[-1] else 0.0
    avg_volume = float(volume.rolling(20).mean().iloc[-1])
    rvol = float(volume.iloc[-1] / avg_volume) if avg_volume > 0 else 0.0
    return {
        "close": float(close.iloc[-1]),
        "ema50": float(ema50.iloc[-1]),
        "ema200": float(ema200.iloc[-1]),
        "trend_up": bool(ema50.iloc[-1] > ema200.iloc[-1] and close.iloc[-1] > ema50.iloc[-1]),
        "atr_pct": atr_pct,
        "rvol": rvol,
        "prior_high": float(high.iloc[-21:-1].max()),
        "prior_low": float(low.iloc[-21:-1].min()),
        "ema50_slope_up": bool(ema50.iloc[-1] > ema50.iloc[-4]),
    }


def analyze_symbol(symbol):
    frames = {tf: fetch_ohlcv(symbol, tf, 260, closed_only=True) for tf in FRAMES}
    metrics = {tf: _frame_metrics(df) for tf, df in frames.items()}
    d1, h4, h1, m15 = (metrics[tf] for tf in FRAMES)
    htf_aligned = d1["trend_up"] and h4["trend_up"] and d1["ema50_slope_up"] and h4["ema50_slope_up"]
    breakout = m15["close"] > h1["prior_high"] and m15["rvol"] >= 1.5
    retest = m15["close"] > h1["prior_high"] and m15["close"] > m15["ema50"] and m15["rvol"] >= 1.0
    atr_pct = m15["atr_pct"]
    volatility_ok = 0.002 <= atr_pct <= 0.04
    liquidity_ok = m15["rvol"] >= 0.8
    score = 0
    score += 30 if htf_aligned else 0
    score += 25 if breakout else (15 if retest else 0)
    score += min(15, max(0, round((m15["rvol"] - 0.8) * 8)))
    score += 10 if volatility_ok else 0
    score += 20 if h1["close"] > h1["ema50"] and h1["ema50"] > h1["ema200"] else 0
    return {
        "symbol": symbol,
        "last_price": m15["close"],
        "htf_bias": bool(htf_aligned),
        "trend_1d": d1["trend_up"],
        "trend_4h": h4["trend_up"],
        "trend_1h": h1["trend_up"],
        "rvol_15m": round(m15["rvol"], 2),
        "atr_pct_15m": round(atr_pct * 100, 3),
        "range_breakout": bool(breakout),
        "retest_proxy": bool(retest),
        "volatility_ok": bool(volatility_ok),
        "liquidity_proxy_ok": bool(liquidity_ok),
        "confluence_score": int(score),
        "diagnostic_only": True,
    }


def scan_universe(limit=50):
    """Scan the top quote-volume eligible USDT Spot pairs; return diagnostics only."""
    results = []
    for symbol in top_usdt_symbols(limit):
        try:
            results.append(analyze_symbol(symbol))
        except Exception as exc:
            log.warning("scan failed %s: %s", symbol, exc)
    return sorted(results, key=lambda row: (row["confluence_score"], row["rvol_15m"]), reverse=True)


if __name__ == "__main__":
    import json
    print(json.dumps(scan_universe(), indent=2))
