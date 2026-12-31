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

# Serialize state updates globally, but pace each provider independently.
# OKX candle endpoints allow 40 req/2s (latest) and 20 req/2s (history).
# 150ms spacing stays below the stricter history limit while reserving headroom.
_LOCK=threading.Lock()
_HOST_LOCKS={}
_HOST_LAST={}
_HOST_GAP_SECONDS={"www.okx.com":0.15}
_DEFAULT_HOST_GAP_SECONDS=0.12
_COOLDOWN={}
_PROVIDER_COOLDOWN={}
_BINANCE_CURSOR=0
_BINANCE_CURSOR_LOCK=threading.Lock()
# All Binance mirrors share the same outbound IP on many hosted platforms.
# Pace requests provider-wide, not independently per hostname.
_BINANCE_REQUEST_LOCK=threading.Lock()
_BINANCE_LAST_REQUEST=0.0
_BINANCE_GLOBAL_GAP_SECONDS=0.25
_CACHE={}
_SYMBOLS=None


def _get(url,params=None):
    host=url.split("/")[2]
    with _LOCK:
        host_lock=_HOST_LOCKS.setdefault(host,threading.Lock())
    with host_lock:
        now=time.monotonic()
        with _LOCK:
            cooldown=_COOLDOWN.get(host,0.0)
        if cooldown>now:
            remaining=max(1,int(cooldown-now))
            raise RuntimeError(f"{host} cooldown active; retry in {remaining}s")
        gap=_HOST_GAP_SECONDS.get(host,_DEFAULT_HOST_GAP_SECONDS)
        wait=gap-(now-_HOST_LAST.get(host,0.0))
        if wait>0:
            time.sleep(wait)
        with _LOCK:
            _HOST_LAST[host]=time.monotonic()
        response=SESSION.get(url,params=params or {},timeout=(5,15))
        if response.status_code in (418,429):
            try:
                retry_after=float(response.headers.get("Retry-After","60"))
                delay=max(30,min(900,retry_after))
            except (TypeError,ValueError):
                delay=60
            detail=""
            if "binance" in host:
                try:
                    payload=response.json()
                    detail=str(payload.get("msg") or payload.get("message") or "")
                    # Binance 418/-1003 can include an absolute ban-until
                    # timestamp. Respect it instead of retrying every mirror.
                    import re
                    match=re.search(r"banned until (\d{13})",detail,re.I)
                    if match:
                        remaining=(int(match.group(1))-int(time.time()*1000))/1000
                        if remaining>0:
                            delay=max(delay,min(86400,remaining))
                except Exception:
                    detail=""
            with _LOCK:
                until=time.monotonic()+delay
                _COOLDOWN[host]=until
                if "binance" in host:
                    _PROVIDER_COOLDOWN["BINANCE"]=until
            suffix=f"; detail={detail[:180]}" if detail else ""
            raise RuntimeError(f"{host} HTTP {response.status_code}; cooldown {int(delay)}s (Retry-After/ban window respected){suffix}")
        if response.status_code>=500:
            with _LOCK:
                _COOLDOWN[host]=time.monotonic()+15
        response.raise_for_status()
        return response.json()


