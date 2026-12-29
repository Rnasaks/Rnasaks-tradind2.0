from dataclasses import dataclass
from app.db import connect, DATABASE_URL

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
        _run(con,"""INSERT INTO paper_positions(setup_hash,symbol,entry,stop,tp1,tp2,tp3,quantity,remaining,state,opened_at)
          VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(setup_hash) DO NOTHING""",
          (setup_hash,symbol,levels.entry,levels.stop,levels.tp1,levels.tp2,levels.tp3,quantity,quantity,"OPEN",opened_at))
        con.commit()
    finally: con.close()

def mark_paper_positions(symbol,price,now):
    con=connect(); out=[]
    try:
        rows=_run(con,"SELECT * FROM paper_positions WHERE symbol=? AND state='OPEN'",(symbol,)).fetchall()
        for p in rows:
            mfe=max(p["mfe"],(price-p["entry"])/p["entry"])
            mae=min(p["mae"],(price-p["entry"])/p["entry"])
            remaining=p["remaining"]; stop=p["stop"]; state="OPEN"; event=None
            if price<=stop: remaining=0; state="CLOSED"; event="SL_INVALIDATED"
            elif price>=p["tp3"]: remaining=0; state="CLOSED"; event="TP3_HIT"
            elif price>=p["tp2"] and remaining>p["quantity"]*.34: remaining=p["quantity"]*.34; event="TP2_HIT"
            elif price>=p["tp1"] and remaining>p["quantity"]*.67: remaining=p["quantity"]*.67; stop=p["entry"]; event="TP1_HIT"
            _run(con,"UPDATE paper_positions SET remaining=?,stop=?,state=?,mfe=?,mae=? WHERE id=?",
                 (remaining,stop,state,mfe,mae,p["id"]))
            if event: out.append({"event":event,"symbol":symbol,"price":price,"remaining":remaining})
        con.commit()
        return out
    finally: con.close()
