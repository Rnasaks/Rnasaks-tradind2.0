import json,os,sqlite3
from pathlib import Path
from app.config import settings

DATABASE_URL=os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or os.getenv("NEON_DATABASE_URL")

def connect():
    if DATABASE_URL:
        import psycopg
        from psycopg.rows import dict_row
        con=psycopg.connect(DATABASE_URL,row_factory=dict_row,connect_timeout=8)
        with con.cursor() as cur:
            cur.execute("""CREATE TABLE IF NOT EXISTS rnasaks_events(
              id BIGSERIAL PRIMARY KEY,event_id TEXT UNIQUE,setup_hash TEXT,symbol TEXT,event_type TEXT,
              candle_time BIGINT,received_at BIGINT,payload TEXT,score INTEGER,status TEXT DEFAULT 'RECEIVED')""")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_rnasaks_events_setup_time ON rnasaks_events(setup_hash,received_at)")
            cur.execute("""CREATE TABLE IF NOT EXISTS rnasaks_paper_positions(
              id BIGSERIAL PRIMARY KEY,setup_hash TEXT UNIQUE,symbol TEXT,entry DOUBLE PRECISION,stop DOUBLE PRECISION,
              tp1 DOUBLE PRECISION,tp2 DOUBLE PRECISION,tp3 DOUBLE PRECISION,quantity DOUBLE PRECISION,
              remaining DOUBLE PRECISION,state TEXT,opened_at BIGINT,mfe DOUBLE PRECISION DEFAULT 0,
              mae DOUBLE PRECISION DEFAULT 0,realized_pnl DOUBLE PRECISION DEFAULT 0)""")
            cur.execute("ALTER TABLE rnasaks_paper_positions ADD COLUMN IF NOT EXISTS realized_pnl DOUBLE PRECISION DEFAULT 0")
            cur.execute("CREATE TABLE IF NOT EXISTS rnasaks_kv(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
        con.commit()
        return con
    if os.getenv("VERCEL")=="1":
        raise RuntimeError("DATABASE_URL is required on Vercel; SQLite is not persistent")
    Path(settings.database_path).parent.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(settings.database_path,timeout=20)
    con.row_factory=sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("""CREATE TABLE IF NOT EXISTS rnasaks_events(
      id INTEGER PRIMARY KEY,event_id TEXT UNIQUE,setup_hash TEXT,symbol TEXT,event_type TEXT,
      candle_time INTEGER,received_at INTEGER,payload TEXT,score INTEGER,status TEXT DEFAULT 'RECEIVED')""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_rnasaks_events_setup_time ON rnasaks_events(setup_hash,received_at)")
    con.execute("""CREATE TABLE IF NOT EXISTS rnasaks_paper_positions(
      id INTEGER PRIMARY KEY,setup_hash TEXT UNIQUE,symbol TEXT,entry REAL,stop REAL,tp1 REAL,tp2 REAL,tp3 REAL,
      quantity REAL,remaining REAL,state TEXT,opened_at INTEGER,mfe REAL DEFAULT 0,mae REAL DEFAULT 0,
      realized_pnl REAL DEFAULT 0)""")
    cols={r[1] for r in con.execute("PRAGMA table_info(rnasaks_paper_positions)").fetchall()}
    if "realized_pnl" not in cols: con.execute("ALTER TABLE rnasaks_paper_positions ADD COLUMN realized_pnl REAL DEFAULT 0")
    con.execute("CREATE TABLE IF NOT EXISTS rnasaks_kv(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
    con.commit()
    return con

def record_event(event_id,setup_hash,symbol,event_type,candle_time,received_at,payload,score,status="RECEIVED",cooldown_seconds=21600):
    con=connect()
    try:
        if DATABASE_URL:
            with con.cursor() as cur:
                if event_type in {"SETUP_READY","ENTRY_TRIGGERED"}:
                    cur.execute("SELECT value FROM rnasaks_kv WHERE key='paused'")
                    paused=cur.fetchone()
                    if paused and paused["value"]=="true": return False
                if event_type=="SETUP_READY":
                    cur.execute("""SELECT 1 FROM rnasaks_events WHERE setup_hash=%s AND event_type='SETUP_READY'
                      AND received_at >= %s LIMIT 1""",(setup_hash,received_at-cooldown_seconds))
                    if cur.fetchone(): return False
                cur.execute("""INSERT INTO rnasaks_events(event_id,setup_hash,symbol,event_type,candle_time,received_at,payload,score,status)
                  VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(event_id) DO NOTHING""",
                  (event_id,setup_hash,symbol,event_type,candle_time,received_at,json.dumps(payload),score,status))
                inserted=cur.rowcount==1
            con.commit()
            return inserted
        if event_type in {"SETUP_READY","ENTRY_TRIGGERED"}:
            paused=con.execute("SELECT value FROM rnasaks_kv WHERE key='paused'").fetchone()
            if paused and paused["value"]=="true": return False
        if event_type=="SETUP_READY":
            recent=con.execute("""SELECT 1 FROM rnasaks_events WHERE setup_hash=? AND event_type='SETUP_READY'
              AND received_at>=? LIMIT 1""",(setup_hash,received_at-cooldown_seconds)).fetchone()
            if recent: return False
        con.execute("""INSERT INTO rnasaks_events(event_id,setup_hash,symbol,event_type,candle_time,received_at,payload,score,status)
          VALUES(?,?,?,?,?,?,?,?,?)""",(event_id,setup_hash,symbol,event_type,candle_time,received_at,json.dumps(payload),score,status))
        con.commit()
        return True
    except Exception as exc:
        if exc.__class__.__name__=="IntegrityError": return False
        raise
    finally: con.close()

def setup_is_approved(setup_hash,threshold):
    con=connect()
    try:
        if DATABASE_URL:
            row=con.execute("""SELECT 1 FROM rnasaks_events WHERE setup_hash=%s AND event_type='SETUP_READY'
              AND status='APPROVED' AND score >= %s LIMIT 1""",(setup_hash,threshold)).fetchone()
        else:
            row=con.execute("""SELECT 1 FROM rnasaks_events WHERE setup_hash=? AND event_type='SETUP_READY'
              AND status='APPROVED' AND score >= ? LIMIT 1""",(setup_hash,threshold)).fetchone()
        return row is not None
    finally: con.close()
