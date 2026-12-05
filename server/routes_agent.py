from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from server.db import get_db
from server.models import Action, Incident
from server.routes_ingest import require_sentinel_key
from server.schemas import CommandResultIn
from server.verifier import on_command_result

router = APIRouter()


def _utc_now() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@router.get("/api/agent/commands")
def get_agent_commands(
    service: str = Query(...),
    _: None = Depends(require_sentinel_key),
    db: Session = Depends(get_db),
):
    """Return approved, un-dispatched commands for this service and mark them running."""
    rows = (
        db.query(Action)
        .join(Incident, Action.incident_id == Incident.id)
        .filter(Incident.service == service, Action.status == "approved")
        .order_by(Action.id.asc())
        .all()
    )
    now_ts = _utc_now()
    commands = []
    for act in rows:
        act.status = "running"
        act.run_at = now_ts
        commands.append({"command_id": act.id, "action": act.action, "params": {}})
    if rows:
        db.commit()
    return commands


@router.post("/api/agent/commands/{command_id}/result")
def post_command_result(
    command_id: int,
    payload: CommandResultIn,
    background_tasks: BackgroundTasks,
    _: None = Depends(require_sentinel_key),
    db: Session = Depends(get_db),
):
    """Record agent execution outcome and hand off to the independent verifier."""
    act = db.query(Action).filter(Action.id == command_id).first()
    if not act:
        raise HTTPException(status_code=404, detail="Command not found")
    inc = db.query(Incident).filter(Incident.id == act.incident_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")

    if act.status in {"ok", "failed"}:
        return {"ok": True, "status": inc.status, "idempotent": True}

    act.status = "ok" if payload.ok else "failed"
    act.detail = payload.detail
    db.commit()

    on_command_result(db, inc, payload.ok, payload.detail, background_tasks)
    return {"ok": True, "status": inc.status}
