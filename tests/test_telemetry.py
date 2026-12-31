import asyncio
from types import SimpleNamespace

from app.telemetry import capture_event


class FakePostHog:
    def __init__(self):
        self.calls = []

    async def capture_immediate(self, **kwargs):
        self.calls.append(kwargs)


def test_capture_event_is_noop_when_posthog_is_disabled():
    app = SimpleNamespace(state=SimpleNamespace(posthog=None))
    assert asyncio.run(capture_event(app, "rnasaks_scan_completed", {"candidate_count": 0})) is False


def test_capture_event_waits_for_delivery_and_uses_service_identity():
    client = FakePostHog()
    app = SimpleNamespace(state=SimpleNamespace(posthog=client))

    delivered = asyncio.run(
        capture_event(app, "rnasaks_scan_completed", {"symbols_scanned": 42, "candidate_count": 0})
    )

    assert delivered is True
    assert len(client.calls) == 1
    assert client.calls[0]["distinct_id"] == "rnasaks-spot-scanner-service"
    assert client.calls[0]["event"] == "rnasaks_scan_completed"
    assert client.calls[0]["properties"] == {"symbols_scanned": 42, "candidate_count": 0}


def test_capture_event_handles_delivery_failure():
    class FailingPostHog:
        async def capture_immediate(self, **kwargs):
            raise RuntimeError("network unavailable")

    app = SimpleNamespace(state=SimpleNamespace(posthog=FailingPostHog()))
    assert asyncio.run(capture_event(app, "rnasaks_telegram_command", {"command": "status"})) is False
