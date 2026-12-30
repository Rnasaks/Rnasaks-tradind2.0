"""Public Spot data: Binance primary, OKX fallback for scans only.
TradingView Binance webhook verification deliberately remains Binance-only.
"""
import threading, time
import pandas as pd
import requests

TF_SECONDS={"15m":900,"1h":3600,"4h":14400,"1d":86400}
OKX_BAR={"15m":"15m","1h":"1H","4h":"4H","1d":"1D"}
BINANCE=("https://api.binance.com/api/v3","https://api1.binance.com/api/v3","https://api2.binance.com/api/v3","https://data-api.binance.vision/api/v3")
OKX="https://www.okx.com/api/v5"
SESSION=requests.Session(); SESSION.headers.update({"User-Agent":"RNASAKS-Spot-Intelligence/2.0","Accept":"application/json"})
_LOCK=threading.Lock(); _HOST_LOCKS={}; _HOST_LAST={}; _HOST_GAP_SECONDS={"www.okx.com":0.5}; _COOLDOWN={}; _CACHE={}; _SYMBOLS=None

def _get(url,params=None):
    host=url.split("/")[2]
    # Serialize requests per host. Concurrent workers otherwise create bursts
    # against OKX and can turn one HTTP 429 into a scan-wide cooldown cascade.
    with _LOCK:
        host_lock=_HOST_LOCKS.setdefault(host,threading.Lock())
    with host_lock:
        cooldown=_COOLDOWN.get(host,0)
        if cooldown>time.monotonic():
            raise RuntimeError(host+" cooldown")
        gap=_HOST_GAP_SECONDS.get(host,0.15)
        wait=gap-(time.monotonic()-_HOST_LAST.get(host,0.0))
        if wait>0:
            time.sleep(wait)
        _HOST_LAST[host]=time.monotonic()
        r=SESSION.get(url,params=params or {},timeout=(5,15))
        if r.status_code in (418,429):
            try: delay=max(30,min(900,float(r.headers.get("Retry-After","60"))))
            except (TypeError,ValueError): delay=60
            _COOLDOWN[host]=time.monotonic()+delay
            raise RuntimeError(f"{host} HTTP {r.status_code}; cooldown {int(delay)}s")
        if r.status_code>=500:
            _COOLDOWN[host]=time.monotonic()+15
        r.raise_for_status()
        return r.json()

def _binance(path,params=None):
    errors=[]
    for base in BINANCE:
        try: return _get(base+"/"+path,params)
        except Exception as e: errors.append(f"{base.split('/')[2]}:{type(e).__name__}:{str(e)[:90]}")
    raise RuntimeError("Binance unavailable ("+", ".join(errors)+")")

def _okx(path,params=None):
    data=_get(OKX+"/"+path,params)
    if data.get("code")!="0": raise RuntimeError("OKX API error "+str(data.get("code")))
    return data.get("data",[])

def normalize_symbol(symbol):
    s=symbol.upper().replace("/","").replace("-","")
    if not s.endswith("USDT"): raise ValueError("Only USDT Spot symbols supported")
    return s

def _frame(rows):
    df=pd.DataFrame([[int(r[0]),float(r[1]),float(r[2]),float(r[3]),float(r[4]),float(r[5])] for r in rows],
        columns=["timestamp","Open","High","Low","Close","Volume"])
    df["Date"]=pd.to_datetime(df.timestamp,unit="ms",utc=True)
    return df.set_index("Date").drop(columns=["timestamp"]).sort_index()

def fetch_ohlcv_with_provider(symbol="BTCUSDT",timeframe="1h",limit=300,closed_only=True):
    if timeframe not in TF_SECONDS: raise ValueError("Unsupported timeframe")
    symbol=normalize_symbol(symbol); limit=min(1000,max(2,int(limit)))
    key=(symbol,timeframe,limit,bool(closed_only)); cached=_CACHE.get(key)
    if cached and time.monotonic()-cached[0]<45: return cached[1].copy(),cached[2]
    try:
        rows=_binance("klines",{"symbol":symbol,"interval":timeframe,"limit":limit}); provider="BINANCE"
    except Exception as primary_error:
        rows=_okx("market/candles",{"instId":symbol[:-4]+"-USDT","bar":OKX_BAR[timeframe],"limit":str(limit)})
        provider="OKX"
    if closed_only:
        now=int(time.time()*1000); dur=TF_SECONDS[timeframe]*1000
        rows=[r for r in rows if int(r[0])+dur<=now and (provider!="OKX" or len(r)<9 or str(r[8])=="1")]
    if len(rows)<205: raise ValueError(f"Insufficient closed candles from {provider}: {len(rows)}")
    frame=_frame(rows); _CACHE[key]=(time.monotonic(),frame.copy(),provider)
    if len(_CACHE)>500:
        for old in sorted(_CACHE,key=lambda k:_CACHE[k][0])[:100]: _CACHE.pop(old,None)
    return frame,provider

def fetch_ohlcv(symbol="BTCUSDT",timeframe="1h",limit=300,closed_only=True):
    return fetch_ohlcv_with_provider(symbol,timeframe,limit,closed_only)[0]

def _eligible(base,quote,status,spot=True):
    base=base.upper()
    return status in {"TRADING","live"} and quote.upper()=="USDT" and spot and base not in {"USDC","FDUSD","TUSD","USDP","DAI","USDE","PYUSD","EUR","TRY","BRL"} and not base.endswith(("UP","DOWN","BULL","BEAR")) and not any(x in base for x in ("2L","2S","3L","3S","5L","5S"))

def top_usdt_symbols(limit=50):
    global _SYMBOLS
    limit=max(1,min(int(limit),100))
    if _SYMBOLS and time.monotonic()-_SYMBOLS[0]<120: return _SYMBOLS[1][:limit]
    try:
        info=_binance("exchangeInfo").get("symbols",[]); ticks=_binance("ticker/24hr")
        volumes={r["symbol"]:float(r.get("quoteVolume") or 0) for r in ticks if r.get("symbol")}
        candidates=[(r["symbol"],volumes.get(r["symbol"],0)) for r in info if r.get("symbol") and _eligible(r.get("baseAsset",""),r.get("quoteAsset",""),r.get("status",""),r.get("isSpotTradingAllowed") is True)]
    except Exception:
        info=_okx("public/instruments",{"instType":"SPOT"}); ticks=_okx("market/tickers",{"instType":"SPOT"})
        volumes={r["instId"]:float(r.get("volCcy24h") or 0) for r in ticks}
        candidates=[(r["instId"].replace("-",""),volumes.get(r["instId"],0)) for r in info if r.get("instId","").endswith("-USDT") and _eligible(r["instId"][:-5],"USDT",r.get("state",""))]
    symbols=[s for s,v in sorted(candidates,key=lambda x:x[1],reverse=True) if v>0][:limit]
    if not symbols: raise RuntimeError("No eligible USDT Spot pairs from Binance or OKX")
    _SYMBOLS=(time.monotonic(),symbols); return symbols
