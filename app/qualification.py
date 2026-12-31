"""Confirmed swing-level risk/reward qualification for closed-candle Spot research."""
from __future__ import annotations


def structural_risk_reward(
    frame,
    entry: float,
    atr: float,
    lookback: int = 120,
    left: int = 2,
    right: int = 2,
    min_stop_atr: float = 0.25,
    max_stop_atr: float = 3.0,
) -> dict:
    """Use confirmed 2-sided pivots only; never invent a target when none is present."""
    result = {
        "verified": False, "stop": None, "tp1": None, "rr_tp1": 0.0,
        "reason": "STRUCTURAL_LEVELS_UNAVAILABLE",
    }
    if entry <= 0 or atr <= 0 or len(frame) < left + right + 5:
        return result

    data = frame.tail(max(lookback, left + right + 5))
    lows = [float(x) for x in data["Low"].tolist()]
    highs = [float(x) for x in data["High"].tolist()]
    swing_lows, swing_highs = [], []
    for i in range(left, len(data) - right):
        low_window = lows[i-left:i+right+1]
        high_window = highs[i-left:i+right+1]
        if lows[i] == min(low_window) and lows[i] < min(low_window[:left] + low_window[left+1:]):
            swing_lows.append((i, lows[i]))
        if highs[i] == max(high_window) and highs[i] > max(high_window[:left] + high_window[left+1:]):
            swing_highs.append((i, highs[i]))

    valid_stops = [
        (i, price) for i, price in swing_lows
        if price < entry
        and min_stop_atr <= (entry - price) / atr <= max_stop_atr
    ]
    valid_targets = [(i, price) for i, price in swing_highs if price > entry]
    if not valid_stops:
        result["reason"] = "NO_CONFIRMED_STRUCTURAL_STOP"
        return result
    if not valid_targets:
        result["reason"] = "NO_CONFIRMED_OVERHEAD_TP1"
        return result

    stop = max(valid_stops, key=lambda item: item[0])[1]
    target = min(valid_targets, key=lambda item: item[1])[1]
    risk = entry - stop
    reward = target - entry
    rr = reward / risk if risk > 0 else 0.0
    return {
        "verified": True, "stop": stop, "tp1": target,
        "rr_tp1": round(rr, 4),
        "reason": "RR_TP1_BELOW_1_5" if rr < 1.5 else None,
    }
