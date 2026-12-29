from dataclasses import dataclass

@dataclass
class RiskPlan:
    quantity: float
    risk_cash: float
    notional: float
    cash_required: float
    risk_fraction: float

def size_spot_position(equity: float, available_cash: float, entry: float, stop: float,
                       base_risk: float=.005, vol_scale: float=1.0,
                       correlation_scale: float=1.0, drawdown_scale: float=1.0,
                       cash_buffer: float=.30, fee_bps: float=10,
                       slippage_bps: float=8, spread_bps: float=5) -> RiskPlan:
    if min(equity, available_cash, entry, stop) <= 0 or stop >= entry:
        raise ValueError("Invalid long spot risk inputs")
    fraction = min(.01, base_risk) * min(1,vol_scale) * min(1,correlation_scale) * min(1,drawdown_scale)
    risk_cash = equity * fraction
    per_unit_loss = entry-stop + entry*(fee_bps+slippage_bps+spread_bps)/10000 + stop*fee_bps/10000
    qty_risk = risk_cash / per_unit_loss
    spendable = max(0, available_cash-equity*cash_buffer)
    qty_cash = spendable / (entry*(1+(fee_bps+slippage_bps+spread_bps)/10000))
    qty = max(0, min(qty_risk, qty_cash))
    notional = qty*entry
    return RiskPlan(qty, qty*per_unit_loss, notional,
                    notional*(1+(fee_bps+slippage_bps+spread_bps)/10000), fraction)
