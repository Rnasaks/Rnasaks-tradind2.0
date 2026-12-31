import app.context as context


def test_dominance_context_validates_btc_and_usdt_percentages(monkeypatch):
    context.clear_context_cache()
    monkeypatch.setattr(context, "_get_json", lambda *a, **k: {
        "data": {
            "market_cap_percentage": {"btc": 56.2, "usdt": 5.1},
            "total_market_cap": {"usd": 2_500_000_000_000},
        }
    })
    result = context.dominance_context()
    assert result["dominance_context_status"] == "VERIFIED"
    assert result["btc_dominance_pct"] == 56.2
    assert result["usdt_dominance_pct"] == 5.1
    assert result["dominance_provider"] == "COINGECKO_GLOBAL"


def test_dominance_context_fails_closed_when_usdt_metric_missing(monkeypatch):
    context.clear_context_cache()
    monkeypatch.setattr(context, "_get_json", lambda *a, **k: {
        "data": {"market_cap_percentage": {"btc": 56.2}}
    })
    result = context.dominance_context()
    assert result["dominance_context_status"] == "UNVERIFIED"
    assert result["btc_dominance_pct"] is None


def test_binance_funding_and_oi_context_requires_comparable_history(monkeypatch):
    context.clear_context_cache()
    def fake_get(url, params=None):
        if url.endswith("/fapi/v1/premiumIndex"):
            return {"lastFundingRate": "0.0001"}
        return [
            {"sumOpenInterestValue": "1000"},
            {"sumOpenInterestValue": "1020"},
        ]
    monkeypatch.setattr(context, "_get_json", fake_get)
    result = context.funding_oi_context()
    assert result["funding_oi_context_status"] == "VERIFIED"
    assert result["funding_rate_pct"] == 0.01
    assert result["oi_change_1h_pct"] == 2.0
    assert result["funding_oi_block"] is False


def test_extreme_funding_is_reported_as_risk_block(monkeypatch):
    context.clear_context_cache()
    def fake_get(url, params=None):
        if url.endswith("/fapi/v1/premiumIndex"):
            return {"lastFundingRate": "0.0008"}
        return [
            {"sumOpenInterestValue": "1000"},
            {"sumOpenInterestValue": "1010"},
        ]
    monkeypatch.setattr(context, "_get_json", fake_get)
    result = context.funding_oi_context()
    assert result["funding_oi_context_status"] == "VERIFIED"
    assert result["funding_oi_block"] is True
    assert result["funding_oi_warning"] == "EXTREME_BTC_FUNDING"


