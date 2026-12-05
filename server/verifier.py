from datetime import datetime, timezone

from fastapi import BackgroundTasks
from sqlalchemy.orm import Session

from server.ai.investigator import investigate
from server.models import Incident, Metric, Timeline

VERIFY_TIMEOUT_SECONDS = 60
HEALTHY_WINDOWS_REQUIRED = 3

_verify_streaks: dict[int, int] = {}


def reset_verifier_state() -> None:
    """Clear in-memory verification window counters."""
    _verify_streaks.clear()


def _utc_now() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_ts(ts_str: str) -> datetime:
    """Parse an ISO-8601 UTC timestamp string into a timezone-aware datetime."""
    cleaned = ts_str.replace("Z", "+00:00")
    dt = datetime.fromisoformat(cleaned)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _compute_peak_before(inc: Incident) -> dict | None:
    """Extract peak p95 latency and CPU from the incident's evidence bundle."""
    metrics = (inc.bundle or {}).get("metrics") or []
    if not metrics:
        return None
    peak_p95 = max(m.get("p95_ms", 0.0) for m in metrics)
    peak_cpu = max(m.get("cpu_pct", 0.0) for m in metrics)
    peak_err = max(m.get("error_rate", 0.0) for m in metrics)
    return {"p95_ms": peak_p95, "cpu_pct": peak_cpu, "error_rate": peak_err}


def on_command_result(
    db: Session,
    inc: Incident,
    ok: bool,
    detail: str,
    background_tasks: BackgroundTasks | None = None,
) -> None:
    """Move incident to verifying on action ok=true, or recovery_failed on ok=false."""
    now_ts = _utc_now()
    before_peak = _compute_peak_before(inc)

    if not ok:
        inc.status = "recovery_failed"
        inc.result_summary = {
            "before": before_peak,
            "after": None,
            "windows_ok": 0,
            "result": "RECOVERY_FAILED",
        }
        db.add(Timeline(incident_id=inc.id, ts=now_ts, type="recovery_failed", text=f"Action failed: {detail}"))
        db.commit()
        if background_tasks is not None:
            background_tasks.add_task(investigate, inc.id, "alternative")
        else:
            investigate(inc.id, mode="alternative")
        return

    inc.status = "verifying"
    inc.verify_started_at = now_ts
    inc.result_summary = {
        "before": before_peak,
        "after": None,
        "windows_ok": 0,
        "result": None,
    }
    _verify_streaks[inc.id] = 0
    db.add(
        Timeline(
            incident_id=inc.id,
            ts=now_ts,
            type="verifying",
            text=f"Agent completed action ({detail}); verifying 3 consecutive healthy windows",
        )
    )
    db.commit()


def evaluate_verification(
    db: Session, metric: Metric, background_tasks: BackgroundTasks | None = None
) -> None:
    """Check incoming metric windows for any verifying incident and set resolved or recovery_failed."""
    verifying = (
        db.query(Incident)
        .filter(Incident.service == metric.service, Incident.status == "verifying")
        .all()
    )
    for inc in verifying:
        if inc.verify_started_at and _parse_ts(metric.ts) < _parse_ts(inc.verify_started_at):
            continue

        baseline_med = (inc.baseline or {}).get("median") or 120.0
        err_rate = round(metric.error_count / metric.req_count, 4) if metric.req_count > 0 else 0.0
        is_healthy = (
            metric.p95_ms < 1.5 * baseline_med
            and metric.cpu_pct < 60.0
            and bool(metric.health_ok)
        )

        streak = (_verify_streaks.get(inc.id, 0) + 1) if is_healthy else 0
        _verify_streaks[inc.id] = streak

        summary = dict(inc.result_summary or {})
        summary["windows_ok"] = streak
        summary["after"] = {
            "p95_ms": metric.p95_ms,
            "cpu_pct": metric.cpu_pct,
            "error_rate": err_rate,
            "health_ok": metric.health_ok,
        }

        if streak >= HEALTHY_WINDOWS_REQUIRED:
            # Only the verifier may mark an incident resolved.
            inc.status = "resolved"
            inc.resolved_at = metric.ts
            summary["result"] = "RECOVERED"
            inc.result_summary = summary
            _verify_streaks.pop(inc.id, None)
            db.add(
                Timeline(
                    incident_id=inc.id,
                    ts=metric.ts,
                    type="resolved",
                    text=f"Verified recovery (3/3 healthy windows: p95={metric.p95_ms} ms, CPU={metric.cpu_pct}%)",
                )
            )
            db.commit()
            continue

        if inc.verify_started_at:
            elapsed = (_parse_ts(metric.ts) - _parse_ts(inc.verify_started_at)).total_seconds()
            if elapsed >= VERIFY_TIMEOUT_SECONDS:
                inc.status = "recovery_failed"
                summary["result"] = "RECOVERY_FAILED"
                inc.result_summary = summary
                _verify_streaks.pop(inc.id, None)
                db.add(
                    Timeline(
                        incident_id=inc.id,
                        ts=metric.ts,
                        type="recovery_failed",
                        text="Verification timed out after 60 s without 3 consecutive healthy windows",
                    )
                )
                db.commit()
                if background_tasks is not None:
                    background_tasks.add_task(investigate, inc.id, "alternative")
                else:
                    investigate(inc.id, mode="alternative")
                continue

        inc.result_summary = summary
        db.commit()
