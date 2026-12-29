import ccxt, pandas as pd

def binance_public():
    return ccxt.binance({"enableRateLimit": True, "options":{"defaultType":"spot"}})

def normalize_symbol(symbol):
    if "/" in symbol: return symbol
    if symbol.endswith("USDT"): return symbol[:-4]+"/USDT"
    raise ValueError("Only USDT-quoted Spot symbols are supported")

def fetch_ohlcv(symbol="BTC/USDT", timeframe="1h", limit=300):
    symbol=normalize_symbol(symbol)
    ex = binance_public()
    rows = ex.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
    df = pd.DataFrame(rows, columns=["timestamp","Open","High","Low","Close","Volume"])
    df["Date"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    df = df.set_index("Date").drop(columns=["timestamp"])
    return df

def top_usdt_symbols(limit=50):
    ex = binance_public()
    markets = ex.load_markets()
    tickers = ex.fetch_tickers()
    candidates = []
    for symbol, market in markets.items():
        if market.get("spot") and market.get("quote")=="USDT" and market.get("active") and symbol in tickers:
            qv = tickers[symbol].get("quoteVolume") or 0
            candidates.append((symbol,float(qv)))
    return [s for s,_ in sorted(candidates,key=lambda x:x[1],reverse=True)[:limit]]

def crosscheck_tv_close(ticker, timeframe, candle_close_time, tv_close, tolerance=0.0015):
    """Fail-closed Binance Spot public OHLCV cross-check against the TV confirmed close."""
    if timeframe not in {"15","60"}:
        raise ValueError("Only 15m and 1h execution timeframes are supported")
    symbol=ticker
    if "/" not in symbol:
        if not symbol.endswith("USDT"):
            raise ValueError("Only USDT-quoted Spot symbols are supported")
        symbol=symbol[:-4]+"/USDT"
    tf="15m" if timeframe=="15" else "1h"
    rows=binance_public().fetch_ohlcv(symbol,timeframe=tf,limit=4)
    duration=900 if tf=="15m" else 3600
    matches=[r for r in rows if abs((int(r[0]/1000)+duration)-int(candle_close_time))<=90]
    if not matches:
        raise ValueError("No matching closed Binance candle; reject webhook")
    exchange_close=float(matches[-1][4])
    if abs(exchange_close-float(tv_close))/exchange_close > tolerance:
        raise ValueError("TradingView close differs from Binance public OHLCV")
    return {"symbol":symbol,"exchange_close":exchange_close,"verified":True}
