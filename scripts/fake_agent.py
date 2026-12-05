import json
import os
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv() -> None:
    """Load key=value pairs from .env into os.environ if present."""
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


def load_template(name: str) -> dict:
    """Read a JSON metric template from fixtures/."""
    return json.loads((ROOT / "fixtures" / name).read_text(encoding="utf-8"))


def utc_now() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def post_window(client: httpx.Client, url: str, key: str, payload: dict) -> str:
    """Send one metric window to POST /api/ingest/metrics and return its M-id."""
    resp = client.post(
        f"{url}/api/ingest/metrics",
        headers={"X-Sentinel-Key": key},
        json=payload,
        timeout=5.0,
    )
    resp.raise_for_status()
    return resp.json()["id"]


def main() -> None:
    """Post 12 healthy windows then 6 abnormal windows for shop-api and report-worker."""
    load_dotenv()
    server_url = os.getenv("SENTINEL_SERVER_URL", "http://localhost:8000").rstrip("/")
    api_key = os.getenv("SENTINEL_API_KEY", "")
    if not api_key:
        print("Error: SENTINEL_API_KEY is not set. Copy .env.example to .env first.")
        sys.exit(1)

    healthy_tpl = load_template("healthy_metrics.json")
    anomaly_tpl = load_template("anomaly_metrics.json")

    with httpx.Client() as client:
        for i in range(1, 13):
            ts = utc_now()
            shop = {**healthy_tpl, "service": "shop-api", "ts": ts, "p95_ms": round(random.uniform(110, 140), 1)}
            worker = {**healthy_tpl, "service": "report-worker", "component": "worker", "ts": ts, "p95_ms": 0.0, "cpu_pct": round(random.uniform(5, 15), 1)}
            id1 = post_window(client, server_url, api_key, shop)
            id2 = post_window(client, server_url, api_key, worker)
            print(f"[healthy {i}/12] shop-api -> {id1} (p95={shop['p95_ms']}ms), report-worker -> {id2} (cpu={worker['cpu_pct']}%)")
            time.sleep(1)

        for i in range(1, 7):
            ts = utc_now()
            shop = {**anomaly_tpl, "service": "shop-api", "ts": ts, "p95_ms": 1400.0, "cpu_pct": 96.0}
            worker = {**anomaly_tpl, "service": "report-worker", "component": "worker", "ts": ts, "p95_ms": 0.0, "cpu_pct": 96.0}
            id1 = post_window(client, server_url, api_key, shop)
            id2 = post_window(client, server_url, api_key, worker)
            print(f"[anomaly {i}/6]  shop-api -> {id1} (p95={shop['p95_ms']}ms), report-worker -> {id2} (cpu={worker['cpu_pct']}%)")
            time.sleep(1)


if __name__ == "__main__":
    main()
