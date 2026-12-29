import hashlib, hmac, time
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from app.config import settings
from app.db import record_event
from app.quant import score_setup, setup_fingerprint

router = APIRouter()

class TradingViewEvent(BaseModel):
    auth: str
    event_id: str
    exchange: str
    ticker: str
    timeframe: str
    event_type: str
    price: float = Field(gt=0)
    atr: float = Field(gt=0)
    rvol: float = Field(ge=0)
    candle_time: int
    received_time: int
    confirmed: bool
    metadata: dict = {}

@router.post("/webhook/tradingview")
def tradingview_webhook(event: TradingViewEvent, x_webhook_signature: str | None = Header(default=None)):
    expected = settings.webhook_secret
    if not expected or expected == "change-me":
        raise HTTPException(503, "Webhook secret is not configured")
    if not hmac.compare_digest(event.auth, expected):
        raise HTTPException(401, "Invalid webhook token")
    now = int(time.time())
    if not event.confirmed: raise HTTPException(422, "Unconfirmed candle rejected")
    if abs(now-event.received_time) > settings.max_webhook_age_seconds:
        raise HTTPException(409, "Stale webhook rejected")
    if event.candle_time > now+30 or event.candle_time < now-86400*10:
        raise HTTPException(422, "Invalid candle timestamp")
    meta = dict(event.metadata)
    meta["confirmed"] = event.confirmed
    result = score_setup(meta, settings.min_confluence_score)
    setup_hash = setup_fingerprint(event.ticker,event.timeframe,event.candle_time,event.event_type)
    accepted = record_event(event.event_id,setup_hash,event.ticker,event.event_type,event.candle_time,now,event.model_dump(exclude={"auth"}),result.total)
    if not accepted: return {"status":"DUPLICATE","score":result.total}
    return {"status":"ACCEPTED" if result.accepted else "REJECTED","score":result.total,
            "components":result.components,"reasons":result.reasons,"setup_hash":setup_hash}
