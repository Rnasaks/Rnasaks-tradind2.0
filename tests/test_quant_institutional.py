from app.quant import score_setup

def good_meta():
    return {"confirmed":True,"htf_aligned":True,"rr_tp1":2.0,
      "trend_structure":1,"liquidity_retest":1,"volume_proxy":1,
      "volatility":1,"risk_reward":1,"dominance_context_status":"VERIFIED",
      "funding_oi_context_status":"VERIFIED","news_context_status":"UNVERIFIED"}

def test_weighted_score_and_acceptance():
    result=score_setup(good_meta(),78)
    assert result.total==100
    assert result.accepted is True
    assert result.warnings==["NEWS_UNLOCK_CONTEXT_UNVERIFIED"]

def test_rr_gate_rejects_even_high_score():
    meta=good_meta(); meta["rr_tp1"]=1.49
    result=score_setup(meta,78)
    assert not result.accepted
    assert "RR_TP1_BELOW_1_5" in result.reasons

def test_unverified_dominance_or_funding_rejects():
    meta=good_meta(); meta["funding_oi_context_status"]="UNVERIFIED"
    result=score_setup(meta,78)
    assert not result.accepted
    assert any("CONTEXT_UNVERIFIED" in x for x in result.reasons)
