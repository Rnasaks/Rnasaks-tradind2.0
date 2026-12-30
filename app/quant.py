"""Deterministic, auditable 0-100 confluence score (not a probability)."""
from dataclasses import dataclass

WEIGHTS={"trend_structure":30,"liquidity_retest":25,"volume_proxy":15,"volatility":10,"risk_reward":20}
@dataclass
class Score:
    total:int
    components:dict
    accepted:bool
    reasons:list

def score_setup(meta:dict,threshold:int=78)->Score:
    parts={}
    for key,weight in WEIGHTS.items():
        try: value=float(meta.get(key,0))
        except (TypeError,ValueError): value=0.0
        parts[key]=round(max(0.0,min(1.0,value))*weight)
    total=sum(parts.values()); reasons=[]
    if not meta.get("confirmed",False): reasons.append("CANDLE_NOT_CONFIRMED")
    if not meta.get("htf_aligned",False): reasons.append("HTF_BIAS_NOT_ALIGNED")
    try: rr=float(meta.get("rr_tp1",0))
    except (TypeError,ValueError): rr=0
    if rr<1.5: reasons.append("RR_TP1_BELOW_1_5")
    for key,reason in (("overhead_supply","OVERHEAD_SUPPLY"),("illiquid","ILLIQUID_MARKET"),
                       ("news_block","NEWS_RISK_BLOCK"),("dominance_block","DOMINANCE_REGIME_BLOCK"),
                       ("funding_oi_block","FUNDING_OI_EXTREME")):
        if meta.get(key) is True: reasons.append(reason)
    # Unknown external data is explicitly visible; it is not silently treated as safe.
    missing=[name for name in ("dominance_context_status","funding_oi_context_status")
             if meta.get(name,"UNKNOWN")!="VERIFIED"]
    if missing: reasons.append("CONTEXT_UNVERIFIED:"+",".join(missing))\n    if meta.get("news_context_status","UNVERIFIED")!="VERIFIED": reasons.append("NEWS_UNLOCK_CONTEXT_UNVERIFIED")
    if total<threshold: reasons.append("SCORE_BELOW_THRESHOLD")
    return Score(total,parts,not reasons,reasons,warnings)
