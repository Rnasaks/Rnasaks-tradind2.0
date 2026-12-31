import pandas as pd

from app.market import _eligible_market
from app.scanner import _frame_metrics


def test_market_universe_excludes_stable_and_leveraged_tokens():
    assert _eligible_market("BTCUSDT", {"status": "TRADING", "quoteAsset": "USDT", "baseAsset": "BTC", "isSpotTradingAllowed": True})
    assert not _eligible_market("USDCUSDT", {"status": "TRADING", "quoteAsset": "USDT", "baseAsset": "USDC", "isSpotTradingAllowed": True})
    assert not _eligible_market("BTCUPUSDT", {"status": "TRADING", "quoteAsset": "USDT", "baseAsset": "BTCUP", "isSpotTradingAllowed": True})
    assert not _eligible_market("BTCUSDT", {"status": "BREAK", "quoteAsset": "USDT", "baseAsset": "BTC", "isSpotTradingAllowed": True})


def test_frame_metrics_uses_only_closed_frame_input():
    n = 260
    close = [100 + i * 0.5 for i in range(n)]
    frame = pd.DataFrame({
        "Close": close,
        "High": [x + 1 for x in close],
        "Low": [x - 1 for x in close],
        "Volume": [1000.0] * (n - 1) + [2000.0],
    })
    metrics = _frame_metrics(frame)
    assert metrics["close"] == close[-1]
    assert metrics["ema50"] > metrics["ema200"]
    assert metrics["trend_up"] is True
    assert metrics["ema50_slope_up"] is True
    assert metrics["ema200_slope_up"] is True
    assert round(metrics["rvol"], 2) == 1.9
    assert metrics["atr_pct"] > 0


def test_scan_universe_reports_successes_failures_and_duration(monkeypatch):
    import app.scanner as scanner

    monkeypatch.setattr(scanner, "top_usdt_symbols", lambda limit: ["AAAUSDT", "BBBUSDT"])

    def fake_analyze(symbol, context=None):
        if symbol == "AAAUSDT":
            raise RuntimeError("provider temporarily unavailable")
        return {
            "symbol": symbol,
            "confluence_score": 55,
            "rvol_15m": 1.2,
        }

    monkeypatch.setattr(scanner, "analyze_symbol", fake_analyze)
    report = scanner.scan_universe(2, include_report=True)

    assert report["requested_symbols"] == 2
    assert report["successful_symbols"] == 1
    assert report["failed_symbols"] == 1
    assert report["results"][0]["symbol"] == "BBBUSDT"
    assert report["duration_seconds"] >= 0
    assert sum(report["failure_reasons"].values()) == 1
    assert report["failure_details"] == [{"symbol": "AAAUSDT", "error_type": "RuntimeError", "reason": "provider temporarily unavailable"}]


def test_scan_universe_backfills_failed_pairs_to_requested_success_count(monkeypatch):
    import app.scanner as scanner

    monkeypatch.setattr(
        scanner, "top_usdt_symbols",
        lambda limit: ["AAAUSDT", "BBBUSDT", "CCCUSDT", "DDDUSDT"],
    )

    def fake_analyze(symbol, context=None):
        if symbol == "AAAUSDT":
            raise ValueError("insufficient_closed_candles:120")
        return {
            "symbol": symbol,
            "confluence_score": 80,
            "rvol_15m": 1.4,
        }

    monkeypatch.setattr(scanner, "analyze_symbol", fake_analyze)
    report = scanner.scan_universe(2, include_report=True)

    assert report["requested_symbols"] == 2
    assert report["successful_symbols"] == 2
    assert report["attempted_symbols"] == 3
    assert report["failed_symbols"] == 1
    assert {row["symbol"] for row in report["results"]} == {"BBBUSDT", "CCCUSDT"}
    assert report["failure_reasons"] == {"ValueError: insufficient_closed_candles:120": 1}



