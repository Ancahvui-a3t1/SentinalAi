import time

from fastapi import FastAPI, Request

from sentinelai.actions import action
from sentinelai.agent import start_agent
from sentinelai.collector import MetricsCollector

_collector: MetricsCollector | None = None
_started = False


def init(
    service: str,
    server_url: str,
    api_key: str,
    component: str | None = None,
    health_url: str | None = None,
) -> None:
    """Initialize the SDK metric collector (5 s) and command agent (2 s) threads."""
    global _collector, _started
    if _started:
        return
    _collector = MetricsCollector(
        service=service,
        server_url=server_url,
        api_key=api_key,
        component=component,
        health_url=health_url,
    )
    _collector.start()
    start_agent(service=service, server_url=server_url, api_key=api_key)
    _started = True


def fastapi_middleware(app: FastAPI) -> None:
    """Attach request-timing middleware to a FastAPI app (skips /admin and /health)."""
    @app.middleware("http")
    async def sentinel_timing_middleware(request: Request, call_next):
        path = request.url.path
        if path.startswith("/admin") or path == "/health" or _collector is None:
            return await call_next(request)

        start = time.perf_counter()
        is_error = False
        try:
            response = await call_next(request)
            is_error = response.status_code >= 500
            return response
        except Exception:
            is_error = True
            raise
        finally:
            duration_ms = (time.perf_counter() - start) * 1000.0
            _collector.record(duration_ms, is_error)


__all__ = ["init", "fastapi_middleware", "action"]
