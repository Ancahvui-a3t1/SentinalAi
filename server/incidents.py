from datetime import datetime, timezone

from fastapi import BackgroundTasks
from sqlalchemy.orm import Session

from server.ai.investigator import investigate
from server.db import SessionLocal
from server.models import Alert, Incident, Metric, Timeline

OPEN_STATUSES = {"open", "investigating", "awaiting_approval", "executing", "verifying"}
MERGE_WINDOW_SECONDS = 60

# Fixed 3 log lines stored inside the incident bundle (log handler & logs table are cut in 6h scope).
FIXED_LOG_LINES = [
    {"id": "L-1", "service": "shop-api", "level": "INFO", "msg": "GET /api/products slow response (>1000ms)"},
    {"id": "L-2", "service": "report-worker", "level": "INFO", "msg": "report batch started"},
    {"id": "L-3", "service": "shop-api", "level": "WARNING", "msg": "POST /api/checkout upstream timeout"},
]


def _parse_ts(ts_str: str) -> datetime:
    """Parse an ISO-8601 UTC timestamp string into a timezone-aware datetime."""
    cleaned = ts_str.replace("Z", "+00:00")
    dt = datetime.fromisoformat(cleaned)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _utc_now() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def add_timeline(db: Session, incident_id: int, event_type: str, text: str, ts: str | None = None) -> None:
    """Insert one chronological event row into the timeline table."""
    row = Timeline(
        incident_id=incident_id,
        ts=ts or _utc_now(),
        type=event_type,
        text=text,
    )
    db.add(row)
    db.commit()


def has_open_incident(db: Session, service: str) -> bool:
    """Return True if the given service currently has an open/active incident."""
    return (
        db.query(Incident)
        .filter(Incident.service == service, Incident.status.in_(OPEN_STATUSES))
        .first()
        is not None
    )


def _find_merge_target(db: Session, alert_ts: str) -> Incident | None:
    """Find an open incident whose latest alert/open time is within 60 seconds."""
    target_dt = _parse_ts(alert_ts)
    open_incidents = (
        db.query(Incident)
        .filter(Incident.status.in_(OPEN_STATUSES))
        .order_by(Incident.id.desc())
        .all()
    )
    for inc in open_incidents:
        last_alert = (
            db.query(Alert)
            .filter(Alert.incident_id == inc.id)
            .order_by(Alert.id.desc())
            .first()
        )
        ref_ts = last_alert.ts if last_alert else inc.opened_at
        if abs((target_dt - _parse_ts(ref_ts)).total_seconds()) <= MERGE_WINDOW_SECONDS:
            return inc
    return None


def _build_initial_bundle(db: Session, alert: Alert) -> dict:
    """Collect recent metric windows and 3 fixed log lines for the incident bundle."""
    recent_metrics = (
        db.query(Metric)
        .order_by(Metric.id.desc())
        .limit(12)
        .all()
    )
    recent_metrics.reverse()
    metrics_data = [
        {
            "id": f"M-{m.id}",
            "ts": m.ts,
            "service": m.service,
            "p95_ms": m.p95_ms,
            "error_rate": round(m.error_count / m.req_count, 4) if m.req_count > 0 else 0.0,
            "cpu_pct": m.cpu_pct,
            "mem_pct": m.mem_pct,
            "health_ok": m.health_ok,
            "top_process": m.top_process,
        }
        for m in recent_metrics
    ]
    logs_data = [{"id": l["id"], "ts": alert.ts, **l} for l in FIXED_LOG_LINES]
    return {"metrics": metrics_data, "logs": logs_data}


def investigate_stub(incident_id: int) -> None:
    """Background stub for AI investigation until S5 replaces it with Gemini/replay."""
    db = SessionLocal()
    try:
        inc = db.query(Incident).filter(Incident.id == incident_id).first()
        if not inc or inc.status not in {"open", "investigating"}:
            return

        inc.status = "investigating"
        db.commit()
        add_timeline(db, incident_id, "investigating", "AI investigation started (stub)")
        print(f"[AI stub] investigating INC-{incident_id}...", flush=True)

        first_alert = db.query(Alert).filter(Alert.incident_id == incident_id).first()
        cite_id = f"A-{first_alert.id}" if first_alert else "M-1"

        inc.ai = {
            "summary": "Stub diagnosis: sustained latency and CPU spike observed.",
            "likely_cause": "report-worker CPU saturation slowing shop-api.",
            "cause_category": "resource_exhaustion",
            "confidence": "medium",
            "evidence": [{"id": cite_id, "why": "Triggered sustained threshold breach"}],
            "alternatives": ["escalate_to_human"],
            "recommended_action": "restart_worker",
            "risk": "medium",
            "verification_plan": "Confirm 3 consecutive healthy windows (p95 < 1.5x baseline, CPU < 60%).",
            "fallback": False,
            "model": "stub",
            "mode": "stub",
        }
        inc.status = "awaiting_approval"
        db.commit()
        add_timeline(
            db,
            incident_id,
            "awaiting_approval",
            "Stub AI proposed restart_worker; awaiting human approval",
        )
    finally:
        db.close()


def handle_alert(
    db: Session, alert: Alert, background_tasks: BackgroundTasks | None = None
) -> Incident:
    """Attach alert to an open incident within 60 s or create a new incident."""
    existing = _find_merge_target(db, alert.ts)
    if existing:
        alert.incident_id = existing.id
        db.commit()
        add_timeline(
            db,
            existing.id,
            "alert_merged",
            f"Merged alert A-{alert.id} ({alert.rule} on {alert.service}) into INC-{existing.id}",
            ts=alert.ts,
        )
        return existing

    inc = Incident(
        title=f"{alert.service}: {alert.rule} anomaly",
        service=alert.service,
        status="open",
        opened_at=alert.ts,
        baseline=alert.baseline,
        bundle=_build_initial_bundle(db, alert),
        fallback=False,
    )
    db.add(inc)
    db.commit()
    db.refresh(inc)

    alert.incident_id = inc.id
    db.commit()

    add_timeline(
        db,
        inc.id,
        "incident_opened",
        f"Incident INC-{inc.id} opened from {alert.rule} alert A-{alert.id} (observed={alert.observed}, threshold={alert.threshold})",
        ts=alert.ts,
    )

    if background_tasks is not None:
        background_tasks.add_task(investigate, inc.id)
    else:
        investigate(inc.id)
    return inc
