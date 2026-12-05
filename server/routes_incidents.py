import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from server.db import get_db
from server.detector import reset_detector_state
from server.incidents import OPEN_STATUSES
from server.models import Action, AIRun, Alert, Incident, Metric, Timeline
from server.schemas import ApproveRequest
from server.settings import OPERATOR_TOKEN
from server.verifier import reset_verifier_state

router = APIRouter()


def require_operator_token(x_operator_token: str | None = Header(default=None)) -> None:
    """Reject operator actions unless X-Operator-Token matches OPERATOR_TOKEN."""
    if not OPERATOR_TOKEN or x_operator_token != OPERATOR_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid or missing X-Operator-Token")


def _parse_incident_id(raw_id: str) -> int:
    """Accept either 'INC-1' or '1' and return the integer ID."""
    cleaned = raw_id.upper().removeprefix("INC-")
    if not cleaned.isdigit():
        raise HTTPException(status_code=400, detail="Invalid incident id")
    return int(cleaned)


def _format_incident_summary(db: Session, inc: Incident) -> dict:
    """Format one incident row for GET /api/incidents and /api/overview."""
    last_action = (
        db.query(Action)
        .filter(Action.incident_id == inc.id)
        .order_by(Action.id.desc())
        .first()
    )
    action_name = last_action.action if last_action else (inc.ai or {}).get("recommended_action")
    result = (inc.result_summary or {}).get("result") if inc.result_summary else None
    return {
        "id": f"INC-{inc.id}",
        "title": inc.title,
        "status": inc.status,
        "service": inc.service,
        "opened_at": inc.opened_at,
        "resolved_at": inc.resolved_at,
        "action": action_name,
        "result": result,
    }


@router.get("/api/overview")
def get_overview(db: Session = Depends(get_db)):
    """Return current service health cards and open incidents for the dashboard."""
    service_names = [row[0] for row in db.query(Metric.service).distinct().all()]
    if "shop-api" not in service_names:
        service_names.insert(0, "shop-api")

    services = []
    for name in service_names:
        latest = (
            db.query(Metric)
            .filter(Metric.service == name)
            .order_by(Metric.id.desc())
            .first()
        )
        open_inc = (
            db.query(Incident)
            .filter(Incident.service == name, Incident.status.in_(OPEN_STATUSES))
            .order_by(Incident.id.desc())
            .first()
        )
        if latest:
            err_rate = round(latest.error_count / latest.req_count, 4) if latest.req_count > 0 else 0.0
            if open_inc or not latest.health_ok:
                status = "critical"
            elif latest.cpu_pct > 85:
                status = "warning"
            else:
                status = "healthy"
            services.append(
                {
                    "name": name,
                    "status": status,
                    "p95_ms": latest.p95_ms,
                    "error_rate": err_rate,
                    "cpu_pct": latest.cpu_pct,
                    "health_ok": latest.health_ok,
                    "open_incident": f"INC-{open_inc.id}" if open_inc else None,
                }
            )
        else:
            services.append(
                {
                    "name": name,
                    "status": "healthy",
                    "p95_ms": 0.0,
                    "error_rate": 0.0,
                    "cpu_pct": 0.0,
                    "health_ok": True,
                    "open_incident": f"INC-{open_inc.id}" if open_inc else None,
                }
            )

    open_incidents = (
        db.query(Incident)
        .filter(Incident.status.in_(OPEN_STATUSES))
        .order_by(Incident.id.desc())
        .all()
    )
    return {
        "services": services,
        "open_incidents": [_format_incident_summary(db, inc) for inc in open_incidents],
    }


@router.get("/api/incidents")
def list_incidents(db: Session = Depends(get_db)):
    """Return all incidents newest-first."""
    rows = db.query(Incident).order_by(Incident.id.desc()).all()
    return [_format_incident_summary(db, inc) for inc in rows]


