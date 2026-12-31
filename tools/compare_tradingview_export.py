"""Compare TradingView chart-data exports with the Python 15m parity contract.

Usage:
    python tools/compare_tradingview_export.py path/to/tradingview_export.csv

The CSV must contain TradingView's exported OHLCV columns and the Pine
"PARITY ..." Data Window series. Missing Pine series are reported as
NOT_COMPARABLE; they are never silently treated as a pass.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import pandas as pd

from app.qualification import structural_risk_reward


ALIASES = {
    "open": ("open", "Open"),
    "high": ("high", "High"),
    "low": ("low", "Low"),
    "close": ("close", "Close"),
    "volume": ("volume", "Volume"),
}
PINE_FIELDS = {
    "prior_low": ("PARITY priorLow", "PARITY priorLow "),
    "atr": ("PARITY ATR14",),
    "atr_pct": ("PARITY ATR_pct",),
    "atr_baseline": ("PARITY ATR_pct_SMA50",),
    "rvol": ("PARITY RVOL20",),
    "expansion": ("PARITY ATR_expansion",),
    "breakout": ("PARITY breakout",),
    "retest": ("PARITY retest",),
    "sweep_reclaim": ("PARITY sweep_reclaim",),
    "rr_tp1": ("PARITY RR_TP1",),
    "structural_stop": ("Confirmed Structural Stop",),
    "structural_tp1": ("Confirmed Structural TP1",),
}


def _column(frame: pd.DataFrame, aliases: tuple[str, ...]) -> str | None:
    normalized = {str(c).strip().lower(): c for c in frame.columns}
    for alias in aliases:
        if alias.strip().lower() in normalized:
            return normalized[alias.strip().lower()]
    return None


def _pine_column(frame: pd.DataFrame, aliases: tuple[str, ...]) -> str | None:
    for alias in aliases:
        if alias in frame.columns:
            return alias
    return None


def _wilder_atr(frame: pd.DataFrame, length: int = 14) -> pd.Series:
    previous = frame["close"].shift(1)
    tr = pd.concat(
        [frame["high"] - frame["low"],
         (frame["high"] - previous).abs(),
         (frame["low"] - previous).abs()],
        axis=1,
    ).max(axis=1)
    values = [float("nan")] * len(tr)
    raw = tr.to_numpy(dtype=float)
    if len(raw) >= length:
        values[length - 1] = float(pd.Series(raw[:length]).mean())
        for i in range(length, len(raw)):
            values[i] = (values[i - 1] * (length - 1) + raw[i]) / length
    return pd.Series(values, index=frame.index)


def calculate_python_contract(raw: pd.DataFrame) -> pd.DataFrame:
    frame = raw.copy()
    for field, aliases in ALIASES.items():
        column = _column(frame, aliases)
        if column is None:
            raise ValueError(f"Missing required OHLCV column: {field}")
        frame[field] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=list(ALIASES)).reset_index(drop=True)
    if len(frame) < 205:
        raise ValueError(f"Need at least 205 ordered closed candles; got {len(frame)}")

    frame["atr"] = _wilder_atr(frame)
    frame["atr_pct"] = frame["atr"] / frame["close"]
    frame["atr_baseline"] = frame["atr_pct"].rolling(50).mean()
    frame["rvol"] = frame["volume"] / frame["volume"].rolling(20).mean()
    frame["prior_high"] = frame["high"].shift(1).rolling(20).max()
    frame["prior_low"] = frame["low"].shift(1).rolling(20).min()
    frame["expansion"] = frame["atr_pct"] > frame["atr_baseline"]
    frame["breakout"] = (
        (frame["close"] > frame["prior_high"])
        & (frame["rvol"] >= 1.5)
        & frame["expansion"]
    )
    frame["retest"] = (
        (frame["low"] <= frame["prior_high"])
        & (frame["close"] > frame["prior_high"])
        & (frame["close"] > frame["open"])
        & (frame["rvol"] >= 1.0)
    )
    frame["sweep_reclaim"] = (
        (frame["low"] < frame["prior_low"])
        & (frame["close"] > frame["prior_low"])
        & (frame["close"] > frame["open"])
    )
    stops, targets, ratios = [], [], []
    for i in range(len(frame)):
        window = frame.iloc[max(0, i - 119): i + 1]
        if len(window) < 5 or not math.isfinite(float(frame.at[i, "atr"])):
            stops.append(float("nan")); targets.append(float("nan")); ratios.append(float("nan"))
            continue
        result = structural_risk_reward(
            window.rename(columns={"high": "High", "low": "Low"}),
            float(frame.at[i, "close"]),
            float(frame.at[i, "atr"]),
            lookback=120,
        )
        stops.append(result["stop"] if result["stop"] is not None else float("nan"))
        targets.append(result["tp1"] if result["tp1"] is not None else float("nan"))
        ratios.append(result["rr_tp1"] if result["verified"] else 0.0)
    frame["structural_stop"] = stops
    frame["structural_tp1"] = targets
    frame["rr_tp1"] = ratios
    return frame


def compare_export(raw: pd.DataFrame, tolerance: float = 1e-6) -> dict:
    python = calculate_python_contract(raw)
    checks = []
    not_comparable = []
    mappings = {
        "prior_low": "prior_low",
        "atr": "atr",
        "atr_pct": "atr_pct",
        "atr_baseline": "atr_baseline",
        "rvol": "rvol",
        "expansion": "expansion",
        "breakout": "breakout",
        "retest": "retest",
        "sweep_reclaim": "sweep_reclaim",
        "rr_tp1": "rr_tp1",
        "structural_stop": "structural_stop",
        "structural_tp1": "structural_tp1",
    }
    for key, aliases in PINE_FIELDS.items():
        pine_col = _pine_column(raw, aliases)
        if pine_col is None:
            not_comparable.append({"field": key, "reason": "PINE_EXPORT_COLUMN_MISSING"})
            continue
        pine_values = pd.to_numeric(raw[pine_col], errors="coerce").reset_index(drop=True)
        py_values = pd.to_numeric(python[mappings[key]], errors="coerce").reset_index(drop=True)
        valid = pine_values.notna() & py_values.notna()
        if not valid.any():
            not_comparable.append({"field": key, "reason": "NO_OVERLAPPING_NON_NULL_VALUES"})
            continue
        if key in {"expansion", "breakout", "retest", "sweep_reclaim"}:
            mismatch = valid & (pine_values.round().astype("Int64") != py_values.astype("Int64"))
            max_error = None
        else:
            errors = (pine_values[valid] - py_values[valid]).abs()
            mismatch = pd.Series(False, index=python.index)
            mismatch.loc[valid] = errors > tolerance
            max_error = float(errors.max()) if len(errors) else None
        mismatch_count = int(mismatch.sum())
        first = None
        if mismatch_count:
            idx = int(mismatch[mismatch].index[0])
            first = {
                "row": idx,
                "pine": _json_number(pine_values.iloc[idx]),
                "python": _json_number(py_values.iloc[idx]),
            }
        checks.append({
            "field": key,
            "compared_rows": int(valid.sum()),
            "mismatches": mismatch_count,
            "max_abs_error": max_error,
            "first_mismatch": first,
            "passed": mismatch_count == 0,
        })
    passed = sum(1 for item in checks if item["passed"])
    failed = sum(1 for item in checks if not item["passed"])
    return {
        "status": "PASS" if checks and failed == 0 and not not_comparable else "INCOMPLETE_OR_MISMATCH",
        "checks": checks,
        "not_comparable": not_comparable,
        "passed_fields": passed,
        "failed_fields": failed,
        "not_comparable_fields": len(not_comparable),
        "tolerance": tolerance,
        "warning": "This tool checks exported series only. It cannot prove Pine compilation, external-context parity, or strategy performance.",
    }


def _json_number(value):
    return None if pd.isna(value) else float(value)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="TradingView chart-data CSV export")
    parser.add_argument("--tolerance", type=float, default=1e-6)
    parser.add_argument("--output", type=Path, help="Optional JSON report path")
    args = parser.parse_args()
    raw = pd.read_csv(args.csv)
    report = compare_export(raw, tolerance=args.tolerance)
    rendered = json.dumps(report, indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if report["status"] == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
