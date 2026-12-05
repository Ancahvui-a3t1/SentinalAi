from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session

from server.db import get_db
from server.detector import evaluate_window
from server.models import Metric
from server.schemas import IngestMetricResponse, MetricIn, MetricOut
from server.settings import SENTINEL_API_KEY
from server.verifier import evaluate_verification

router = APIRouter()


def require_sentinel_key(x_sentinel_key: str | None = Header(default=None)) -> None:
    """Reject requests whose X-Sentinel-Key header does not match SENTINEL_API_KEY."""
    if not SENTINEL_API_KEY or x_sentinel_key != SENTINEL_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing X-Sentinel-Key")


@router.post("/api/ingest/metrics", response_model=IngestMetricResponse)
def ingest_metrics(
    payload: MetricIn,
    background_tasks: BackgroundTasks,
    _: None = Depends(require_sentinel_key),
    db: Session = Depends(get_db),
):
    """Store a metric window (idempotently on service+ts) and run the detector."""
    existing = (
        db.query(Metric)
        .filter(Metric.service == payload.service, Metric.ts == payload.ts)
        .first()
    )
    if existing:
        return {"id": f"M-{existing.id}"}

    row = Metric(
        ts=payload.ts,
        service=payload.service,
        component=payload.component,
        window_s=payload.window_s,
        req_count=payload.req_count,
        error_count=payload.error_count,
        p50_ms=payload.p50_ms,
        p95_ms=payload.p95_ms,
        cpu_pct=payload.cpu_pct,
        mem_pct=payload.mem_pct,
        health_ok=payload.health_ok,
        top_process=payload.top_process.model_dump() if payload.top_process else None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    evaluate_verification(db, row, background_tasks)
    evaluate_window(db, row, background_tasks)
    return {"id": f"M-{row.id}"}


@router.get("/api/services/{name}/metrics", response_model=list[MetricOut])
def get_service_metrics(
    name: str,
    minutes: int = Query(default=10, ge=1, le=120),
    db: Session = Depends(get_db),
):
    """Return recent metric windows for one service so /docs and the UI can read them."""
    limit = minutes * 12
    rows = (
        db.query(Metric)
        .filter(Metric.service == name)
        .order_by(Metric.id.desc())
        .limit(limit)
        .all()
    )
    rows.reverse()
    return [
        MetricOut(
            id=f"M-{r.id}",
            ts=r.ts,
            p95_ms=r.p95_ms,
            error_rate=round(r.error_count / r.req_count, 4) if r.req_count > 0 else 0.0,
            cpu_pct=r.cpu_pct,
            mem_pct=r.mem_pct,
            health_ok=r.health_ok,
        )
        for r in rows
    ]