def test_okx_fallback_does_not_claim_oi_trend_without_history(monkeypatch):
    context.clear_context_cache()
    monkeypatch.setattr(context, "_get_json", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Binance down")))
    def fake_okx(path, params=None):
        if path == "public/funding-rate":
            return [{"fundingRate": "0.0001"}]
        return [{"oi": "12345"}]
    monkeypatch.setattr(context, "_okx", fake_okx)
    result = context.funding_oi_context()
    assert result["funding_oi_provider"] == "OKX_PUBLIC"
    assert result["funding_oi_context_status"] == "UNVERIFIED"
    assert result["oi_change_1h_pct"] is None


def test_market_context_keeps_news_status_explicit(monkeypatch):
    context.clear_context_cache()
    monkeypatch.setattr(context, "dominance_context", lambda: {"dominance_context_status": "VERIFIED"})
    monkeypatch.setattr(context, "funding_oi_context", lambda: {"funding_oi_context_status": "VERIFIED"})
    result = context.market_context()
    assert result["news_context_status"] == "UNVERIFIED"


def test_okx_funding_oi_verifies_with_comparable_hourly_history(monkeypatch):
    context.clear_context_cache()
    def fake_okx(path, params=None):
        if path == "public/funding-rate":
            return [{"fundingRate": "0.0001"}]
        if path == "public/open-interest":
            return [{"oi": "1025"}]
        if path == "rubik/stat/contracts/open-interest-history":
            return [
                {"ts": "1700000000000", "oiUsd": "1000"},
                {"ts": "1700003600000", "oiUsd": "1025"},
            ]
        raise AssertionError(path)
    monkeypatch.setattr(context, "_okx", fake_okx)
    result = context._okx_btc_funding_oi()
    assert result["funding_oi_context_status"] == "VERIFIED"
    assert result["oi_change_1h_pct"] == 2.5
    assert result["funding_oi_provider"] == "OKX_PUBLIC_FUNDING_AND_OI_HISTORY"


def test_okx_funding_oi_stays_unverified_without_two_hourly_points(monkeypatch):
    context.clear_context_cache()
    def fake_okx(path, params=None):
        if path == "public/funding-rate":
            return [{"fundingRate": "0.0001"}]
        if path == "public/open-interest":
            return [{"oi": "1000"}]
        return [{"ts": "1700000000000", "oiUsd": "1000"}]
    monkeypatch.setattr(context, "_okx", fake_okx)
    result = context._okx_btc_funding_oi()
    assert result["funding_oi_context_status"] == "UNVERIFIED"
    assert result["funding_oi_provider"] == "OKX_PUBLIC"
    assert result["oi_change_1h_pct"] is None
    assert result["funding_oi_warning"].startswith("OI_CHANGE_HISTORY_UNAVAILABLE")



def test_dominance_context_uses_coinpaprika_fallback_with_explicit_coverage(monkeypatch):
    context.clear_context_cache()
    now = int(context.time.time())
    def fake_get(url, params=None):
        if url == context.COINGECKO_GLOBAL:
            raise RuntimeError("CoinGecko rate limited")
        assert url == context.COINPAPRIKA_GLOBAL
        return {
            "bitcoin_dominance_percentage": 57.25,
            "market_cap_usd": 2_500_000_000_000,
            "last_updated": now,
        }
    monkeypatch.setattr(context, "_get_json", fake_get)
    result = context.dominance_context()
    assert result["dominance_context_status"] == "VERIFIED"
    assert result["dominance_provider"] == "COINPAPRIKA_GLOBAL"
    assert result["btc_dominance_pct"] == 57.25
    assert result["usdt_dominance_pct"] is None
    assert result["usdt_dominance_status"] == "UNVERIFIED"
    assert result["dominance_warning"] == "USDT_DOMINANCE_UNAVAILABLE_FROM_FALLBACK"


def test_dominance_context_rejects_stale_coinpaprika_fallback(monkeypatch):
    context.clear_context_cache()
    def fake_get(url, params=None):
        if url == context.COINGECKO_GLOBAL:
            raise RuntimeError("CoinGecko unavailable")
        return {
            "bitcoin_dominance_percentage": 57.25,
            "market_cap_usd": 2_500_000_000_000,
            "last_updated": int(context.time.time()) - 3600,
        }
    monkeypatch.setattr(context, "_get_json", fake_get)
    result = context.dominance_context()
    assert result["dominance_context_status"] == "UNVERIFIED"
    assert result["btc_dominance_pct"] is None
    assert "CoinPaprika=ValueError" in result["dominance_warning"]

def test_okx_funding_oi_parses_compact_array_history(monkeypatch):
    context.clear_context_cache()
    def fake_okx(path, params=None):
        if path == "public/funding-rate":
            return [{"fundingRate": "0.0001"}]
        if path == "public/open-interest":
            return [{"oi": "1025"}]
        if path == "rubik/stat/contracts/open-interest-history":
            # OKX compact array format: [ts, oi, oiCcy, oiUsd].
            return [
                ["1700000000000", "1000", "0.01", "1000"],
                ["1700003600000", "1025", "0.01025", "1025"],
            ]
        raise AssertionError(path)
    monkeypatch.setattr(context, "_okx", fake_okx)
    result = context._okx_btc_funding_oi()
    assert result["funding_oi_context_status"] == "VERIFIED"
    assert result["oi_change_1h_pct"] == 2.5
    assert result["funding_oi_provider"] == "OKX_PUBLIC_FUNDING_AND_OI_HISTORY"

