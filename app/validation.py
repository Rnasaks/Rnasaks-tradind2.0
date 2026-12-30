"""Walk-forward and untouched holdout release gate for paper strategy research."""
from dataclasses import dataclass

@dataclass
class ValidationReport:
    passed:bool
    train_trades:int
    test_trades:int
    train_expectancy:float
    test_expectancy:float
    test_profit_factor:float
    test_max_drawdown:float
    reasons:list

def _metrics(values):
    wins=[x for x in values if x>0]; losses=[x for x in values if x<0]
    expectancy=sum(values)/len(values) if values else 0.0
    pf=sum(wins)/abs(sum(losses)) if losses else (float("inf") if wins else 0.0)
    equity=peak=1.0; maxdd=0.0
    for pnl in values:
        equity*=1.0+pnl
        peak=max(peak,equity)
        maxdd=max(maxdd,1-equity/peak if peak else 0)
    return expectancy,pf,maxdd

def walk_forward_gate(trade_returns,train_fraction=.7,min_train=30,min_test=20,
                      min_test_expectancy=0.0,min_profit_factor=1.2,max_drawdown=.15):
    """Accept only chronological, net-of-fee returns; untouched test set is the final segment."""
    values=[float(x) for x in trade_returns]
    split=int(len(values)*train_fraction)
    train,test=values[:split],values[split:]
    te,_,_=_metrics(train); oe,pf,dd=_metrics(test)
    reasons=[]
    if len(train)<min_train: reasons.append("INSUFFICIENT_TRAIN_TRADES")
    if len(test)<min_test: reasons.append("INSUFFICIENT_OUT_OF_SAMPLE_TRADES")
    if te<=0: reasons.append("NON_POSITIVE_TRAIN_EXPECTANCY")
    if oe<min_test_expectancy: reasons.append("NON_POSITIVE_OOS_EXPECTANCY")
    if pf<min_profit_factor: reasons.append("OOS_PROFIT_FACTOR_BELOW_THRESHOLD")
    if dd>max_drawdown: reasons.append("OOS_DRAWDOWN_LIMIT_EXCEEDED")
    return ValidationReport(not reasons,len(train),len(test),te,oe,pf,dd,reasons)
