import json, sqlite3
from pathlib import Path
from contextlib import contextmanager
from app.config import settings

def connect():
    Path(settings.database_path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(settings.database_path, timeout=20)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("""CREATE TABLE IF NOT EXISTS events(
      id INTEGER PRIMARY KEY, event_id TEXT UNIQUE, setup_hash TEXT, symbol TEXT,
      event_type TEXT, candle_time INTEGER, received_at INTEGER, payload TEXT,
      score INTEGER, status TEXT DEFAULT 'RECEIVED')""")
    con.execute("""CREATE TABLE IF NOT EXISTS paper_positions(
      id INTEGER PRIMARY KEY, setup_hash TEXT UNIQUE, symbol TEXT, entry REAL, stop REAL,
      tp1 REAL, tp2 REAL, tp3 REAL, quantity REAL, remaining REAL, state TEXT,
      opened_at INTEGER, mfe REAL DEFAULT 0, mae REAL DEFAULT 0)""")
    con.execute("""CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT NOT NULL)""")
    con.commit()
    return con

def record_event(event_id, setup_hash, symbol, event_type, candle_time, received_at, payload, score):
    con = connect()
    try:
        con.execute("INSERT INTO events(event_id,setup_hash,symbol,event_type,candle_time,received_at,payload,score) VALUES(?,?,?,?,?,?,?,?)",
          (event_id,setup_hash,symbol,event_type,candle_time,received_at,json.dumps(payload),score))
        con.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally: con.close()