@router.get("/api/incidents/{incident_id}")
def get_incident(incident_id: str, db: Session = Depends(get_db)):
    """Return full incident details: alerts, evidence, AI diagnosis, actions, timeline."""
    num_id = _parse_incident_id(incident_id)
    inc = db.query(Incident).filter(Incident.id == num_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")

    alerts = db.query(Alert).filter(Alert.incident_id == inc.id).order_by(Alert.id.asc()).all()
    actions = db.query(Action).filter(Action.incident_id == inc.id).order_by(Action.id.asc()).all()
    timeline = db.query(Timeline).filter(Timeline.incident_id == inc.id).order_by(Timeline.id.asc()).all()

    ai_data = inc.ai or {}
    proposal = None
    if ai_data.get("recommended_action"):
        proposal = {
            "action": ai_data.get("recommended_action"),
            "risk": ai_data.get("risk", "medium"),
            "reason": ai_data.get("likely_cause", ""),
            "verification_plan": ai_data.get("verification_plan", ""),
        }

    return {
        "id": f"INC-{inc.id}",
        "title": inc.title,
        "service": inc.service,
        "status": inc.status,
        "opened_at": inc.opened_at,
        "resolved_at": inc.resolved_at,
        "baseline": inc.baseline,
        "alerts": [
            {
                "id": f"A-{a.id}",
                "ts": a.ts,
                "rule": a.rule,
                "service": a.service,
                "observed": a.observed,
                "threshold": a.threshold,
                "window_ids": a.window_ids or [],
            }
            for a in alerts
        ],
        "evidence": inc.bundle or {"metrics": [], "logs": []},
        "ai": ai_data if inc.ai else None,
        "proposal": proposal,
        "actions": [
            {
                "id": act.id,
                "action": act.action,
                "status": act.status,
                "approved_by": act.approved_by,
                "created_at": act.created_at,
                "run_at": act.run_at,
                "detail": act.detail,
            }
            for act in actions
        ],
        "verification": inc.result_summary or {"before": None, "after": None, "windows_ok": 0, "result": None},
        "timeline": [{"ts": t.ts, "type": t.type, "text": t.text} for t in timeline],
    }


@router.post("/api/incidents/{incident_id}/approve")
def approve_incident(
    incident_id: str,
    payload: ApproveRequest | None = None,
    _: None = Depends(require_operator_token),
    db: Session = Depends(get_db),
):
    """Idempotently approve an allow-listed action and queue it for the SDK agent."""
    num_id = _parse_incident_id(incident_id)
    inc = db.query(Incident).filter(Incident.id == num_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    if inc.status == "rejected":
        raise HTTPException(status_code=409, detail="Incident was rejected")

    action_name = (payload.action if payload else None) or "restart_worker"
    policy_path = Path(__file__).resolve().parent / "policy.json"
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    if action_name not in policy.get("actions", {}):
        raise HTTPException(status_code=400, detail=f"Action '{action_name}' is not allow-listed")

    existing = (
        db.query(Action)
        .filter(Action.incident_id == inc.id, Action.status.in_(["approved", "running", "ok"]))
        .first()
    )
    if existing or inc.status in {"executing", "verifying", "resolved"}:
        return {
            "ok": True,
            "status": inc.status,
            "command_id": existing.id if existing else None,
            "idempotent": True,
        }

    now_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    act = Action(
        incident_id=inc.id,
        action=action_name,
        status="approved",
        approved_by="operator",
        created_at=now_ts,
    )
    db.add(act)
    inc.status = "executing"
    db.add(
        Timeline(
            incident_id=inc.id,
            ts=now_ts,
            type="executing",
            text=f"Operator approved {action_name}; command queued for SDK agent",
        )
    )
    db.commit()
    db.refresh(act)
    return {"ok": True, "status": inc.status, "command_id": act.id}


@router.post("/api/incidents/{incident_id}/reject")
def reject_incident(
    incident_id: str,
    _: None = Depends(require_operator_token),
    db: Session = Depends(get_db),
):
    """Idempotently reject the proposed action and close the incident."""
    num_id = _parse_incident_id(incident_id)
    inc = db.query(Incident).filter(Incident.id == num_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    if inc.status == "rejected":
        return {"ok": True, "status": "rejected", "idempotent": True}

    now_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    db.add(
        Action(
            incident_id=inc.id,
            action=(inc.ai or {}).get("recommended_action", "restart_worker"),
            status="rejected",
            approved_by="operator",
            created_at=now_ts,
        )
    )
    inc.status = "rejected"
    inc.resolved_at = now_ts
    db.add(Timeline(incident_id=inc.id, ts=now_ts, type="rejected", text="Operator rejected proposed action"))
    db.commit()
    return {"ok": True, "status": "rejected"}


@router.post("/api/admin/reset")
def reset_demo(_: None = Depends(require_operator_token), db: Session = Depends(get_db)):
    """Clear all demo tables and detector/verifier state for a clean test run."""
    db.query(Timeline).delete()
    db.query(AIRun).delete()
    db.query(Action).delete()
    db.query(Alert).delete()
    db.query(Incident).delete()
    db.query(Metric).delete()
    db.commit()
    reset_detector_state()
    reset_verifier_state()
    return {"ok": True, "message": "Demo data reset"}


@router.post("/api/admin/seed")
def seed_demo(_: None = Depends(require_operator_token), db: Session = Depends(get_db)):
    """Seed one sample incident from fixtures/incident_with_ai.json (e.g. after Render SQLite wipe)."""
    if db.query(Incident).count() > 0:
        first = db.query(Incident).order_by(Incident.id.asc()).first()
        return {"ok": True, "incident_id": f"INC-{first.id}", "seeded": False}

    fixture_path = Path(__file__).resolve().parent.parent / "fixtures" / "incident_with_ai.json"
    data = json.loads(fixture_path.read_text(encoding="utf-8"))
    now_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    for m in data.get("evidence", {}).get("metrics", []):
        req_count = 25
        err_count = int(round(m.get("error_rate", 0.0) * req_count))
        db.add(
            Metric(
                ts=m["ts"],
                service=m.get("service", "shop-api"),
                component="web",
                window_s=5,
                req_count=req_count,
                error_count=err_count,
                p50_ms=round(m["p95_ms"] * 0.6, 1),
                p95_ms=m["p95_ms"],
                cpu_pct=m["cpu_pct"],
                mem_pct=m["mem_pct"],
                health_ok=m["health_ok"],
                top_process=m.get("top_process"),
            )
        )
    db.commit()

    inc = Incident(
        title=data["title"],
        service=data["service"],
        status="awaiting_approval",
        opened_at=now_ts,
        baseline=data.get("baseline"),
        bundle=data.get("evidence"),
        ai=data.get("ai"),
        fallback=False,
    )
    db.add(inc)
    db.commit()
    db.refresh(inc)

    for a in data.get("alerts", []):
        db.add(
            Alert(
                incident_id=inc.id,
                ts=now_ts,
                rule=a["rule"],
                service=a["service"],
                observed=a["observed"],
                threshold=a["threshold"],
                baseline=data.get("baseline"),
                window_ids=a.get("window_ids"),
            )
        )
    for t in data.get("timeline", []):
        db.add(Timeline(incident_id=inc.id, ts=now_ts, type=t["type"], text=t["text"]))
    db.commit()
    return {"ok": True, "incident_id": f"INC-{inc.id}", "seeded": True}
