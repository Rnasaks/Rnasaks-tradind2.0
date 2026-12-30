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