def test_scanner_exposes_auditable_gate_and_score_breakdown(monkeypatch):
    import app.scanner as scanner

    n = 260
    close = [100 + i * 0.5 for i in range(n)]
    frame = pd.DataFrame({
        "Open": [x - 0.2 for x in close],
        "High": [x + 1 for x in close],
        "Low": [x - 1 for x in close],
        "Close": close,
        "Volume": [1000.0] * (n - 1) + [2000.0],
    }, index=pd.date_range("2025-01-01", periods=n, freq="15min", tz="UTC"))

    monkeypatch.setattr(scanner, "fetch_ohlcv_with_provider", lambda *args, **kwargs: (frame.copy(), "BINANCE"))
    monkeypatch.setattr(scanner, "market_context", lambda: {
        "dominance_context_status": "UNVERIFIED", "funding_oi_context_status": "UNVERIFIED",
        "news_context_status": "UNVERIFIED", "dominance_warning": "test",
        "funding_oi_warning": "test", "news_context_warning": "test",
    })
    row = scanner.analyze_symbol("AAAUSDT")

    assert row["score_max_available"] == 100
    assert sum(row["score_component_points"].values()) == row["confluence_score"]
    assert row["score_component_points"]["risk_reward"] == 0
    assert row["diagnostic_gates"]["risk_reward_verified"] is False
    assert row["entry_eligible"] is False
    assert "CONTEXT_UNVERIFIED" in " ".join(row["rejection_reasons"])
    assert any(reason in row["rejection_reasons"] for reason in ("RR_TP1_BELOW_1_5", "NO_CONFIRMED_STRUCTURAL_STOP", "NO_CONFIRMED_OVERHEAD_TP1"))
    assert "HTF_EMA50_200_SLOPE_NOT_FULLY_ALIGNED" not in row["rejection_reasons"]
    assert isinstance(row["diagnostic_warnings"], list)
    assert row["last_closed_candle_time_15m"] == str(frame.index[-1])
    assert "htf_strict_slope_alignment" in row["diagnostic_gates"]


def test_scan_universe_backfills_to_fifty_data_complete_pairs(monkeypatch):
    import app.scanner as scanner

    symbols = [f"PAIR{i:02d}USDT" for i in range(75)]
    monkeypatch.setattr(scanner, "top_usdt_symbols", lambda limit: symbols[:limit])

    def fake_analyze(symbol, context=None):
        index = int(symbol[4:6])
        if index < 10:
            raise RuntimeError("temporary provider failure")
        return {"symbol": symbol, "confluence_score": 60, "rvol_15m": 1.1}

    monkeypatch.setattr(scanner, "analyze_symbol", fake_analyze)
    result = scanner.scan_universe(50, include_report=True)

    assert result["requested_symbols"] == 50
    assert result["successful_symbols"] == 50
    assert len(result["results"]) == 50
    assert result["failed_symbols"] == 10
    assert result["attempted_symbols"] >= 60
    assert len({row["symbol"] for row in result["results"]}) == 50
    assert result["candidate_pool_size"] == 75


def test_scan_universe_reports_incomplete_when_candidate_pool_exhausted(monkeypatch):
    import app.scanner as scanner

    monkeypatch.setattr(
        scanner, "top_usdt_symbols",
        lambda limit: [f"PAIR{i:02d}USDT" for i in range(55)],
    )

    def fake_analyze(symbol, context=None):
        if int(symbol[4:6]) < 10:
            raise RuntimeError("provider unavailable")
        return {"symbol": symbol, "confluence_score": 55, "rvol_15m": 1.0}

    monkeypatch.setattr(scanner, "analyze_symbol", fake_analyze)
    result = scanner.scan_universe(50, include_report=True)

    assert result["successful_symbols"] == 45
    assert result["failed_symbols"] == 10
    assert result["universe_exhausted"] is True
    assert result["unscanned_symbols"] == 0



def test_scan_universe_fetches_market_context_once(monkeypatch):
    import app.scanner as scanner

    monkeypatch.setattr(
        scanner, "top_usdt_symbols",
        lambda limit: ["AAAUSDT", "BBBUSDT", "CCCUSDT"],
    )
    context_calls = []
    monkeypatch.setattr(
        scanner, "market_context",
        lambda: context_calls.append("called") or {"funding_oi_context_status": "VERIFIED"},
    )

    def fake_analyze(symbol, context=None):
        assert context == {"funding_oi_context_status": "VERIFIED"}
        return {"symbol": symbol, "confluence_score": 50, "rvol_15m": 1.0}

    monkeypatch.setattr(scanner, "analyze_symbol", fake_analyze)
    report = scanner.scan_universe(3, include_report=True)

    assert report["successful_symbols"] == 3
    assert len(context_calls) == 1


def test_scanner_limits_symbol_concurrency_to_reduce_provider_pressure():
    import app.scanner as scanner

    assert scanner.MAX_SCAN_WORKERS == 2


def test_scan_universe_reports_provider_coverage(monkeypatch):
    import app.scanner as scanner

    monkeypatch.setattr(scanner, "top_usdt_symbols", lambda limit: ["AAAUSDT", "BBBUSDT"])

    def fake_analyze(symbol, context=None):
        provider = "BINANCE" if symbol == "AAAUSDT" else "MIXED_OR_OKX"
        return {
            "symbol": symbol,
            "confluence_score": 70,
            "rvol_15m": 1.1,
            "data_provider": provider,
            "providers": {
                "1d": "BINANCE",
                "4h": "OKX" if symbol == "BBBUSDT" else "BINANCE",
                "1h": "BINANCE",
                "15m": "OKX" if symbol == "BBBUSDT" else "BINANCE",
            },
        }

    monkeypatch.setattr(scanner, "analyze_symbol", fake_analyze)
    report = scanner.scan_universe(2, include_report=True)

    assert report["provider_summary"]["symbol_sources"] == {
        "BINANCE": 1, "MIXED_OR_OKX": 1
    }
    assert report["provider_summary"]["timeframe_sources"]["4h"] == {
        "BINANCE": 1, "OKX": 1
    }
    assert report["provider_summary"]["symbols_with_provider_metadata"] == 2


