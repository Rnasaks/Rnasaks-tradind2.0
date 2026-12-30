from app import main


def test_scan_report_accepts_sweep_and_retest_execution_patterns(monkeypatch):
    rows = [
        {"symbol": "SWEEPUSDT", "htf_bias": True, "range_breakout": False,
         "sweep_reclaim": True, "retest_proxy": False, "confluence_score": 100},
        {"symbol": "RETESTUSDT", "htf_bias": True, "range_breakout": False,
         "sweep_reclaim": False, "retest_proxy": True, "confluence_score": 100},
        {"symbol": "NONEUSDT", "htf_bias": True, "range_breakout": False,
         "sweep_reclaim": False, "retest_proxy": False, "confluence_score": 100},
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
