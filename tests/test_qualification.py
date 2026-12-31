import pandas as pd

from app.qualification import structural_risk_reward


def test_structural_levels_use_confirmed_pivots_and_calculate_rr():
    n = 60
    high = [101.0] * n
    low = [99.0] * n
    high[30] = 110.0
    high[29] = high[31] = 105.0
    low[45] = 95.0
    low[44] = low[46] = 97.0
    frame = pd.DataFrame({"High": high, "Low": low})
    result = structural_risk_reward(frame, entry=100.0, atr=2.0)
    assert result["verified"] is True
    assert result["stop"] == 95.0
    assert result["tp1"] == 110.0
    assert result["rr_tp1"] == 2.0


def test_structural_levels_fail_closed_without_overhead_target():
    high = [101.0] * 30
    low = [99.0] * 30
    low[15] = 95.0
    low[14] = low[16] = 97.0
    frame = pd.DataFrame({"High": high, "Low": low})
    result = structural_risk_reward(frame, entry=100.0, atr=2.0)
    assert result["verified"] is False
    assert result["tp1"] is None
    assert result["reason"] == "NO_CONFIRMED_OVERHEAD_TP1"
