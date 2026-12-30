"""Multi-timeframe Spot scanner; closed candles only; no orders."""
import logging
import pandas as pd
from app.dual_market import top_usdt_symbols, fetch_ohlcv_with_provider

log=logging.getLogger(__name__)
FRAMES=("1d","4h","1h","15m")

def _frame_metrics(df):
    if len(df)<205: raise ValueError("At least 205 closed candles required")
    close,high,low,volume=df["Close"],df["High"],df["Low"],df["Volume"]
    ema50=close.ewm(span=50,adjust=False).mean(); ema200=close.ewm(span=200,adjust=False).mean()
    prev=close.shift(1)
    tr=pd.concat([high-low,(high-prev).abs(),(low-prev).abs()],axis=1).max(axis=1)
    atr=float(tr.ewm(alpha=1/14,adjust=False).mean().iloc[-1])
    avg=float(volume.rolling(20).mean().iloc[-1])
    rvol=float(volume.iloc[-1]/avg) if avg>0 else 0.0
    prior_high=float(high.iloc[-21:-1].max()); prior_low=float(low.iloc[-21:-1].min())
    ema_slope=bool(ema50.iloc[-1]>ema50.iloc[-4])
    return {"close":float(close.iloc[-1]),"ema50":float(ema50.iloc[-1]),"ema200":float(ema200.iloc[-1]),
      "trend_up":bool(ema50.iloc[-1]>ema200.iloc[-1] and close.iloc[-1]>ema50.iloc[-1]),
      "ema50_slope_up":ema_slope,"atr":atr,"atr_pct":atr/float(close.iloc[-1]),
      "rvol":rvol,"prior_high":prior_high,"prior_low":prior_low}

def analyze_symbol(symbol):
    frames={}; providers={}
    for tf in FRAMES:
        frames[tf],providers[tf]=fetch_ohlcv_with_provider(symbol,tf,260,True)
    m={tf:_frame_metrics(frames[tf]) for tf in FRAMES}
    d1,h4,h1,m15=(m[tf] for tf in FRAMES)
    htf=d1["trend_up"] and h4["trend_up"] and d1["ema50_slope_up"] and h4["ema50_slope_up"]
    sweep=bool(m15["low"] if "low" in m15 else False)
    # Closed-candle reclaim: prior 20-bar low swept intrabar and candle closed back above it.
    low=m15["prior_low"]
    last=frames["15m"].iloc[-1]
    sweep_reclaim=float(last["Low"])<low and float(last["Close"])>low and float(last["Close"])>float(last["Open"])
    breakout=m15["close"]>h1["prior_high"] and m15["rvol"]>=1.5
    retest=float(last["Low"])<=h1["prior_high"] and m15["close"]>h1["prior_high"] and m15["rvol"]>=1.0
    atr_pct=m15["atr_pct"]; volatility_ok=0.002<=atr_pct<=0.04
    trend_score=1.0 if htf and h1["trend_up"] else 0.0
    liquidity_score=1.0 if sweep_reclaim or retest else .7 if breakout else 0.0
    volume_score=min(1.0,max(0.0,(m15["rvol"]-.8)/1.7))
    vol_score=1.0 if volatility_ok else 0.0
    rr_proxy=(h1["prior_high"]-m15["close"])/(m15["atr"]*1.5) if h1["prior_high"]>m15["close"] else 0.0
    # This scanner has no verified structural target; R:R is deliberately zero until a webhook supplies levels.
    components={"trend_structure":trend_score,"liquidity_retest":liquidity_score,
      "volume_proxy":volume_score,"volatility":vol_score,"risk_reward":0.0}
    score=round(30*trend_score+25*liquidity_score+15*volume_score+10*vol_score)
    return {"symbol":symbol,"last_price":m15["close"],"htf_bias":bool(htf),
      "trend_1d":d1["trend_up"],"trend_4h":h4["trend_up"],"trend_1h":h1["trend_up"],
      "rvol_15m":round(m15["rvol"],2),"atr_pct_15m":round(atr_pct*100,3),
      "range_breakout":bool(breakout),"sweep_reclaim":bool(sweep_reclaim),"retest_proxy":bool(retest),
      "volatility_ok":bool(volatility_ok),"confluence_score":int(score),"score_components":components,
      "providers":providers,"data_provider":"BINANCE" if set(providers.values())=={"BINANCE"} else "MIXED_OR_OKX",
      "diagnostic_only":True,"entry_eligible":False,"entry_block_reason":"R:R and external context require verified webhook data"}

def scan_universe(limit=50):
    results=[]
    for symbol in top_usdt_symbols(limit):
        try: results.append(analyze_symbol(symbol))
        except Exception as exc: log.warning("scan failed %s: %s",symbol,type(exc).__name__)
    return sorted(results,key=lambda r:(r["confluence_score"],r["rvol_15m"]),reverse=True)
