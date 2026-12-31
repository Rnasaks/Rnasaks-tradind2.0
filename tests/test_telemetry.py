from types import SimpleNamespace

from app.telemetry import capture_event


class FakePostHog:
    def __init__(self):
        self.calls = []

    def capture(self, **kwargs):
        self.calls.append(kwargs)


def test_capture_event_is_noop_when_posthog_is_disabled():
    app = SimpleNamespace(state=SimpleNamespace(posthog=None))
    capture_event(app, "rnasaks_scan_completed", {"candidate_count": 0})


def test_capture_event_uses_service_identity_and_passes_aggregate_properties():
    client = FakePostHog()
    app = SimpleNamespace(state=SimpleNamespace(posthog=client))

    capture_event(
        app,
        "rnasaks_scan_completed",
        {"symbols_scanned": 42, "candidate_count": 0},
    )

    assert len(client.calls) == 1
    assert client.calls[0]["distinct_id"] == "rnasaks-spot-scanner-service"
    assert client.calls[0]["event"] == "rnasaks_scan_completed"
    assert client.calls[0]["properties"] == {"symbols_scanned": 42, "candidate_count": 0}
