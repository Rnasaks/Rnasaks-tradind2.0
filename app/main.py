import os
from fastapi import FastAPI, Header, HTTPException, Request
from app.webhook import router
from app.db import connect
from app.config import settings
from app.scanner import scan_universe

app=FastAPI(title="RNASAKS Spot Intelligence",version="1.0.0")
app.include_router(router)

@app.get("/")
def root():
    return {"name":"RNASAKS Spot Intelligence","mode":"STRICT_ANALYSIS_ONLY",
            "database":"Neon PostgreSQL required on Vercel","execution":False}

@app.on_event("startup")
def startup():
    con=connect(); con.close()

@app.get("/health")
def health():
    return {"status":"ok","mode":"STRICT_ANALYSIS_ONLY","execution":False}

@app.get("/cron/scan")
def cron_scan(authorization:str|None=Header(default=None)):
    secret=settings.cron_secret
    if not secret or authorization!=f"Bearer {secret}": raise HTTPException(401,"Unauthorized cron request")
    rows=scan_universe(settings.scan_top_n)
    candidates=[r for r in rows if r["htf_bias"] and r["range_breakout"]]
    return {"status":"completed","symbols_scanned":len(rows),"candidates":candidates[:20]}

@app.post("/telegram/webhook")
async def telegram_webhook(request:Request,x_telegram_bot_api_secret_token:str|None=Header(default=None)):
    if not settings.telegram_webhook_secret or x_telegram_bot_api_secret_token!=settings.telegram_webhook_secret:
        raise HTTPException(401,"Invalid Telegram webhook secret")
    update=await request.json()
    message=update.get("message") or update.get("edited_message") or {}
    chat=message.get("chat",{})
    incoming=(message.get("text") or "").strip()
    if str(chat.get("id"))!=str(settings.telegram_chat_id): raise HTTPException(403,"Unauthorized Telegram chat")
    cmd=incoming.split()[0].split("@")[0].lower() if incoming else ""
    con=connect()
    try:
        if cmd=="/start":
            answer="RNASAKS Spot Intelligence\nAnalysis-only | Cash Spot | No exchange execution\n/status /signals /perf /pause /resume /tune"
        elif cmd=="/status":
            total=con.execute("SELECT COUNT(*) AS n FROM events").fetchone()["n"]
            opened=con.execute("SELECT COUNT(*) AS n FROM paper_positions WHERE state='OPEN'").fetchone()["n"]
            answer=f"Mode: STRICT_ANALYSIS_ONLY\nEvents: {total}\nOpen paper positions: {opened}\nLive execution: DISABLED"
        elif cmd=="/signals":
            rows=con.execute("SELECT symbol,event_type,score,status FROM events ORDER BY id DESC LIMIT 10").fetchall()
            answer="Recent events:\n"+("\n".join(f"{r['symbol']} {r['event_type']} score={r['score']}" for r in rows) or "None")
        elif cmd=="/perf":
            answer="Performance metrics are not certified yet. Full fee-aware walk-forward validation and closed-trade reconciliation are required."
        elif cmd in {"/pause","/resume"}:
            value="true" if cmd=="/pause" else "false"
            if os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or os.getenv("NEON_DATABASE_URL"):
                con.execute("INSERT INTO kv(key,value) VALUES('paused',%s) ON CONFLICT(key) DO UPDATE SET value=EXCLUDED.value",(value,))
            else: con.execute("INSERT OR REPLACE INTO kv(key,value) VALUES(?,?)",( "paused",value))
            con.commit(); answer="Scanner paused." if value=="true" else "Scanner resumed. Analysis-only remains enforced."
        elif cmd=="/tune":
            answer="Runtime tuning is locked. Change reviewed Vercel environment variables and redeploy."
        else: answer="Unknown command. Use /status /signals /perf /pause /resume /tune"
    finally: con.close()
    import httpx
    httpx.post(f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
               json={"chat_id":settings.telegram_chat_id,"text":answer},timeout=10).raise_for_status()
    return {"ok":True}
