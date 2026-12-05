from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from server.db import get_db, init_db
from server.routes_agent import router as agent_router
from server.routes_incidents import router as incidents_router
from server.routes_ingest import router as ingest_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Create database tables once when the server starts."""
    init_db()
    yield


app = FastAPI(title="SentinelAI Server", lifespan=lifespan)
app.include_router(ingest_router)
app.include_router(incidents_router)
app.include_router(agent_router)


@app.get("/api/health")
def health_check(db: Session = Depends(get_db)):
    """Verify the server and SQLite database are reachable."""
    db.execute(text("SELECT 1"))
    return {"ok": True, "db": True}


static_dir = Path(__file__).resolve().parent / "static"
static_dir.mkdir(parents=True, exist_ok=True)
app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")
