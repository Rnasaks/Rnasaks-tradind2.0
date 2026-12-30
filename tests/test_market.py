import app.market as market


class FakeResponse:
    def __init__(self, status_code, payload=None, headers=None):
        self.status_code = status_code
        self._payload = payload or {"ok": True}
        self.headers = headers or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    def __init__(self):
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append(url)
        if len(self.calls) == 1:
            return FakeResponse(418, headers={"Retry-After": "15"})
        return FakeResponse(200, {"serverTime": 123})


def test_binance_public_client_fails_over_after_rate_limit(monkeypatch):
    fake = FakeSession()
    monkeypatch.setattr(market, "HTTP", fake)
    monkeypatch.setattr(market, "_HOST_COOLDOWN", {})
    monkeypatch.setattr(market, "_throttle", lambda: None)

    result = market._get_binance("time")

    assert result == {"serverTime": 123}
    assert len(fake.calls) == 2
    assert "api.binance.com" in fake.calls[0]
    assert "api1.binance.com" in fake.calls[1]


def test_market_symbol_normalization():
    assert market.normalize_symbol("BTC/USDT") == "BTCUSDT"
    assert market.normalize_symbol("ETHUSDT") == "ETHUSDT"


def test_market_eligibility_excludes_stable_and_leveraged_assets():
    assert market._eligible_market(
        "BTCUSDT",
        {"status": "TRADING", "quoteAsset": "USDT", "baseAsset": "BTC", "isSpotTradingAllowed": True},
    )
    assert not market._eligible_market(
        "USDCUSDT",
        {"status": "TRADING", "quoteAsset": "USDT", "baseAsset": "USDC", "isSpotTradingAllowed": True},
    )
    assert not market._eligible_market(
        "BTCUPUSDT",
        {"status": "TRADING", "quoteAsset": "USDT", "baseAsset": "BTCUP", "isSpotTradingAllowed": True},
    )
