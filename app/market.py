import time
import ccxt
import pandas as pd

TIMEFRAME_SECONDS = {"15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
STABLE_BASES = {"USDC", "FDUSD", "TUSD", "USDP", "DAI", "USDE", "PYUSD", "EUR", "TRY", "BRL"}
LEVERAGED_SUFFIXES = ("UP", "DOWN", "BULL", "BEAR")


def binance_public():
    return ccxt.binance({"enableRateLimit": True, "options": {"defaultType": "spot"}})


def normalize_symbol(symbol):
    if "/" in symbol:
        return symbol
    if symbol.endswith("USDT"):
        return symbol[:-4] + "/USDT"
    raise ValueError("Only USDT-quoted Spot symbols are supported")


def fetch_ohlcv(symbol="BTC/USDT", timeframe="1h", limit=300, closed_only=True):
    if timeframe not in TIMEFRAME_SECONDS:
        raise ValueError("Unsupported timeframe")
    ex = binance_public()
    rows = ex.fetch_ohlcv(normalize_symbol(symbol), timeframe=timeframe, limit=limit)
    if closed_only:
        now_ms = int(time.time() * 1000)
        duration_ms = TIMEFRAME_SECONDS[timeframe] * 1000
        rows = [row for row in rows if int(row[0]) + duration_ms <= now_ms]
    if len(rows) < 2:
        raise ValueError(f"Insufficient closed {timeframe} candles")
    df = pd.DataFrame(rows, columns=["timestamp", "Open", "High", "Low", "Close", "Volume"])
    df["Date"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    return df.set_index("Date").drop(columns=["timestamp"])


def _eligible_market(symbol, market):
    base = str(market.get("base") or symbol.split("/")[0]).upper()
    return (
        market.get("spot") is True
        and market.get("quote") == "USDT"
        and market.get("active") is not False
        and base not in STABLE_BASES
        and not base.endswith(LEVERAGED_SUFFIXES)
        and not any(tag in base for tag in ("2L", "2S", "3L", "3S", "5L", "5S"))
    )


def top_usdt_symbols(limit=50):
    ex = binance_public()
    markets = ex.load_markets()
    tickers = ex.fetch_tickers()
    candidates = []
    for symbol, market in markets.items():
        if not _eligible_market(symbol, market) or symbol not in tickers:
            continue
        qv = tickers[symbol].get("quoteVolume") or 0
        try:
            qv = float(qv)
        except (TypeError, ValueError):
            continue
        if qv > 0:
            candidates.append((symbol, qv))
    return [s for s, _ in sorted(candidates, key=lambda item: item[1], reverse=True)[:max(1, int(limit))]]


def crosscheck_tv_close(ticker, timeframe, candle_close_time, tv_close, tolerance=0.0015):
    """Fail-closed Binance Spot public OHLCV cross-check against the TV confirmed close."""
    if timeframe not in {"15", "60"}:
        raise ValueError("Only 15m and 1h execution timeframes are supported")
    symbol = ticker
    if "/" not in symbol:
        if not symbol.endswith("USDT"):
            raise ValueError("Only USDT-quoted Spot symbols are supported")
        symbol = symbol[:-4] + "/USDT"
    tf = "15m" if timeframe == "15" else "1h"
    rows = binance_public().fetch_ohlcv(symbol, timeframe=tf, limit=4)
    duration = TIMEFRAME_SECONDS[tf]
    matches = [r for r in rows if abs((int(r[0] / 1000) + duration) - int(candle_close_time)) <= 90]
    if not matches:
        raise ValueError("No matching closed Binance candle; reject webhook")
    exchange_close = float(matches[-1][4])
    if abs(exchange_close - float(tv_close)) / exchange_close > tolerance:
        raise ValueError("TradingView close differs from Binance public OHLCV")
    return {"symbol": symbol, "exchange_close": exchange_close, "verified": True}
