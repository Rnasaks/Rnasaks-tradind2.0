import httpx
from urllib.parse import quote
from app.config import settings

def tradingview_url(exchange,ticker):
    return "https://www.tradingview.com/chart/?symbol="+quote(f"{exchange}:{ticker}",safe="")

def send_text(text,keyboard=None):
    if not settings.telegram_bot_token or not settings.telegram_target_chat_id: return {"sent":False,"reason":"telegram_not_configured"}
    payload={"chat_id":settings.telegram_target_chat_id,"text":text,"parse_mode":"HTML","disable_web_page_preview":True}
    if keyboard: payload["reply_markup"]={"inline_keyboard":keyboard}
    r=httpx.post(f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",json=payload,timeout=15)
    r.raise_for_status()
    return {"sent":True}

def send_setup_alert(event,score,components,setup_hash):
    url=tradingview_url(event.exchange,event.ticker)
    text=(f"<b>RNASAKS | SPOT SETUP READY</b>\nPair: <code>{event.ticker}</code> | TF: {event.timeframe}\n"
          f"Price: <code>{event.price:g}</code> | ATR: <code>{event.atr:g}</code> | RVOL: <code>{event.rvol:.2f}</code>\n"
          f"Confluence: <b>{score}/100</b> (rule score, not win probability)\n"
          f"Waiting for confirmed entry trigger. No order placed.\nSetup: <code>{setup_hash[:16]}</code>")
    keyboard=[[{"text":"Open TradingView Chart","url":url}]]
    if not settings.telegram_bot_token or not settings.telegram_target_chat_id: return {"sent":False}
    try:
        from app.charts import render_setup_chart
        stop=float(event.metadata.get("structural_stop",event.price-1.5*event.atr))
        risk=max(event.price-stop,event.atr)
        path=render_setup_chart(event.ticker,{"15":"15m","60":"1h"}.get(str(event.timeframe),event.timeframe),event.price,stop,
            event.price+1.5*risk,event.price+2.5*risk,event.price+3.5*risk,score,output="/tmp/rnasaks-charts")
        with open(path,"rb") as img:
            files={"photo":("setup.png",img,"image/png")}
            data={"chat_id":settings.telegram_target_chat_id,"caption":text[:1000],"parse_mode":"HTML",
                  "reply_markup":__import__("json").dumps({"inline_keyboard":keyboard})}
            response=httpx.post(f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendPhoto",
                                data=data,files=files,timeout=25)
            response.raise_for_status()
        return {"sent":True,"chart":True}
    except Exception:
        return send_text(text,keyboard)

def send_lifecycle(event_type,symbol,timeframe,price,setup_hash):
    labels={"ENTRY_TRIGGERED":"PAPER ENTRY TRIGGERED","TP1_HIT":"TP1 HIT — PAPER TRIM / BE STOP",
      "TP2_HIT":"TP2 HIT — PAPER POSITION REDUCED","TP3_HIT":"TP3 HIT — PAPER POSITION CLOSED",
      "SL_INVALIDATED":"STRUCTURAL INVALIDATION — PAPER CLOSE","MANUAL_EXIT":"MANUAL PAPER EXIT"}
    text=f"<b>RNASAKS | {labels.get(event_type,event_type)}</b>\n{symbol} | {timeframe}\nPrice: <code>{price:g}</code>\nPaper simulation only; no exchange order."
    return send_text(text,[[{"text":"Open TradingView Chart","url":tradingview_url("BINANCE",symbol)}]])
