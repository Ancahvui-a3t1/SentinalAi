import httpx


def post_metrics(server_url: str, api_key: str, payload: dict) -> bool:
    """Send one 5-second metric window to Sentinel Server; never raise on failure."""
    if not server_url or not api_key:
        return False
    try:
        resp = httpx.post(
            f"{server_url.rstrip('/')}/api/ingest/metrics",
            headers={"X-Sentinel-Key": api_key},
            json=payload,
            timeout=3.0,
        )
        return resp.status_code < 400
    except Exception:
        return False


def fetch_commands(server_url: str, api_key: str, service: str) -> list[dict]:
    """Poll Sentinel Server for approved commands; return [] if offline or error."""
    if not server_url or not api_key:
        return []
    try:
        resp = httpx.get(
            f"{server_url.rstrip('/')}/api/agent/commands",
            params={"service": service},
            headers={"X-Sentinel-Key": api_key},
            timeout=3.0,
        )
        if resp.status_code == 200:
            data = resp.json()
            return data if isinstance(data, list) else []
    except Exception:
        pass
    return []


def post_command_result(
    server_url: str, api_key: str, command_id: int, ok: bool, detail: str
) -> bool:
    """Report command execution result back to Sentinel Server."""
    if not server_url or not api_key:
        return False
    try:
        resp = httpx.post(
            f"{server_url.rstrip('/')}/api/agent/commands/{command_id}/result",
            headers={"X-Sentinel-Key": api_key},
            json={"ok": ok, "detail": detail},
            timeout=3.0,
        )
        return resp.status_code < 400
    except Exception:
        return False
