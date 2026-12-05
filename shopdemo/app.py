import os
import random
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import sentinelai
from shopdemo.faults import (
    ensure_worker_running,
    is_fault_active,
    restart_worker,
    shutdown_worker,
    start_fault,
    stop_fault,
)


def _load_dotenv() -> None:
    """Load key=value pairs from .env into os.environ if not already set."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


_load_dotenv()

PRODUCTS = [{"id": i, "name": f"Demo Product {i}", "price": round(9.99 + i * 2.5, 2)} for i in range(1, 21)]


class FaultRequest(BaseModel):
    """Request body for starting a fault from /admin."""

    type: str = "runaway_worker"


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Start report-worker on boot and stop it cleanly on shutdown."""
    ensure_worker_running()
    yield
    shutdown_worker()


app = FastAPI(title="ShopDemo", lifespan=lifespan)

sentinelai.init(
    service="shop-api",
    server_url=os.getenv("SENTINEL_SERVER_URL", "http://localhost:8000"),
    api_key=os.getenv("SENTINEL_API_KEY", ""),
    component="web",
    health_url="http://127.0.0.1:8001/health",
)
sentinelai.fastapi_middleware(app)


@sentinelai.action("restart_worker")
def handle_restart_worker() -> str:
    """Allow-listed action that restarts only the worker started by ShopDemo."""
    return restart_worker()


@app.get("/api/products")
def get_products():
    """Return 20 fake products; latency rises when runaway_worker fault is active."""
    if is_fault_active():
        # SIMULATED coupling: real worker CPU is high, and API latency is slowed in code for repeatable demos.
        time.sleep(random.uniform(1.0, 1.6))
    else:
        time.sleep(random.uniform(0.02, 0.06))
    return {"products": PRODUCTS}


@app.post("/api/checkout")
def checkout():
    """Simulate checkout; slows down and fails ~8% when runaway_worker fault is active."""
    if is_fault_active():
        # SIMULATED coupling: real worker CPU is high, and checkout errors/latency rise in code.
        time.sleep(random.uniform(1.0, 1.6))
        if random.random() < 0.08:
            raise HTTPException(status_code=500, detail="Checkout timeout")
    else:
        time.sleep(0.08)
        if random.random() < 0.01:
            raise HTTPException(status_code=500, detail="Transient checkout error")
    return {"status": "confirmed", "order_id": random.randint(1000, 9999)}


@app.get("/health")
def health():
    """Local health check endpoint polled by the SDK."""
    return {"ok": True}


@app.get("/admin")
def admin_page():
    """Serve the presenter-only fault control page."""
    return FileResponse(Path(__file__).resolve().parent / "static" / "admin.html")


@app.post("/admin/fault/start")
def fault_start(req: FaultRequest):
    """Start the runaway_worker fault."""
    try:
        return start_fault(req.type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/admin/fault/stop")
def fault_stop():
    """Stop any active fault."""
    return stop_fault()
