"""Secondary public derivatives sentiment context; never used as Spot execution data."""
from app.dual_market import _okx, normalize_symbol

def funding_oi_context(symbol:str)->dict:
    base=normalize_symbol(symbol)[:-4]
    inst=base+"-USDT-SWAP"
    try:
        funding=_okx("public/funding-rate",{"instId":inst})
        oi=_okx("public/open-interest",{"instId":inst,"instType":"SWAP"})
        if not funding or not oi: raise ValueError("empty derivatives context")
        rate=float(funding[0].get("fundingRate") or 0)
        open_interest=float(oi[0].get("oi") or 0)
        # Extreme positive/negative funding is a crowding warning, not a directional signal.
        blocked=abs(rate)>=0.0005
        return {"funding_oi_context_status":"VERIFIED","funding_rate":rate,
                "open_interest_contracts":open_interest,"funding_oi_block":blocked,
                "funding_oi_warning":"EXTREME_FUNDING" if blocked else None,
                "context_provider":"OKX_PUBLIC_SWAP"}
    except Exception as exc:
        return {"funding_oi_context_status":"UNVERIFIED","funding_oi_block":False,
                "funding_oi_warning":"UNAVAILABLE:"+type(exc).__name__,
                "context_provider":"UNVERIFIED"}
