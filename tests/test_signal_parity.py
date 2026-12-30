import pandas as pd

from app.scanner import _execution_patterns, _frame_metrics


def test_wilder_atr_and_atr_regime_metrics_are_exposed():
    n = 260
    close = [100.0 + i * 0.1 for i in range(n)]
    frame = pd.DataFrame({
        "Open": [x - 0.1 for x in close],
        "High": [x + 1.0 for x in close],
        "Low": [x - 1.0 for x in close],
        "Close": close,
        "Volume": [1000.0] * n,
    })
    metrics = _frame_metrics(frame)
    assert abs(metrics["atr"] - 2.0) < 1e-9
    assert metrics["atr_pct_baseline"] > 0
    assert isinstance(metrics["expansion"], bool)
    assert isinstance(metrics["compression"], bool)


def test_execution_patterns_use_same_prior_20_bar_level():
    n = 25
    highs = [105.0] * n
    lows = [100.0] * n
    opens = [103.0] * n
    closes = [104.0] * n
    highs[-1], lows[-1], opens[-1], closes[-1] = 108.0, 103.0, 104.0, 107.0
    frame = pd.DataFrame({
        "Open": opens, "High": highs, "Low": lows,
        "Close": closes, "Volume": [1000.0] * (n - 1) + [2000.0],
    })
    metrics = {
        "prior_high": 105.0,
        "prior_low": 100.0,
        "rvol": 2.0,
        "expansion": True,
    }
    patterns = _execution_patterns(frame, metrics)
    assert patterns["breakout"] is True
    assert patterns["retest"] is False
    assert patterns["sweep_reclaim"] is False


def test_retest_requires_reclaim_and_bullish_close():
    frame = pd.DataFrame({
        "Open": [104.0] * 24 + [104.0],
        "High": [105.0] * 25,
        "Low": [100.0] * 24 + [104.5],
        "Close": [104.5] * 24 + [105.5],
        "Volume": [1000.0] * 25,
    })
    patterns = _execution_patterns(frame, {
        "prior_high": 105.0, "prior_low": 100.0,
        "rvol": 1.1, "expansion": False,
    })
    assert patterns["retest"] is True
    assert patterns["breakout"] is False
