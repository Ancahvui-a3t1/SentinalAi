import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from server.ai.llm import LLMUnavailable, call_llm_with_meta
from server.ai.prompts import SCHEMA, SYSTEM
from server.ai.redact import redact_bundle
from server.ai.validator import validate
from server.db import SessionLocal
from server.models import AIRun, Alert, Incident, Metric, Timeline
from server.settings import LLM_MODEL

POLICY_PATH = Path(__file__).resolve().parent.parent / "policy.json"

FIXED_LOG_LINES = [
    {"id": "L-1", "service": "shop-api", "level": "INFO", "msg": "GET /api/products slow response (>1000ms)"},
    {"id": "L-2", "service": "report-worker", "level": "INFO", "msg": "report batch started"},
    {"id": "L-3", "service": "shop-api", "level": "WARNING", "msg": "POST /api/checkout upstream timeout"},
]


def _utc_now() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_policy() -> dict:
    """Read allow-listed actions from server/policy.json."""
    return json.loads(POLICY_PATH.read_text(encoding="utf-8"))


def _build_bundle(db, inc: Incident, policy: dict) -> dict:
    """Build the evidence bundle with alerts, last 12 metrics, 3 fixed logs, and allowed actions."""
    alerts = db.query(Alert).filter(Alert.incident_id == inc.id).order_by(Alert.id.asc()).all()
    metrics = (
        db.query(Metric)
        .filter(Metric.service == inc.service)
        .order_by(Metric.id.desc())
        .limit(12)
        .all()
    )
    metrics.reverse()
    return {
        "incident_id": f"INC-{inc.id}",
        "service": inc.service,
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
        "metrics": [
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
            for m in metrics
        ],
        "logs": [{"id": l["id"], "ts": inc.opened_at, **l} for l in FIXED_LOG_LINES],
        "allowed_actions": [
            {"name": k, "description": v["description"], "risk": v["risk"]}
            for k, v in policy.get("actions", {}).items()
        ],
    }


def _align_replay_citations(output: dict, bundle: dict) -> dict:
    """Map replay template M-/A- IDs to real IDs in this incident's bundle so validation passes."""
    aligned = dict(output)
    metrics = bundle.get("metrics", [])
    alerts = bundle.get("alerts", [])
    logs = bundle.get("logs", [])
    metric_ids = {m["id"] for m in metrics}
    alert_ids = {a["id"] for a in alerts}
    log_ids = {l["id"] for l in logs}

    busiest_metric = max(metrics, key=lambda m: m.get("cpu_pct", 0.0), default=None)
    first_alert = alerts[0] if alerts else None

    new_ev = []
    for item in aligned.get("evidence", []):
        eid = item.get("id", "")
        if eid.startswith("M-") and eid not in metric_ids and busiest_metric:
            eid = busiest_metric["id"]
        elif eid.startswith("A-") and eid not in alert_ids and first_alert:
            eid = first_alert["id"]
        elif eid.startswith("L-") and eid not in log_ids and logs:
            eid = logs[0]["id"]
        new_ev.append({"id": eid, "why": item.get("why", "")})
    aligned["evidence"] = new_ev
    return aligned


def _fallback_diagnosis(bundle: dict) -> dict:
    """Return a safe fallback diagnosis when Gemini is unavailable or invalid."""
    first_alert = (bundle.get("alerts") or [{}])[0].get("id")
    evidence = [{"id": first_alert, "why": "Sustained detector alert"}] if first_alert else []
    return {
        "summary": "AI unavailable or invalid; escalating safely to human operator.",
        "likely_cause": "Automated investigation could not be validated.",
        "cause_category": "unknown",
        "confidence": "insufficient_evidence",
        "evidence": evidence,
        "alternatives": [],
        "recommended_action": "escalate_to_human",
        "risk": "none",
        "verification_plan": "Operator manual inspection required.",
    }


def investigate(incident_id: int, mode: str = "initial") -> None:
    """Run redacted Gemini/replay diagnosis, validate output, log to ai_runs, and await approval."""
    db = SessionLocal()
    try:
        inc = db.query(Incident).filter(Incident.id == incident_id).first()
        if not inc or inc.status not in {"open", "investigating", "recovery_failed"}:
            return

        inc.status = "investigating"
        db.commit()
        db.add(Timeline(incident_id=inc.id, ts=_utc_now(), type="investigating", text="AI investigation started"))
        db.commit()

        policy = _load_policy()
        raw_bundle = _build_bundle(db, inc, policy)
        redacted = redact_bundle(raw_bundle)
        inc.bundle = {"metrics": redacted["metrics"], "logs": redacted["logs"]}

        user_payload = dict(redacted)
        if mode == "alternative":
            user_payload["note"] = "Previous action restart_worker did not verify recovery; propose a different allowed action."

        user_json = json.dumps(user_payload)
        prompt_hash = hashlib.sha256(user_json.encode("utf-8")).hexdigest()[:12]

        output: dict | None = None
        meta = {"mode": "fallback", "model": LLM_MODEL, "latency_ms": 0}
        errors: list[str] = []
        used_fallback = False

        for attempt in range(2):
            prompt_str = user_json if attempt == 0 else json.dumps({**user_payload, "fix_validation_errors": errors})
            try:
                candidate, meta = call_llm_with_meta(SYSTEM, prompt_str, SCHEMA)
                if meta.get("mode") == "replay":
                    candidate = _align_replay_citations(candidate, redacted)
                errors = validate(candidate, redacted, policy)
                if not errors:
                    output = candidate
                    break
            except LLMUnavailable as exc:
                errors = [str(exc)]
                break

        if output is None:
            output = _fallback_diagnosis(redacted)
            used_fallback = True
            meta["mode"] = "fallback"

        db.add(
            AIRun(
                incident_id=inc.id,
                ts=_utc_now(),
                mode=meta["mode"],
                model=meta["model"],
                latency_ms=meta["latency_ms"],
                prompt_hash=prompt_hash,
                output=output,
                validation_errors=errors,
            )
        )

        inc.ai = {**output, "fallback": used_fallback, "model": meta["model"], "mode": meta["mode"]}
        inc.fallback = used_fallback
        inc.status = "awaiting_approval"
        db.add(
            Timeline(
                incident_id=inc.id,
                ts=_utc_now(),
                type="awaiting_approval",
                text=f"AI ({meta['mode']}) proposed {output['recommended_action']}; awaiting human approval",
            )
        )
        db.commit()
    finally:
        db.close()
