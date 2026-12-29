from dataclasses import dataclass
from app.db import connect

@dataclass
class Levels:
    entry: float
    stop: float
    tp1: float
    tp2: float
    tp3: float

def structural_levels(entry: float, structural_stop: float, rr=(1.5,2.5,3.5)) -> Levels:
    if entry<=0 or structural_stop<=0 or structural_stop>=entry:
        raise ValueError("Spot long requires positive structural stop below entry")
    r=entry-structural_stop
    return Levels(entry,structural_stop,entry+r*rr[0],entry+r*rr[1],entry+r*rr[2])

def open_paper_position(setup_hash,symbol,levels,quantity,opened_at):
    if quantity<=0: raise ValueError("quantity must be positive")
    con=connect()
    try:
        con.execute("""INSERT INTO paper_positions(setup_hash,symbol,entry,stop,tp1,tp2,tp3,quantity,remaining,state,opened_at)
          VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
          (setup_hash,symbol,levels.entry,levels.stop,levels.tp1,levels.tp2,levels.tp3,quantity,quantity,"OPEN",opened_at))
        con.commit()
    finally: con.close()

def mark_paper_positions(symbol,price,now):
    """Price-triggered paper state machine. Conservative stop-first ordering on ambiguous bars is external."""
    con=connect(); out=[]
    try:
        rows=con.execute("SELECT * FROM paper_positions WHERE symbol=? AND state='OPEN'",(symbol,)).fetchall()
        for p in rows:
            mfe=max(p["mfe"],(price-p["entry"])/p["entry"])
            mae=min(p["mae"],(price-p["entry"])/p["entry"])
            remaining=p["remaining"]; stop=p["stop"]; state="OPEN"; event=None
            if price<=stop:
                remaining=0; state="CLOSED"; event="SL_INVALIDATED"
            elif price>=p["tp3"]:
                remaining=0; state="CLOSED"; event="TP3_HIT"
            elif price>=p["tp2"] and remaining>p["quantity"]*.34:
                remaining=p["quantity"]*.34; event="TP2_HIT"
            elif price>=p["tp1"] and remaining>p["quantity"]*.67:
                remaining=p["quantity"]*.67; stop=p["entry"]; event="TP1_HIT"
            con.execute("UPDATE paper_positions SET remaining=?,stop=?,state=?,mfe=?,mae=? WHERE id=?",
                        (remaining,stop,state,mfe,mae,p["id"]))
            if event: out.append({"event":event,"symbol":symbol,"price":price,"remaining":remaining})
        con.commit()
        return out
    finally: con.close()
