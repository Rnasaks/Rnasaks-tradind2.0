import pandas as pd

from app.market import _eligible_market
from app.scanner import _frame_metrics


def test_market_universe_excludes_stable_and_leveraged_tokens():
    assert _eligible_market("BTC/USDT", {"spot": True, "quote": "USDT", "base": "BTC", "active": True})
    assert not _eligible_market("USDC/USDT", {"spot": True, "quote": "USDT", "base": "USDC", "active": True})
    assert not _eligible_market("BTCUP/USDT", {"spot": True, "quote": "USDT", "base": "BTCUP", "active": True})
    assert not _eligible_market("BTC/USDT", {"spot": False, "quote": "USDT", "base": "BTC", "active": True})


def test_frame_metrics_uses_only_closed_frame_input():
    n = 260
    close = [100 + i * 0.5 for i in range(n)]
    frame = pd.DataFrame({
        "Close": close,
        "High": [x + 1 for x in close],
        "Low": [x - 1 for x in close],
        "Volume": [1000.0] * (n - 1) + [2000.0],
    })
    metrics = _frame_metrics(frame)
    assert metrics["close"] == close[-1]
    assert metrics["ema50"] > metrics["ema200"]
    assert metrics["trend_up"] is True
    assert round(metrics["rvol"], 2) == 1.9
    assert metrics["atr_pct"] > 0
