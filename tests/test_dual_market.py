import pandas as pd
import app.dual_market as market
import app.market as binance_market
import pytest

def rows(n=220):
    return [[str(i*3600000),"1","2","0.5","1.5","100","100","100","1"] for i in range(n)]

def test_binance_primary(monkeypatch):
    monkeypatch.setattr(market,"_binance",lambda *a,**k: rows())
    frame,provider=market.fetch_ohlcv_with_provider("BTCUSDT","1h",220,False)
    assert provider=="BINANCE" and len(frame)==220

def test_okx_fallback_when_binance_unavailable(monkeypatch):
    monkeypatch.setattr(market,"_binance",lambda *a,**k: (_ for _ in ()).throw(RuntimeError("Binance blocked")))
    monkeypatch.setattr(market,"_okx",lambda *a,**k: rows())
    frame,provider=market.fetch_ohlcv_with_provider("ETHUSDT","1h",220,False)
    assert provider=="OKX" and len(frame)==220

def test_crosscheck_never_uses_okx(monkeypatch):
    monkeypatch.setattr(binance_market,"_get_binance",lambda *a,**k: (_ for _ in ()).throw(RuntimeError("Binance blocked")))
    with pytest.raises(RuntimeError,match="Binance blocked"):
        binance_market.crosscheck_tv_close("BTCUSDT","15",3600,1.5)


def test_fetch_ohlcv_excludes_in_progress_binance_candle(monkeypatch):
    rows = []
    for i in range(206):
        ts = i * 15 * 60 * 1000
        rows.append([ts, "100", "102", "99", "101", "1000", ts + 899999,
                     "101000", 100, "500", "50000", "0"])

    monkeypatch.setattr(market, "_binance", lambda *args, **kwargs: rows)
    monkeypatch.setattr(market.time, "time", lambda: (205 * 15 * 60) + 450)
    market._CACHE.clear()

    frame, provider = market.fetch_ohlcv_with_provider(
        "BTCUSDT", "15m", limit=206, closed_only=True
    )

    assert provider == "BINANCE"
    assert len(frame) == 205
    assert frame.index[-1] == pd.to_datetime(204 * 15 * 60 * 1000, unit="ms", utc=True)


def test_okx_requests_use_provider_specific_spacing(monkeypatch):
    waits = []
    class Response:
        status_code = 200
        headers = {}
        def raise_for_status(self):
            return None
        def json(self):
            return {"ok": True}

    monkeypatch.setattr(market.SESSION, "get", lambda *a, **k: Response())
    monkeypatch.setattr(market.time, "sleep", waits.append)
    market._HOST_LAST["www.okx.com"] = market.time.monotonic() - 0.05
    market._get("https://www.okx.com/api/v5/market/candles")
    assert waits and waits[0] >= 0.09


def test_provider_cooldown_reports_remaining_time(monkeypatch):
    host = "www.okx.com"
    market._COOLDOWN[host] = market.time.monotonic() + 40
    with pytest.raises(RuntimeError, match=r"www.okx.com cooldown active; retry in \d+s"):
        market._get("https://www.okx.com/api/v5/market/candles")
    market._COOLDOWN.pop(host, None)


def test_rate_limit_honors_retry_after(monkeypatch):
    class RateLimited:
        status_code = 429
        headers = {"Retry-After": "45"}
        def raise_for_status(self):
            raise RuntimeError("HTTP 429")
    monkeypatch.setattr(market.SESSION, "get", lambda *a, **k: RateLimited())
    with pytest.raises(RuntimeError, match="HTTP 429; cooldown 45s"):
        market._get("https://www.okx.com/api/v5/market/candles")
    assert market._COOLDOWN["www.okx.com"] - market.time.monotonic() > 40
    market._COOLDOWN.pop("www.okx.com", None)


def test_binance_requests_rotate_across_official_hosts(monkeypatch):
    import app.dual_market as market

    calls = []
    monkeypatch.setattr(market, "_get", lambda url, params=None: calls.append(url) or {})
    monkeypatch.setattr(market, "_BINANCE_CURSOR", 0)

    for _ in range(4):
        market._binance("time")

    hosts = [url.split("/")[2] for url in calls]
    assert hosts == [base.split("/")[2] for base in market.BINANCE]


def test_fetch_reports_both_provider_failures(monkeypatch):
    market._CACHE.clear()

    def fail_binance(*args, **kwargs):
        raise RuntimeError("all Binance mirrors unavailable")

    def fail_okx(*args, **kwargs):
        raise RuntimeError("www.okx.com cooldown active; retry in 45s")

    monkeypatch.setattr(market, "_binance", fail_binance)
    monkeypatch.setattr(market, "_okx", fail_okx)

    with pytest.raises(RuntimeError) as exc:
        market.fetch_ohlcv_with_provider("BTCUSDT", "1h", 205, True)

    message = str(exc.value)
    assert "Binance=RuntimeError: all Binance mirrors unavailable" in message
    assert "OKX=RuntimeError: www.okx.com cooldown active" in message


def test_binance_provider_circuit_breaker_skips_all_mirrors(monkeypatch):
    market._PROVIDER_COOLDOWN["BINANCE"] = market.time.monotonic() + 120
    calls = []
    monkeypatch.setattr(market, "_get", lambda *args, **kwargs: calls.append(args) or {})
    with pytest.raises(RuntimeError, match="Binance provider circuit open"):
        market._binance("klines", {"symbol": "BTCUSDT"})
    assert calls == []
    market._PROVIDER_COOLDOWN.pop("BINANCE", None)


