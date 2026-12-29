import ccxt, pandas as pd

def binance_public():
    return ccxt.binance({"enableRateLimit": True, "options":{"defaultType":"spot"}})

def fetch_ohlcv(symbol="BTC/USDT", timeframe="1h", limit=300):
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
