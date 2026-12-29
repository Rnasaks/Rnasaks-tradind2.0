import numpy as np
import pandas as pd

def walk_forward_ema_backtest(close: pd.Series, fee_bps=10, slippage_bps=8,
                              train_fraction=.6, validation_fraction=.2):
    """Simple baseline only; split chronologically. Final holdout is never used for tuning."""
    if len(close)<300: raise ValueError("Need at least 300 observations")
    n=len(close); a=int(n*train_fraction); b=int(n*(train_fraction+validation_fraction))
    if not 0<a<b<n: raise ValueError("Invalid chronological split")
    cost=(fee_bps+slippage_bps)/10000
    def evaluate(series):
        fast=series.ewm(span=50,adjust=False).mean()
        slow=series.ewm(span=200,adjust=False).mean()
        position=(fast>slow).shift(1).fillna(False).astype(float)
        returns=series.pct_change().fillna(0)*position-position.diff().abs().fillna(0)*cost
        equity=(1+returns).cumprod()
        peak=equity.cummax()
        dd=(equity/peak-1).min()
        trades=int(position.diff().abs().fillna(0).sum()/2)
        gains=returns[returns>0].sum(); losses=abs(returns[returns<0].sum())
        return {"return":float(equity.iloc[-1]-1),"max_drawdown":float(dd),
                "profit_factor":float(gains/losses) if losses else None,"trades":trades}
    return {"train":evaluate(close.iloc[:a]),"validation":evaluate(close.iloc[a:b]),
            "holdout":evaluate(close.iloc[b:]),"note":"Research baseline, not an execution simulator or proof of edge."}
