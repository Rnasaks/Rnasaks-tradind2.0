import pandas as pd

from app.market import _eligible_market
from app.scanner import _frame_metrics


def test_market_universe_excludes_stable_and_leveraged_tokens():
    assert _eligible_market("BTC/USDT", {"spot": True, "quote": "USDT", "base": "BTC", "active": True})
    assert not _eligible_market("USDC/USDT", {"spot": True, "quote": "USDT", "base": "USDC", "active": True})
    assert not _eligible_market("BTCUP/USDT", {"spot": True, "quote": "USDT", "base": "BTCUP", "active": True})
    assert not _eligible_market("BTC/USDT", {"spot": False, "quote": "USDT", "base": "BTC", "active": True})


def test_frame_metrics_uses_only_closed_frame_input():
    n = 260
    close = [100 + i * 0.5 for i in range(n)]
    frame = pd.DataFrame({
        "Close": close,
        "High": [x + 1 for x in close],
        "Low": [x - 1 for x in close],
        "Volume": [1000.0] * (n - 1) + [2000.0],
    })
    metrics = _frame_metrics(frame)
    assert metrics["close"] == close[-1]
    assert metrics["ema50"] > metrics["ema200"]
    assert metrics["trend_up"] is True
    assert round(metrics["rvol"], 2) == 1.9
    assert metrics["atr_pct"] > 0


def test_async_scan_uses_one_exchange_and_returns_closed_candle_results(monkeypatch):
    import asyncio
    import time
    import app.scanner as scanner

    class FakeExchange:
        async def load_markets(self):
            return {
                "BTC/USDT": {
                    "spot": True, "quote": "USDT", "base": "BTC", "active": True
                }
            }

        async def fetch_tickers(self):
            return {"BTC/USDT": {"quoteVolume": "1000000"}}

        async def fetch_ohlcv(self, symbol, timeframe, limit):
            from app.market import TIMEFRAME_SECONDS
            duration = TIMEFRAME_SECONDS[timeframe] * 1000
            now = int(time.time() * 1000)
            rows = []
            for i in range(260):
                close = 100.0 + i * 0.25
                opened = now - (261 - i) * duration
                rows.append([
                    opened, close - 0.5, close + 1.0, close - 1.0,
                    close, 1000.0, opened + duration - 1,
                ])
            return rows

        async def close(self):
            self.closed = True

    fake = FakeExchange()
    monkeypatch.setattr(scanner.async_ccxt, "binance", lambda config: fake)
    result = asyncio.run(scanner.scan_universe_async(limit=1, concurrency=2))

    assert len(result) == 1
    assert result[0]["symbol"] == "BTC/USDT"
    assert result[0]["diagnostic_only"] is True
    assert fake.closed is True
