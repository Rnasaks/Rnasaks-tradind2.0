from dataclasses import dataclass

WEIGHTS = {"trend_structure":30, "liquidity_retest":25, "volume_proxy":15, "volatility":10, "risk_reward":20}

@dataclass
class Score:
    total: int
    components: dict
    accepted: bool
    reasons: list

def score_setup(meta: dict, threshold: int = 78) -> Score:
    """Deterministic rule score. Components are bounded [0,1]; no probability semantics."""
    raw = {}
    for key, weight in WEIGHTS.items():
        value = float(meta.get(key, 0))
        raw[key] = max(0.0, min(1.0, value))
    parts = {k: round(v * WEIGHTS[k]) for k,v in raw.items()}
    total = sum(parts.values())
    reasons = []
    if not meta.get("htf_aligned", False): reasons.append("HTF_BIAS_NOT_ALIGNED")
    if not meta.get("confirmed", False): reasons.append("CANDLE_NOT_CONFIRMED")
    if not meta.get("rr_tp1", 0) >= 1.5: reasons.append("RR_TP1_BELOW_1_5")
    if meta.get("overhead_supply", False): reasons.append("OVERHEAD_SUPPLY")
    if meta.get("illiquid", False): reasons.append("ILLIQUID_MARKET")
    if meta.get("news_block", False): reasons.append("NEWS_RISK_BLOCK")
    if total < threshold: reasons.append("SCORE_BELOW_THRESHOLD")
    return Score(total, parts, not reasons, reasons)

def setup_fingerprint(symbol: str, timeframe: str, candle_time: int, event_type: str) -> str:
    import hashlib
    raw = f"{symbol}|{timeframe}|{candle_time}|{event_type}"
    return hashlib.sha256(raw.encode()).hexdigest()
