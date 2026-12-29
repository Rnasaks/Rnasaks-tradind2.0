from app.quant import score_setup
from app.risk import size_spot_position

def test_score_rejects_unconfirmed():
    s=score_setup({"confirmed":False,"htf_aligned":True,"rr_tp1":2,
      "trend_structure":1,"liquidity_retest":1,"volume_proxy":1,"volatility":1,"risk_reward":1})
    assert not s.accepted
    assert "CANDLE_NOT_CONFIRMED" in s.reasons

def test_score_hard_rejects_rr():
    s=score_setup({"confirmed":True,"htf_aligned":True,"rr_tp1":1.2,
      "trend_structure":1,"liquidity_retest":1,"volume_proxy":1,"volatility":1,"risk_reward":1})
    assert not s.accepted

def test_spot_sizing_respects_cash_buffer():
    p=size_spot_position(10000,10000,100,95)
    assert p.cash_required <= 7000.01
    assert p.quantity >= 0
