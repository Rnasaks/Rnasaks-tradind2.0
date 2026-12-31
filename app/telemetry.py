"""Privacy-conscious, optional PostHog telemetry for scanner operations."""
import logging
import os

from fastapi import FastAPI

logger = logging.getLogger(__name__)


def configure_posthog(app: FastAPI) -> None:
    @app.on_event("startup")
    async def _start_posthog() -> None:
        app.state.posthog = None
        app.state.posthog_status = "disabled"
        token = os.getenv("POSTHOG_PROJECT_TOKEN", "").strip()
        if not token:
            return
        host = os.getenv("POSTHOG_HOST", "https://us.i.posthog.com").strip()
        try:
            from posthog import AsyncPosthog

            app.state.posthog = AsyncPosthog(
                project_api_key=token,
                host=host,
                disable_geoip=True,
            )
            app.state.posthog_status = "enabled"
        except Exception as exc:
            app.state.posthog_status = "initialization_failed"
            logger.warning("PostHog initialization failed: %s", type(exc).__name__)

    @app.on_event("shutdown")
    async def _stop_posthog() -> None:
        client = getattr(app.state, "posthog", None)
        if client is not None:
            try:
                await client.shutdown()
            except Exception as exc:
                logger.warning("PostHog shutdown failed: %s", type(exc).__name__)


async def capture_event(app: FastAPI, event: str, properties: dict | None = None) -> bool:
    """Confirm event delivery without allowing analytics failures to affect scanner work."""
    client = getattr(app.state, "posthog", None)
    if client is None:
        return False
    try:
        await client.capture_immediate(
            distinct_id="rnasaks-spot-scanner-service",
            event=event,
            properties=properties or {},
        )
        return True
    except Exception as exc:
        logger.warning("PostHog capture failed: %s", type(exc).__name__)
        return False
