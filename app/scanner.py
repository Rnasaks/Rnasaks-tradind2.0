import logging
from app.market import top_usdt_symbols, fetch_ohlcv
log=logging.getLogger(__name__)

def scan_universe(limit=50):
    """Public-data discovery only. Emits candidate diagnostics, never orders."""
    results=[]
    for symbol in top_usdt_symbols(limit):
        try:
            frames={tf:fetch_ohlcv(symbol,tf,260) for tf in ("1d","4h","1h","15m")}
            d1,h4,h1,m15=(frames[x] for x in ("1d","4h","1h","15m"))
            bias=(d1.Close.ewm(span=50).mean().iloc[-1] > d1.Close.ewm(span=200).mean().iloc[-1]
                  and h4.Close.ewm(span=50).mean().iloc[-1] > h4.Close.ewm(span=200).mean().iloc[-1])
            vol=m15.Volume.iloc[-1]/max(m15.Volume.rolling(20).mean().iloc[-1],1e-12)
            level=h1.High.iloc[-21:-1].max()
            breakout=m15.Close.iloc[-1] > level and vol >= 1.5
            results.append({"symbol":symbol,"htf_bias":bool(bias),"rvol_15m":round(float(vol),2),
                            "range_breakout":bool(breakout),"last_price":float(m15.Close.iloc[-1])})
        except Exception as exc:
            log.warning("scan failed %s: %s",symbol,exc)
    return results

if __name__=="__main__":
    import json
    print(json.dumps(scan_universe(),indent=2))
