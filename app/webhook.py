import hmac,time
from fastapi import APIRouter,HTTPException
from pydantic import BaseModel,Field
from app.config import settings
from app.db import record_event
from app.quant import score_setup,setup_fingerprint
from app.market import crosscheck_tv_close
from app.notifications import send_setup_alert,send_lifecycle,send_text
from app.portfolio import create_paper_entry
from app.lifecycle import mark_paper_positions

router=APIRouter()

class TradingViewEvent(BaseModel):
    auth:str
    event_id:str
    exchange:str
    ticker:str
    timeframe:str
    event_type:str
    price:float=Field(gt=0)
    atr:float=Field(gt=0)
    rvol:float=Field(ge=0)
    candle_time:int
    received_time:int
    confirmed:bool
    metadata:dict={}

@router.post("/webhook/tradingview")
def tradingview_webhook(event:TradingViewEvent):
    expected=settings.webhook_secret
    if not expected or not hmac.compare_digest(event.auth,expected): raise HTTPException(401,"Invalid webhook token")
    now=int(time.time())
    if not event.confirmed: raise HTTPException(422,"Unconfirmed candle rejected")
    if abs(now-event.received_time)>settings.max_webhook_age_seconds: raise HTTPException(409,"Stale webhook rejected")
    if abs(event.received_time-event.candle_time)>settings.max_webhook_age_seconds: raise HTTPException(409,"Delayed candle event rejected")
    if event.exchange.upper()!="BINANCE": raise HTTPException(422,"Only Binance Spot alerts accepted")
    if event.timeframe not in {"15","60"}: raise HTTPException(422,"Only 15m and 1h execution alerts accepted")
    try: crosscheck_tv_close(event.ticker,event.timeframe,event.candle_time,event.price)
    except Exception as exc: raise HTTPException(409,f"Public OHLCV cross-check failed: {exc}")
    meta=dict(event.metadata); meta["confirmed"]=event.confirmed
    result=score_setup(meta,settings.min_confluence_score)
    setup_id=str(meta.get("setup_id") or f"{event.ticker}-{event.timeframe}-{event.candle_time}")[:180]\n    setup_hash=setup_fingerprint(event.ticker,event.timeframe,int.from_bytes(setup_id.encode()[:8].ljust(8,b"\\0"),"big"),"SETUP")
    accepted=record_event(event.event_id,setup_hash,event.ticker,event.event_type,event.candle_time,now,
      event.model_dump(exclude={"auth"}),result.total)
    if not accepted: return {"status":"DUPLICATE_OR_COOLDOWN","score":result.total}
    if event.event_type=="SETUP_READY" and result.accepted:
        notification=send_setup_alert(event,result.total,result.components,setup_hash)
    elif event.event_type in {"ENTRY_TRIGGERED","TP1_HIT","TP2_HIT","TP3_HIT","SL_INVALIDATED","MANUAL_EXIT"}:
        notification=send_lifecycle(event.event_type,event.ticker,event.timeframe,event.price,setup_hash)
    else: notification={"sent":False,"reason":"rejected_or_unsupported_event"}
    return {"status":"ACCEPTED" if result.accepted else "REJECTED","score":result.total,
      "components":result.components,"reasons":result.reasons,"setup_hash":setup_hash,"telegram":notification}
