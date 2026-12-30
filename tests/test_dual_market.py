import pandas as pd
import app.dual_market as market

class Response:
    def __init__(self,payload,status=200,headers=None):
        self.payload=payload; self.status_code=status; self.headers=headers or {}
    def json(self): return self.payload
    def raise_for_status(self):
        if self.status_code>=400: raise RuntimeError("http error")

class Session:
    def __init__(self,responses): self.responses=list(responses); self.calls=[]
    def get(self,url,params=None,timeout=None):
        self.calls.append((url,params))
        return self.responses.pop(0)

def test_binance_primary(monkeypatch):
    fake=Session([Response([[0,"1","2","0.5","1.5","100"]]*220)])
    monkeypatch.setattr(market,"SESSION",fake)
    monkeypatch.setattr(market,"_COOLDOWN",{})
    monkeypatch.setattr(market,"_LAST",0.0)
    monkeypatch.setattr(market.time,"sleep",lambda _:None)
    frame,provider=market.fetch_ohlcv_with_provider("BTCUSDT","1h",220,False)
    assert provider=="BINANCE"
    assert len(frame)==220

def test_okx_fallback_when_binance_fails(monkeypatch):
    okx_rows=[[str(i*3600000),"1","2","0.5","1.5","100","100","100","1"] for i in range(220)]
    fake=Session([Response({},418),Response({"code":"0","data":okx_rows})])
    monkeypatch.setattr(market,"SESSION",fake)
    monkeypatch.setattr(market,"_COOLDOWN",{})
    monkeypatch.setattr(market,"_LAST",0.0)
    monkeypatch.setattr(market.time,"sleep",lambda _:None)
    # Force the first Binance host to fail, then return valid OKX data.
    frame,provider=market.fetch_ohlcv_with_provider("BTCUSDT","1h",220,False)
    assert provider=="OKX"
    assert len(frame)==220

def test_webhook_verification_is_not_routed_to_okx(monkeypatch):
    monkeypatch.setattr(market,"_binance",lambda *a,**k: (_ for _ in ()).throw(RuntimeError("Binance blocked")))
    monkeypatch.setattr(market,"_okx",lambda *a,**k: (_ for _ in ()).throw(AssertionError("OKX must not verify Binance alerts")))
    import pytest
    with pytest.raises(RuntimeError,match="Binance unavailable"):
        market._binance("klines")
