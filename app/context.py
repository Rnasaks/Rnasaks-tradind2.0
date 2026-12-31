"""Public market-regime context for Spot research; never an execution data source."""
from __future__ import annotations

import threading
import time

import requests

from app.dual_market import _okx

COINGECKO_GLOBAL = "https://api.coingecko.com/api/v3/global"
COINPAPRIKA_GLOBAL = "https://api.coinpaprika.com/v1/global"
BINANCE_FAPI = "https://fapi.binance.com"
TIMEOUT = (4, 10)
_LOCK = threading.Lock()
_CACHE = {}
_SESSION = requests.Session()
_SESSION.headers.update({"User-Agent": "RNASAKS-Spot-Intelligence/2.0", "Accept": "application/json"})


def _cached(key, ttl, loader):
    now = time.monotonic()
    with _LOCK:
        item = _CACHE.get(key)
        if item and now - item[0] < ttl:
            return dict(item[1])
    value = loader()
    with _LOCK:
        _CACHE[key] = (time.monotonic(), dict(value))
    return value


def _get_json(url, params=None):
    response = _SESSION.get(url, params=params or {}, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


def _coinpaprika_dominance():
    """BTC-only fallback; do not infer USDT dominance from a different universe."""
    data = _get_json(COINPAPRIKA_GLOBAL)
    btc = float(data["bitcoin_dominance_percentage"])
    total = float(data["market_cap_usd"])
    updated = int(data["last_updated"])
    now = int(time.time())
    age = now - updated
    if not (0 < btc < 100 and total > 0):
        raise ValueError("invalid CoinPaprika dominance metrics")
    if age < -300 or age > 900:
        raise ValueError("stale CoinPaprika global metrics")
    return {
        "dominance_context_status": "VERIFIED",
        "dominance_provider": "COINPAPRIKA_GLOBAL",
        "btc_dominance_pct": round(btc, 4),
        "usdt_dominance_pct": None,
        "usdt_dominance_status": "UNVERIFIED",
        "total_market_cap_usd": total,
        "dominance_block": False,
        "dominance_warning": "USDT_DOMINANCE_UNAVAILABLE_FROM_FALLBACK",
        "dominance_timestamp": updated,
    }


def dominance_context():
    """CoinGecko primary, CoinPaprika BTC-dominance fallback with explicit coverage."""
    def load():
        try:
            data = _get_json(COINGECKO_GLOBAL).get("data", {})
            pct = data.get("market_cap_percentage", {})
            btc, usdt = float(pct["btc"]), float(pct["usdt"])
            if not (0 < btc < 100 and 0 < usdt < 100):
                raise ValueError("invalid dominance percentage")
            return {
                "dominance_context_status": "VERIFIED",
                "dominance_provider": "COINGECKO_GLOBAL",
                "btc_dominance_pct": round(btc, 4),
                "usdt_dominance_pct": round(usdt, 4),
                "usdt_dominance_status": "VERIFIED",
                "total_market_cap_usd": float(data.get("total_market_cap", {}).get("usd") or 0),
                "dominance_block": False,
                "dominance_warning": None,
                "dominance_timestamp": int(time.time()),
            }
        except Exception as primary_error:
            try:
                return _coinpaprika_dominance()
            except Exception as fallback_error:
                raise RuntimeError(
                    "CoinGecko=" + type(primary_error).__name__
                    + "; CoinPaprika=" + type(fallback_error).__name__
                ) from fallback_error

    try:
        return _cached("dominance_global", 300, load)
    except Exception as exc:
        return {
            "dominance_context_status": "UNVERIFIED",
            "dominance_provider": None, "btc_dominance_pct": None,
            "usdt_dominance_pct": None, "usdt_dominance_status": "UNVERIFIED",
            "total_market_cap_usd": None,
            "dominance_block": False,
            "dominance_warning": "UNAVAILABLE:" + str(exc)[:160],
            "dominance_timestamp": int(time.time()),
        }


def _binance_btc_funding_oi():
    funding = _get_json(f"{BINANCE_FAPI}/fapi/v1/premiumIndex", {"symbol": "BTCUSDT"})
    history = _get_json(
        f"{BINANCE_FAPI}/futures/data/openInterestHist",
        {"symbol": "BTCUSDT", "period": "1h", "limit": 2},
    )
    if not isinstance(history, list) or len(history) < 2:
        raise ValueError("insufficient OI history")
    old = float(history[-2].get("sumOpenInterestValue") or 0)
    new = float(history[-1].get("sumOpenInterestValue") or 0)
    if old <= 0 or new <= 0:
        raise ValueError("invalid OI history")
    rate = float(funding["lastFundingRate"])
    change = (new / old - 1.0) * 100.0
    return {
        "funding_oi_context_status": "VERIFIED",
        "funding_oi_provider": "BINANCE_FUTURES_PUBLIC",
        "funding_benchmark": "BTCUSDT",
        "funding_rate": rate, "funding_rate_pct": rate * 100.0,
        "oi_change_1h_pct": round(change, 4),
        "open_interest_value": new,
        "funding_oi_block": abs(rate) >= 0.0005,
        "funding_oi_warning": "EXTREME_BTC_FUNDING" if abs(rate) >= 0.0005 else None,
        "funding_oi_timestamp": int(time.time()),
    }


def _okx_btc_funding_oi():
    inst_id = "BTC-USDT-SWAP"
    funding = _okx("public/funding-rate", {"instId": inst_id})
    oi = _okx("public/open-interest", {"instId": inst_id, "instType": "SWAP"})
    if not funding or not oi:
        raise ValueError("empty OKX derivatives response")
    rate = float(funding[0]["fundingRate"])
    current_oi = float(oi[0].get("oi") or 0)
    if current_oi <= 0:
        raise ValueError("invalid current OKX open interest")

    try:
        history = _okx("rubik/stat/contracts/open-interest-history", {
            "instId": inst_id, "period": "1H", "limit": "2",
        })
        if len(history) < 2:
            raise ValueError("insufficient OKX OI history")
        def _history_point(row):
            # OKX Rubik history has returned both object-shaped and compact
            # array-shaped records. Array layout: [ts, oi, oiCcy, oiUsd].
            if isinstance(row, dict):
                ts = row.get("ts")
                oi = row.get("oiUsd") or row.get("oi")
            elif isinstance(row, (list, tuple)) and len(row) >= 2:
                ts = row[0]
                oi = row[3] if len(row) > 3 and row[3] not in (None, "") else row[1]
            else:
                raise ValueError("unsupported OKX OI history record")
            return int(ts or 0), float(oi or 0)

        ordered = sorted((_history_point(row) for row in history), key=lambda point: point[0])
        (old_ts, old_oi), (new_ts, new_oi) = ordered[-2], ordered[-1]
        if old_oi <= 0 or new_oi <= 0 or new_ts <= old_ts:
            raise ValueError("invalid OKX OI history")
        interval_minutes = (new_ts - old_ts) / 60000.0
        if not 45 <= interval_minutes <= 75:
            raise ValueError("OKX OI observations are not one hour apart")
        change = (new_oi / old_oi - 1.0) * 100.0
        status = "VERIFIED"
        warning = "EXTREME_BTC_FUNDING" if abs(rate) >= 0.0005 else None
        oi_value = new_oi
    except Exception as exc:
        change = None
        status = "UNVERIFIED"
        warning = "OI_CHANGE_HISTORY_UNAVAILABLE:" + type(exc).__name__
        oi_value = current_oi

    return {
        "funding_oi_context_status": status,
        "funding_oi_provider": "OKX_PUBLIC_FUNDING_AND_OI_HISTORY" if status == "VERIFIED" else "OKX_PUBLIC",
        "funding_benchmark": inst_id,
        "funding_rate": rate, "funding_rate_pct": rate * 100.0,
        "oi_change_1h_pct": round(change, 4) if change is not None else None,
        "open_interest_value": oi_value,
        "funding_oi_block": abs(rate) >= 0.0005,
        "funding_oi_warning": warning,
        "funding_oi_timestamp": int(time.time()),
    }


def funding_oi_context():
    """BTC perpetuals are a market-wide derivatives sentiment proxy for Spot."""
    def load():
        try:
            return _binance_btc_funding_oi()
        except Exception as primary_error:
            try:
                return _okx_btc_funding_oi()
            except Exception as fallback_error:
                return {
                    "funding_oi_context_status": "UNVERIFIED",
                    "funding_oi_provider": None, "funding_benchmark": "BTCUSDT",
                    "funding_rate": None, "funding_rate_pct": None,
                    "oi_change_1h_pct": None, "open_interest_value": None,
                    "funding_oi_block": False,
                    "funding_oi_warning": "UNAVAILABLE:"
                        + type(primary_error).__name__ + "/"
                        + type(fallback_error).__name__,
                    "funding_oi_timestamp": int(time.time()),
                }

    return _cached("funding_oi_btc", 60, load)


def market_context():
    """Separate feed statuses prevent a healthy source masking a failed source."""
    result = {}
    result.update(dominance_context())
    result.update(funding_oi_context())
    result.update({
        "news_context_status": "UNVERIFIED",
        "news_context_warning": "NEWS_PROVIDER_NOT_INTEGRATED",
    })
    return result


def clear_context_cache():
    with _LOCK:
        _CACHE.clear()
