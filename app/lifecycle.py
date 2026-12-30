from dataclasses import dataclass
from app.db import connect,DATABASE_URL
from app.config import settings

@dataclass
class Levels:
    entry:float
    stop:float
    tp1:float
    tp2:float
    tp3:float

def _run(con,sql,params=()):
    return con.execute(sql.replace("?","%s") if DATABASE_URL else sql,params)

def structural_levels(entry,structural_stop,rr=(1.5,2.5,3.5)):
    if entry<=0 or structural_stop<=0 or structural_stop>=entry:
        raise ValueError("Spot long requires positive structural stop below entry")
    r=entry-structural_stop
    return Levels(entry,structural_stop,entry+r*rr[0],entry+r*rr[1],entry+r*rr[2])

def open_paper_position(setup_hash,symbol,levels,quantity,opened_at):
    if quantity<=0: raise ValueError("quantity must be positive")
    con=connect()
    try:
        _run(con,"""INSERT INTO rnasaks_paper_positions(setup_hash,symbol,entry,stop,tp1,tp2,tp3,quantity,remaining,state,opened_at)
          VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(setup_hash) DO NOTHING""",
          (setup_hash,symbol,levels.entry,levels.stop,levels.tp1,levels.tp2,levels.tp3,quantity,quantity,"OPEN",opened_at))
        con.commit()
    finally: con.close()

def mark_paper_positions(symbol,price,now):
    con=connect(); out=[]
    fee=settings.taker_fee_bps/10000
    friction=(settings.slippage_bps+settings.spread_bps)/10000
    try:
        rows=_run(con,"SELECT * FROM rnasaks_paper_positions WHERE symbol=? AND state='OPEN'",(symbol,)).fetchall()
        for p in rows:
            mfe=max(p["mfe"],(price-p["entry"])/p["entry"])
            mae=min(p["mae"],(price-p["entry"])/p["entry"])
            remaining=float(p["remaining"]); stop=float(p["stop"]); state="OPEN"; event=None
            realized=float(p["realized_pnl"] or 0)
            if price<=stop:
                tranche=remaining; remaining=0; state="CLOSED"; event="SL_INVALIDATED"
            elif price>=p["tp3"]:
                tranche=remaining; remaining=0; state="CLOSED"; event="TP3_HIT"
            elif price>=p["tp2"] and remaining>p["quantity"]*.34:
                tranche=remaining-p["quantity"]*.34; remaining=p["quantity"]*.34; event="TP2_HIT"
            elif price>=p["tp1"] and remaining>p["quantity"]*.67:
                tranche=remaining-p["quantity"]*.67; remaining=p["quantity"]*.67
                stop=p["entry"]; event="TP1_HIT"
            else:
                tranche=0
            if tranche:
                net_per_unit=price-float(p["entry"])-float(p["entry"])*(fee+friction)-price*fee
                realized+=tranche*net_per_unit
            _run(con,"UPDATE rnasaks_paper_positions SET remaining=?,stop=?,state=?,mfe=?,mae=?,realized_pnl=? WHERE id=?",
                 (remaining,stop,state,mfe,mae,realized,p["id"]))
            if event: out.append({"event":event,"symbol":symbol,"price":price,"remaining":remaining,"realized_pnl":realized})
        con.commit()
        return out
    finally: con.close()

def manual_exit_paper_positions(symbol,price,now):
    """Close all open paper positions for a symbol at the supplied observed price."""
    con=connect(); out=[]
    fee=settings.taker_fee_bps/10000
    friction=(settings.slippage_bps+settings.spread_bps)/10000
    try:
        rows=_run(con,"SELECT * FROM rnasaks_paper_positions WHERE symbol=? AND state='OPEN'",(symbol,)).fetchall()
        for p in rows:
            remaining=float(p["remaining"])
            net_per_unit=float(price)-float(p["entry"])-float(p["entry"])*(fee+friction)-float(price)*fee
            realized=float(p["realized_pnl"] or 0)+remaining*net_per_unit
            _run(con,"UPDATE rnasaks_paper_positions SET remaining=0,state='CLOSED',mfe=?,mae=?,realized_pnl=? WHERE id=?",
                 (max(float(p["mfe"]), (float(price)-float(p["entry"]))/float(p["entry"])),
                  min(float(p["mae"]), (float(price)-float(p["entry"]))/float(p["entry"])),realized,p["id"]))
            out.append({"event":"MANUAL_EXIT","symbol":symbol,"price":float(price),"realized_pnl":realized})
        con.commit()
        return out
    finally: con.close()
