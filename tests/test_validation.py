from app.validation import walk_forward_gate

def test_walk_forward_requires_enough_oos_samples():
    report=walk_forward_gate([.01]*20)
    assert not report.passed
    assert "INSUFFICIENT_OUT_OF_SAMPLE_TRADES" in report.reasons

def test_walk_forward_rejects_negative_oos_expectancy():
    report=walk_forward_gate([.02]*35+[-.01]*15,min_train=30,min_test=10)
    assert not report.passed
    assert "NON_POSITIVE_OOS_EXPECTANCY" in report.reasons
