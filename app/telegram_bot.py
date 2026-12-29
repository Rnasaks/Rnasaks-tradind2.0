import os, sqlite3
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from app.config import settings
from app.db import connect

def authorized(update):
    allowed=settings.telegram_chat_id
    return bool(allowed and str(update.effective_chat.id)==str(allowed))

async def reply(update,text):
    if authorized(update): await update.message.reply_text(text)
    else: await update.message.reply_text("Unauthorized chat.")

async def start(update:Update,context:ContextTypes.DEFAULT_TYPE):
    await reply(update,"RNASAKS Spot Intelligence | ANALYSIS-ONLY\n/status /signals /perf /pause /resume /tune")

async def status(update,context):
    con=connect()
    n=con.execute("select count(*) from events").fetchone()[0]
    p=con.execute("select count(*) from paper_positions where state='OPEN'").fetchone()[0]
    con.close()
    await reply(update,f"Mode: STRICT_ANALYSIS_ONLY\nEvents: {n}\nPaper positions: {p}\nLive execution: DISABLED")

async def signals(update,context):
    con=connect()
    rows=con.execute("select symbol,event_type,score,status from events order by id desc limit 10").fetchall()
    con.close()
    await reply(update,"Recent events:\n"+("\n".join(f"{r['symbol']} {r['event_type']} score={r['score']} {r['status']}" for r in rows) or "None"))

async def perf(update,context):
    con=connect()
    rows=con.execute("select entry,stop,quantity,remaining,state from paper_positions").fetchall()
    con.close()
    await reply(update,f"Paper lifecycle records: {len(rows)}\nClosed-trade performance is not yet certified; use walk-forward research report.")

async def pause(update,context):
    con=connect(); con.execute("insert or replace into kv(key,value) values('paused','true')"); con.commit(); con.close()
    await reply(update,"Scanner paused. No exchange execution exists.")

async def resume(update,context):
    con=connect(); con.execute("insert or replace into kv(key,value) values('paused','false')"); con.commit(); con.close()
    await reply(update,"Scanner resumed. Analysis-only mode remains enforced.")

async def tune(update,context):
    await reply(update,"Runtime tuning is disabled in this build. Change reviewed environment settings and redeploy; no chat-based threshold mutation.")

def run():
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        raise RuntimeError("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID")
    app=Application.builder().token(settings.telegram_bot_token).build()
    for cmd,fn in [("start",start),("status",status),("signals",signals),("perf",perf),("pause",pause),("resume",resume),("tune",tune)]:
        app.add_handler(CommandHandler(cmd,fn))
    app.run_polling()

if __name__=="__main__": run()