def _binance(path,params=None):
    """Use a provider-wide circuit breaker and pace all mirrors as one IP."""
    global _BINANCE_CURSOR, _BINANCE_LAST_REQUEST
    with _BINANCE_REQUEST_LOCK:
        with _LOCK:
            until=_PROVIDER_COOLDOWN.get("BINANCE",0.0)
        if until>time.monotonic():
            remaining=max(1,int(until-time.monotonic()))
            raise RuntimeError(f"Binance provider circuit open; retry in {remaining}s")
        with _BINANCE_CURSOR_LOCK:
            start=_BINANCE_CURSOR
            _BINANCE_CURSOR=(_BINANCE_CURSOR+1)%len(BINANCE)
        hosts=BINANCE[start:]+BINANCE[:start]
        errors=[]
        for base in hosts:
            wait=_BINANCE_GLOBAL_GAP_SECONDS-(time.monotonic()-_BINANCE_LAST_REQUEST)
            if wait>0:
                time.sleep(wait)
            _BINANCE_LAST_REQUEST=time.monotonic()
            try:
                return _get(base+"/"+path,params)
            except Exception as e:
                errors.append(f"{base.split('/')[2]}:{type(e).__name__}:{str(e)[:90]}")
                # A 418/429 on one Binance hostname is an IP/provider ban,
                # not a host-local failure. Never retry the other mirrors.
                with _LOCK:
                    provider_until=_PROVIDER_COOLDOWN.get("BINANCE",0.0)
                if provider_until>time.monotonic():
                    break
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
    if cached and time.monotonic()-cached[0]<90: return cached[1].copy(),cached[2]
    okx_candle_diagnostics={}
    try:
        rows=_binance("klines",{"symbol":symbol,"interval":timeframe,"limit":limit}); provider="BINANCE"
    except Exception as primary_error:
        try:
            inst_id=symbol[:-4]+"-USDT"
            # OKX latest candles accepts at most 300 rows per request. Keep
            # the request within that documented cap even when callers ask
            # for a larger history window; older bars are fetched separately.
            latest_limit=min(limit,300)
            rows=_okx("market/candles",{"instId":inst_id,"bar":OKX_BAR[timeframe],"limit":str(latest_limit)})
            provider="OKX"
            latest_raw_count=len(rows)
            if closed_only:
                now=int(time.time()*1000); dur=TF_SECONDS[timeframe]*1000
                rows=[r for r in rows if int(r[0])+dur<=now and (len(r)<9 or str(r[8])=="1")]
            # The latest-candles endpoint can return fewer rows for older or
            # newly migrated instruments. Backfill older closed bars through
            # OKX's history-candles cursor before deciding data is insufficient.
            latest_closed_count=len(rows)
            history_pages=0
            history_added=0
            history_last_page_raw=0
            history_last_page_older=0
            history_last_page_min_ts=None
            history_last_page_max_ts=None
            history_stop_reason="not_needed"
            if len(rows)<max(205,limit):
                history_rows=list(rows)
                seen={int(r[0]) for r in history_rows}
                cursor=min(seen) if seen else None
                history_stop_reason="page_limit_reached"
                # OKX "after" is exclusive and returns candles strictly older
                # than the supplied timestamp. Never append non-older rows.
                for _ in range(8):
                    if len(history_rows)>=max(205,limit):
                        history_stop_reason="target_reached"
                        break
                    if cursor is None:
                        history_stop_reason="no_cursor"
                        break
                    page=_okx("market/history-candles",{
                        "instId":inst_id,"bar":OKX_BAR[timeframe],
                        "after":str(cursor),"limit":"100",
                    })
                    history_pages+=1
                    page_timestamps=[int(r[0]) for r in page]
                    older_timestamps=[ts for ts in page_timestamps if ts<cursor]
                    history_last_page_raw=len(page)
                    history_last_page_older=len(older_timestamps)
                    history_last_page_min_ts=min(page_timestamps) if page_timestamps else None
                    history_last_page_max_ts=max(page_timestamps) if page_timestamps else None
                    if not page:
                        history_stop_reason="empty_history_page"
                        break
                    if not older_timestamps:
                        history_stop_reason="page_has_no_older_timestamps"
                        break
                    added=[r for r in page if int(r[0])<cursor and int(r[0]) not in seen]
                    for row in added:
                        ts=int(row[0])
                        seen.add(ts)
                        if not closed_only or (ts+TF_SECONDS[timeframe]*1000<=now and (len(row)<9 or str(row[8])=="1")):
                            history_rows.append(row)
                            history_added+=1
                    next_cursor=min(older_timestamps)
                    if not added:
                        history_stop_reason="page_contains_no_new_unique_rows"
                        break
                    if next_cursor>=cursor:
                        history_stop_reason="cursor_did_not_move_backwards"
                        break
                    cursor=next_cursor
                else:
                    history_stop_reason="page_limit_reached"
                rows=history_rows
            okx_candle_diagnostics={
                "latest_raw":latest_raw_count,
                "latest_closed":latest_closed_count,
                "history_pages":history_pages,
                "history_last_page_raw":history_last_page_raw,
                "history_last_page_older":history_last_page_older,
                "history_last_page_min_ts":history_last_page_min_ts,
                "history_last_page_max_ts":history_last_page_max_ts,
                "history_added_closed":history_added,
                "history_stop_reason":history_stop_reason,
                "final_unique":len({int(r[0]) for r in rows}),
            }
        except Exception as fallback_error:
            # Preserve both provider failures. Previously the OKX cooldown error
            # hid the original Binance mirror failures, making incidents hard
            # to diagnose from scan reports and Render logs.
            raise RuntimeError(
                "All market-data providers failed; "
                f"Binance={type(primary_error).__name__}: {str(primary_error)[:480]}; "
                f"OKX={type(fallback_error).__name__}: {str(fallback_error)[:480]}"
            ) from fallback_error
    if closed_only and provider=="BINANCE":
        now=int(time.time()*1000); dur=TF_SECONDS[timeframe]*1000
        rows=[r for r in rows if int(r[0])+dur<=now]
    if len(rows)<205:
        detail=""
        if provider=="OKX" and okx_candle_diagnostics:
            detail=" ("+", ".join(f"{key}={value}" for key,value in okx_candle_diagnostics.items())+")"
        raise ValueError(f"Insufficient closed candles from {provider}: {len(rows)}{detail}")
    # Keep one row per candle timestamp and sort before frame construction.
    unique_rows={int(row[0]):row for row in rows}
    rows=[unique_rows[ts] for ts in sorted(unique_rows)]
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
