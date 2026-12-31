import numpy as np
import pandas as pd

from tools.compare_tradingview_export import calculate_python_contract, compare_export


def sample_export():
    n = 230
    close = 100.0 + np.sin(np.arange(n) * 0.12) * 1.2
    raw = pd.DataFrame({
        "time": pd.date_range("2026-01-01", periods=n, freq="15min"),
        "open": close - 0.1,
        "high": close + 1.2 + (np.arange(n) % 5) * 0.03,
        "low": close - 1.2 - (np.arange(n) % 3) * 0.02,
        "close": close,
        "volume": 1000.0 + (np.arange(n) % 7) * 25.0,
    })
    calculated = calculate_python_contract(raw)
    export = raw.copy()
    mapping = {
        "PARITY priorLow": "prior_low",
        "PARITY ATR14": "atr",
        "PARITY ATR_pct": "atr_pct",
        "PARITY ATR_pct_SMA50": "atr_baseline",
        "PARITY RVOL20": "rvol",
        "PARITY ATR_expansion": "expansion",
        "PARITY breakout": "breakout",
        "PARITY retest": "retest",
        "PARITY sweep_reclaim": "sweep_reclaim",
        "PARITY RR_TP1": "rr_tp1",
        "Confirmed Structural Stop": "structural_stop",
        "Confirmed Structural TP1": "structural_tp1",
    }
    for pine_name, py_name in mapping.items():
        export[pine_name] = calculated[py_name]
    return export


def test_export_comparator_passes_identical_series():
    report = compare_export(sample_export())
    assert report["status"] == "PASS", report
    assert report["failed_fields"] == 0
    assert report["not_comparable_fields"] == 0


def test_export_comparator_fails_on_boolean_mismatch():
    export = sample_export()
    export["PARITY breakout"] = export["PARITY breakout"].astype("int64")
    export.loc[export.index[-1], "PARITY breakout"] = (
        0 if bool(export.loc[export.index[-1], "PARITY breakout"]) else 1
    )
    report = compare_export(export)
    assert report["status"] == "INCOMPLETE_OR_MISMATCH"
    breakout = next(row for row in report["checks"] if row["field"] == "breakout")
    assert breakout["mismatches"] == 1


def test_export_comparator_does_not_treat_missing_pine_series_as_pass():
    export = sample_export().drop(columns=["PARITY RVOL20"])
    report = compare_export(export)
    assert report["status"] == "INCOMPLETE_OR_MISMATCH"
    assert {"field": "rvol", "reason": "PINE_EXPORT_COLUMN_MISSING"} in report["not_comparable"]
