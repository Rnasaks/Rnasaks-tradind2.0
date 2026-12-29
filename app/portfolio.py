import os,time
from app.db import connect,DATABASE_URL
from app.risk import size_spot_position
from app.lifecycle import Levels,structural_levels,open_paper_position
from app.config import settings

L1_CLUSTER={"BTC","ETH","BNB","SOL","ADA","AVAX","DOT","NEAR","SUI","APT","ATOM","SEI","TIA"}
def base_asset(symbol): return symbol.replace("/USDT","").replace("USDT","")
def cluster(symbol):
    base=base_asset(symbol)
    return "L1" if base in L1_CLUSTER else base

def _run(con,sql,params=()):
    return con.execute(sql.replace("?","%s") if DATABASE_URL else sql,params)

def create_paper_entry(setup_hash,event):
    con=connect()
    try:
        rows=_run(con,"SELECT symbol,entry,remaining FROM rnasaks_paper_positions WHERE state='OPEN'").fetchall()
        if len(rows)>=settings.max_open_rnasaks_paper_positions:
            return {"created":False,"reason":"MAX_CONCURRENT_POSITIONS"}
        if any(r["symbol"]==event.ticker for r in rows):
            return {"created":False,"reason":"SYMBOL_ALREADY_OPEN"}
        base=base_asset(event.ticker)
        stop=float(event.metadata.get("structural_stop",event.price-1.5*event.atr))
        if stop<=0 or stop>=event.price:
            return {"created":False,"reason":"INVALID_STRUCTURAL_STOP"}
        equity=float(settings.paper_equity_usdt)
        deployed=sum(float(r["entry"])*float(r["remaining"]) for r in rows)
        available=max(0,equity-deployed)
        same_cluster=sum(1 for r in rows if cluster(r["symbol"])==cluster(event.ticker))
        if cluster(event.ticker)=="L1" and same_cluster>=2:
            return {"created":False,"reason":"CORRELATED_CLUSTER_CAP"}
        vol_scale=.5 if event.atr/event.price>.04 else 1.0
        corr_scale=.5 if same_cluster else 1.0
        plan=size_spot_position(equity,available,event.price,stop,
          base_risk=settings.risk_fraction,vol_scale=vol_scale,
          correlation_scale=corr_scale,drawdown_scale=1.0,
          cash_buffer=settings.cash_buffer_fraction,
          fee_bps=settings.taker_fee_bps,slippage_bps=settings.slippage_bps,
          spread_bps=settings.spread_bps)
        if plan.quantity<=0: return {"created":False,"reason":"INSUFFICIENT_SPENDABLE_CASH"}
        fallback=structural_levels(event.price,stop)
        levels=Levels(event.price,stop,float(event.metadata.get("target1",fallback.tp1)),
                      float(event.metadata.get("target2",fallback.tp2)),float(event.metadata.get("target3",fallback.tp3)))
        open_paper_position(setup_hash,event.ticker,levels,plan.quantity,int(time.time()))
        return {"created":True,"quantity":plan.quantity,"notional":plan.notional,
                "risk_cash":plan.risk_cash,"risk_fraction":plan.risk_fraction,
                "cash_buffer_fraction":settings.cash_buffer_fraction}
    finally: con.close()
