from app import main


def test_scan_report_accepts_sweep_and_retest_execution_patterns(monkeypatch):
    rows = [
        {"symbol": "SWEEPUSDT", "htf_bias": True, "range_breakout": False,
         "sweep_reclaim": True, "retest_proxy": False, "confluence_score": 100,
         "htf_strict_slope_alignment": True, "execution_trend_1h": True, "volatility_ok": True,
         "entry_eligible": True, "risk_reward_verified": True, "risk_reward_tp1": 2.0},
        {"symbol": "RETESTUSDT", "htf_bias": True, "range_breakout": False,
         "sweep_reclaim": False, "retest_proxy": True, "confluence_score": 100,
         "htf_strict_slope_alignment": True, "execution_trend_1h": True, "volatility_ok": True,
         "entry_eligible": True, "risk_reward_verified": True, "risk_reward_tp1": 2.0},
        {"symbol": "NONEUSDT", "htf_bias": True, "range_breakout": False,
         "sweep_reclaim": False, "retest_proxy": False, "confluence_score": 100,
         "htf_strict_slope_alignment": True, "execution_trend_1h": True, "volatility_ok": True},
    ]
    monkeypatch.setattr(main, "scan_universe", lambda *args, **kwargs: {
        "results": rows, "requested_symbols": 3, "successful_symbols": 3,
        "attempted_symbols": 3, "candidate_pool_size": 3, "failed_symbols": 0,
        "unscanned_symbols": 0, "universe_exhausted": False, "failure_reasons": {},
        "duration_seconds": 1.0, "workers": 1,
    })

    report = main._scan_report(3)

    assert {row["symbol"] for row in report["candidates"]} == {"SWEEPUSDT", "RETESTUSDT"}
    assert report["rejection_counts"]["execution_pattern"] == 1



def test_scan_report_rejects_when_strict_htf_or_volatility_gate_fails(monkeypatch):
    rows = [
        {"symbol": "BADHTFUSDT", "htf_bias": True, "htf_strict_slope_alignment": False,
         "execution_trend_1h": True, "volatility_ok": True, "range_breakout": True,
         "sweep_reclaim": False, "retest_proxy": False, "confluence_score": 100,
         "entry_eligible": False, "risk_reward_verified": False, "risk_reward_tp1": 0.0},
        {"symbol": "BADVOLUSDT", "htf_bias": True, "htf_strict_slope_alignment": True,
         "execution_trend_1h": True, "volatility_ok": False, "range_breakout": True,
         "sweep_reclaim": False, "retest_proxy": False, "confluence_score": 100,
         "entry_eligible": False, "risk_reward_verified": False, "risk_reward_tp1": 0.0},
    ]
    monkeypatch.setattr(main, "scan_universe", lambda *args, **kwargs: {
        "results": rows, "requested_symbols": 2, "successful_symbols": 2,
        "attempted_symbols": 2, "candidate_pool_size": 2, "failed_symbols": 0,
        "unscanned_symbols": 0, "universe_exhausted": False, "failure_reasons": {},
        "duration_seconds": 1.0, "workers": 1,
    })

    report = main._scan_report(2)

    assert report["candidates"] == []
    assert report["rejection_counts"]["htf_strict_slope"] == 1
    assert report["rejection_counts"]["volatility"] == 1


def test_overlapping_scan_requests_share_one_scan(monkeypatch):
    import asyncio
    import time
    from app import main

    calls = []
    def fake_scan(limit):
        calls.append(limit)
        time.sleep(0.05)
        return {"status": "completed", "symbols_scanned": 50}

    monkeypatch.setattr(main, "_scan_report", fake_scan)
    monkeypatch.setattr(main.settings, "scan_top_n", 50)
    main._scan_task = None

    async def run_requests():
        return await asyncio.gather(
            main._get_shared_scan_report(),
            main._get_shared_scan_report(),
        )

    try:
        first, second = asyncio.run(run_requests())
        assert calls == [50]
        assert first is second
    finally:
        main._scan_task = None