def test_execution_pattern_diagnostics_expose_each_closed_candle_condition():
    import app.scanner as scanner

    frame = pd.DataFrame({
        "Open": [104.0], "High": [106.0], "Low": [104.5],
        "Close": [105.5], "Volume": [1100.0],
    })
    metrics = {"prior_high": 105.0, "prior_low": 100.0, "rvol": 1.1, "expansion": False}
    patterns = scanner._execution_patterns(frame, metrics)
    diagnostics = scanner._execution_pattern_diagnostics(frame, metrics, patterns)

    assert diagnostics["patterns"]["retest"] is True
    assert diagnostics["conditions"]["bullish_close"] is True
    assert diagnostics["conditions"]["close_above_prior_20_high"] is True
    assert diagnostics["conditions"]["low_touched_prior_20_high"] is True
    assert diagnostics["conditions"]["confirmed_retest_prior_20_high"] is True
    assert diagnostics["conditions"]["confirmed_sweep_reclaim"] is False
    assert diagnostics["conditions"]["retest_rvol_at_least_1_0"] is True
    assert diagnostics["conditions"]["breakout_rvol_at_least_1_5"] is False
    assert diagnostics["metrics"]["atr_expansion"] is False



def test_scan_universe_stops_backfill_after_systemic_provider_outage(monkeypatch):
    import app.scanner as scanner

    symbols = [f"PAIR{i:02d}USDT" for i in range(75)]
    monkeypatch.setattr(scanner, "top_usdt_symbols", lambda limit: symbols[:limit])
    calls = []

    def fake_analyze(symbol, context=None):
        calls.append(symbol)
        raise RuntimeError(
            "All market-data providers failed; "
            "Binance=RuntimeError: provider circuit open; "
            "OKX=RuntimeError: cooldown active"
        )

    monkeypatch.setattr(scanner, "analyze_symbol", fake_analyze)
    report = scanner.scan_universe(50, include_report=True)

    assert report["provider_outage_detected"] is True
    assert report["attempted_symbols"] == scanner.PROVIDER_OUTAGE_FAILURE_THRESHOLD
    assert report["failed_symbols"] == scanner.PROVIDER_OUTAGE_FAILURE_THRESHOLD
    assert report["successful_symbols"] == 0
    assert report["unscanned_symbols"] == 75 - scanner.PROVIDER_OUTAGE_FAILURE_THRESHOLD
    assert len(calls) == scanner.PROVIDER_OUTAGE_FAILURE_THRESHOLD



def test_analyze_symbol_identifies_timeframe_data_failure(monkeypatch):
    import pytest
    import app.scanner as scanner

    def fake_fetch(symbol, timeframe, limit, closed_only):
        if timeframe == "4h":
            raise ValueError("Insufficient closed candles from OKX: 184")
        return pd.DataFrame(), "OKX"

    monkeypatch.setattr(scanner, "fetch_ohlcv_with_provider", fake_fetch)

    with pytest.raises(RuntimeError, match=r"TIMEFRAME_DATA_FAILURE\[4h\].*Insufficient closed candles"):
        scanner.analyze_symbol("AAAUSDT", context={})


def test_scan_universe_counts_failures_by_timeframe(monkeypatch):
    import app.scanner as scanner

    monkeypatch.setattr(scanner, "top_usdt_symbols", lambda limit: ["AAAUSDT", "BBBUSDT"])

    def fake_analyze(symbol, context=None):
        raise RuntimeError("TIMEFRAME_DATA_FAILURE[1d]: ValueError: Insufficient closed candles")

    monkeypatch.setattr(scanner, "analyze_symbol", fake_analyze)
    report = scanner.scan_universe(2, include_report=True)

    assert report["failure_timeframes"] == {"1d": 2}


def test_analyze_symbol_preserves_extended_provider_error_detail(monkeypatch):
    import pytest
    import app.scanner as scanner

    detail = "OKX HTTP 429; cooldown 900s; detail=" + ("rate-limit " * 35)

    def fake_fetch(symbol, timeframe, limit, closed_only):
        if timeframe == "1d":
            raise RuntimeError(detail)
        return pd.DataFrame(), "OKX"

    monkeypatch.setattr(scanner, "fetch_ohlcv_with_provider", fake_fetch)

    with pytest.raises(RuntimeError) as exc:
        scanner.analyze_symbol("AAAUSDT", context={})

    assert "TIMEFRAME_DATA_FAILURE[1d]" in str(exc.value)
    assert "HTTP 429" in str(exc.value)
    assert "rate-limit" in str(exc.value)
