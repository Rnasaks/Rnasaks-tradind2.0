import app.dual_market as market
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
    monkeypatch.setattr(market,"_binance",lambda *a,**k: (_ for _ in ()).throw(RuntimeError("Binance blocked")))
    monkeypatch.setattr(market,"_okx",lambda *a,**k: (_ for _ in ()).throw(AssertionError("must not call OKX")))
    with pytest.raises(RuntimeError,match="Binance blocked"):
        market.crosscheck_tv_close("BTCUSDT","15",3600,1.5)
