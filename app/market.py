"""Binance Spot public market data with throttling, host failover and short-lived caches."""
import threading
import time

import pandas as pd
import requests

TIMEFRAME_SECONDS = {"15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
STABLE_BASES = {"USDC", "FDUSD", "TUSD", "USDP", "DAI", "USDE", "PYUSD", "EUR", "TRY", "BRL"}
LEVERAGED_SUFFIXES = ("UP", "DOWN", "BULL", "BEAR")

# All endpoints are official Binance public Spot REST API hosts.
BINANCE_DATA_BASES = (
    "https://api.binance.com/api/v3",
    "https://api1.binance.com/api/v3",
    "https://api2.binance.com/api/v3",
    "https://data-api.binance.vision/api/v3",
)
HTTP = requests.Session()
HTTP.headers.update({"User-Agent": "RNASAKS-Advanced-Scanner/1.1"})
HTTP.headers.update({"Accept": "application/json"})

_REQUEST_LOCK = threading.Lock()
_LAST_REQUEST_AT = 0.0
_HOST_COOLDOWN = {}
_CACHE_LOCK = threading.Lock()
_SYMBOL_CACHE = {"at": 0.0, "symbols": []}
_KLINE_CACHE = {}


def _throttle(min_interval=0.12):
    global _LAST_REQUEST_AT
    with _REQUEST_LOCK:
        now = time.monotonic()
        wait = min_interval - (now - _LAST_REQUEST_AT)
        if wait > 0:
            time.sleep(wait)
        _LAST_REQUEST_AT = time.monotonic()


def _cooldown_seconds(response):
    raw = response.headers.get("Retry-After")
    if raw:
        try:
            value = float(raw)
            if value > time.time():
                value -= time.time()
            return max(15.0, min(value, 900.0))
        except (TypeError, ValueError):
            pass
    return 60.0


def _get_binance(path, params=None):
    """Call official public endpoints; rotate hosts on throttling/transient failures."""
    errors = []
    now = time.monotonic()
    for base in BINANCE_DATA_BASES:
        host = base.split("/")[2]
        if _HOST_COOLDOWN.get(host, 0.0) > now:
            continue
        _throttle()
        try:
            response = HTTP.get(f"{base}/{path}", params=params or {}, timeout=(5, 12))
            if response.status_code in (418, 429):
                cooldown = _cooldown_seconds(response)
                _HOST_COOLDOWN[host] = time.monotonic() + cooldown
                errors.append(f"{host}: HTTP {response.status_code} (cooldown {int(cooldown)}s)")
                continue
            if response.status_code >= 500:
                errors.append(f"{host}: HTTP {response.status_code}")
                _HOST_COOLDOWN[host] = time.monotonic() + 10.0
                continue
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            errors.append(f"{host}: {type(exc).__name__}")
            _HOST_COOLDOWN[host] = time.monotonic() + 5.0
    detail = "; ".join(errors) if errors else "all official hosts are temporarily cooling down"
    raise RuntimeError(f"Binance public Spot API unavailable: {detail}")


def normalize_symbol(symbol):
    if "/" in symbol:
        return symbol.replace("/", "")
    if symbol.endswith("USDT"):
        return symbol
    raise ValueError("Only USDT-quoted Spot symbols are supported")


def fetch_ohlcv(symbol="BTC/USDT", timeframe="1h", limit=300, closed_only=True):
    if timeframe not in TIMEFRAME_SECONDS:
        raise ValueError("Unsupported timeframe")
    symbol = normalize_symbol(symbol)
    limit = min(1000, max(2, int(limit)))
    cache_key = (symbol, timeframe, limit, bool(closed_only))
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _KLINE_CACHE.get(cache_key)
        if cached and now - cached[0] < 45.0:
            return cached[1].copy()

    rows = _get_binance("klines", {
        "symbol": symbol, "interval": timeframe, "limit": limit
    })
    if closed_only:
        now_ms = int(time.time() * 1000)
        duration_ms = TIMEFRAME_SECONDS[timeframe] * 1000
        rows = [row for row in rows if int(row[0]) + duration_ms <= now_ms]
    if len(rows) < 205:
        raise ValueError(f"Insufficient closed {timeframe} candles: {len(rows)}")

    df = pd.DataFrame(
        [[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])]
         for r in rows],
        columns=["timestamp", "Open", "High", "Low", "Close", "Volume"],
    )
    df["Date"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    frame = df.set_index("Date").drop(columns=["timestamp"])
    with _CACHE_LOCK:
        _KLINE_CACHE[cache_key] = (time.monotonic(), frame.copy())
        # Bound memory use on the free instance.
        if len(_KLINE_CACHE) > 500:
            oldest = sorted(_KLINE_CACHE, key=lambda key: _KLINE_CACHE[key][0])[:100]
            for key in oldest:
                _KLINE_CACHE.pop(key, None)
    return frame


def _eligible_market(symbol, market):
    base = str(market.get("baseAsset") or "").upper()
    return (
        market.get("status") == "TRADING"
        and market.get("quoteAsset") == "USDT"
        and market.get("isSpotTradingAllowed") is True
        and base not in STABLE_BASES
        and not base.endswith(LEVERAGED_SUFFIXES)
        and not any(tag in base for tag in ("2L", "2S", "3L", "3S", "5L", "5S"))
    )


def top_usdt_symbols(limit=50):
    limit = max(1, min(int(limit), 100))
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = list(_SYMBOL_CACHE["symbols"])
        if cached and now - _SYMBOL_CACHE["at"] < 120.0:
            return cached[:limit]

    markets = _get_binance("exchangeInfo").get("symbols", [])
    tickers = _get_binance("ticker/24hr")
    volumes = {}
    for row in tickers:
        symbol = row.get("symbol")
        try:
            if symbol:
                volumes[symbol] = float(row.get("quoteVolume") or 0)
        except (TypeError, ValueError):
            continue

    candidates = []
    for market in markets:
        symbol = market.get("symbol")
        if symbol and _eligible_market(symbol, market):
            quote_volume = volumes.get(symbol, 0.0)
            if quote_volume > 0:
                candidates.append((symbol, quote_volume))
    symbols = [
        symbol for symbol, _ in sorted(candidates, key=lambda item: item[1], reverse=True)
        [:limit]
    ]
    if not symbols:
        raise RuntimeError("Binance returned no eligible USDT Spot pairs")
    with _CACHE_LOCK:
        _SYMBOL_CACHE.update({"at": time.monotonic(), "symbols": symbols})
    return symbols


def crosscheck_tv_close(ticker, timeframe, candle_close_time, tv_close, tolerance=0.0015):
    """Fail-closed Binance Spot public OHLCV cross-check against a confirmed close."""
    if timeframe not in {"15", "60"}:
        raise ValueError("Only 15m and 1h execution timeframes are supported")
    tf = "15m" if timeframe == "15" else "1h"
    rows = _get_binance("klines", {
        "symbol": normalize_symbol(ticker), "interval": tf, "limit": 4
    })
    duration = TIMEFRAME_SECONDS[tf]
    matches = [
        row for row in rows
        if abs((int(row[0]) / 1000 + duration) - int(candle_close_time)) <= 90
    ]
    if not matches:
        raise ValueError("No matching closed Binance candle; reject webhook")
    exchange_close = float(matches[-1][4])
    if abs(exchange_close - float(tv_close)) / exchange_close > tolerance:
        raise ValueError("TradingView close differs from Binance public OHLCV")
    return {
        "symbol": normalize_symbol(ticker),
        "exchange_close": exchange_close,
        "verified": True,
    }