def test_binance_418_sets_provider_wide_cooldown(monkeypatch):
    class Banned:
        status_code = 418
        headers = {}
        def json(self):
            return {"code": -1003, "msg": "Way too much request weight used; IP banned until 1893456000000."}
        def raise_for_status(self):
            raise RuntimeError("HTTP 418")

    monkeypatch.setattr(market.SESSION, "get", lambda *args, **kwargs: Banned())
    market._PROVIDER_COOLDOWN.pop("BINANCE", None)
    with pytest.raises(RuntimeError, match="HTTP 418"):
        market._get("https://api.binance.com/api/v3/time")
    assert market._PROVIDER_COOLDOWN["BINANCE"] > market.time.monotonic() + 60
    market._PROVIDER_COOLDOWN.pop("BINANCE", None)



def test_binance_418_stops_mirror_rotation_immediately(monkeypatch):
    class Banned:
        status_code = 418
        headers = {"Retry-After": "60"}
        def json(self):
            return {"code": -1003, "msg": "IP banned until 1893456000000"}
        def raise_for_status(self):
            raise RuntimeError("HTTP 418")

    calls = []
    monkeypatch.setattr(market.SESSION, "get", lambda url, **kwargs: calls.append(url) or Banned())
    market._PROVIDER_COOLDOWN.pop("BINANCE", None)
    market._COOLDOWN.clear()
    market._BINANCE_LAST_REQUEST = 0.0

    with pytest.raises(RuntimeError, match="Binance unavailable"):
        market._binance("klines", {"symbol": "BTCUSDT"})

    assert len(calls) == 1
    assert market._PROVIDER_COOLDOWN["BINANCE"] > market.time.monotonic()
    market._PROVIDER_COOLDOWN.pop("BINANCE", None)


def test_binance_provider_requests_share_global_pacing(monkeypatch):
    calls = []
    monkeypatch.setattr(market, "_get", lambda url, params=None: calls.append(url) or {})
    monkeypatch.setattr(market.time, "sleep", lambda seconds: None)
    market._PROVIDER_COOLDOWN.pop("BINANCE", None)
    market._BINANCE_LAST_REQUEST = market.time.monotonic()
    market._binance("time")
    assert len(calls) == 1


def test_okx_history_candles_backfills_short_recent_window(monkeypatch):
    market._CACHE.clear()
    monkeypatch.setattr(market, "_binance", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Binance blocked")))
    calls = []
    now = int(market.time.time() * 1000)
    def fake_okx(path, params=None):
        calls.append((path, params))
        count = 168 if path == "market/candles" else 100
        start = now - (count + (0 if path == "market/candles" else 168)) * 3600000
        return [[str(start + i*3600000), "1", "2", "0.5", "1.5", "100", "100", "100", "1"] for i in range(count)]
    monkeypatch.setattr(market, "_okx", fake_okx)
    frame, provider = market.fetch_ohlcv_with_provider("ETHUSDT", "1h", 260, False)
    assert provider == "OKX"
    assert len(frame) >= 205
    history_calls=[params for path,params in calls if path=="market/history-candles"]
    assert history_calls
    assert int(history_calls[0]["after"]) == now - 168*3600000
    assert frame.index.is_monotonic_increasing
    assert frame.index.is_unique


def test_okx_insufficient_candles_report_pagination_diagnostics(monkeypatch):
    market._CACHE.clear()
    monkeypatch.setattr(market,"_binance",lambda *a,**k: (_ for _ in ()).throw(RuntimeError("Binance blocked")))
    def fake_okx(path,params=None):
        if path=="market/candles":
            return rows(168)
        return []
    monkeypatch.setattr(market,"_okx",fake_okx)
    with pytest.raises(ValueError) as exc:
        market.fetch_ohlcv_with_provider("NEWUSDT","1h",220,False)
    message=str(exc.value)
    assert "Insufficient closed candles from OKX: 168" in message
    assert "latest_raw=168" in message
    assert "history_pages=1" in message
    assert "history_added_closed=0" in message
    assert "history_last_page_raw=0" in message
    assert "history_last_page_older=0" in message
    assert "history_stop_reason=empty_history_page" in message


def test_okx_history_does_not_append_non_older_page_rows(monkeypatch):
    market._CACHE.clear()
    monkeypatch.setattr(market, "_binance", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Binance blocked")))

    def fake_okx(path, params=None):
        if path == "market/candles":
            return rows(168)
        # These timestamps are not strictly older than the cursor (0).
        return rows(10)

    monkeypatch.setattr(market, "_okx", fake_okx)
    with pytest.raises(ValueError) as exc:
        market.fetch_ohlcv_with_provider("ODDUSDT", "1h", 220, False)

    message = str(exc.value)
    assert "history_last_page_raw=10" in message
    assert "history_last_page_older=0" in message
    assert "history_added_closed=0" in message
    assert "history_stop_reason=page_has_no_older_timestamps" in message


def test_provider_failure_message_preserves_okx_error_detail(monkeypatch):
    import app.dual_market as market

    monkeypatch.setattr(market, "_binance", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("Binance circuit open")))
    monkeypatch.setattr(market, "_okx", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("www.okx.com HTTP 429; cooldown 900s; detail=rate limit exceeded")))

    with pytest.raises(RuntimeError) as exc:
        market.fetch_ohlcv_with_provider("AAAUSDT", "1h", 260, True)

    assert "Binance circuit open" in str(exc.value)
    assert "www.okx.com HTTP 429" in str(exc.value)
    assert "rate limit exceeded" in str(exc.value)
