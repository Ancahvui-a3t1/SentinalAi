import statistics
from datetime import datetime, timezone

from fastapi import BackgroundTasks
from sqlalchemy.orm import Session

from server.incidents import handle_alert, has_open_incident
from server.models import Alert, Metric

BASELINE_WINDOW_COUNT = 12
MIN_VALID_REQ_COUNT = 3
CONSECUTIVE_REQUIRED = 3
COOLDOWN_SECONDS = 120
CPU_THRESHOLD = 85.0

_baselines: dict[str, dict] = {}
_streaks: dict[tuple[str, str], list[int]] = {}
_cooldowns: dict[tuple[str, str], datetime] = {}


def reset_detector_state() -> None:
    """Clear in-memory baselines, breach streaks, and rule cooldowns."""
    _baselines.clear()
    _streaks.clear()
    _cooldowns.clear()


def _parse_ts(ts_str: str) -> datetime:
    """Parse an ISO-8601 UTC timestamp string into a timezone-aware datetime."""
    cleaned = ts_str.replace("Z", "+00:00")
    dt = datetime.fromisoformat(cleaned)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def get_or_build_baseline(db: Session, service: str) -> dict | None:
    """Return {median, mad, count} from the first 12 valid windows (never updated while incident open)."""
    if service in _baselines:
        return _baselines[service]
    if has_open_incident(db, service):
        return None

    valid_rows = (
        db.query(Metric)
        .filter(Metric.service == service, Metric.req_count >= MIN_VALID_REQ_COUNT)
        .order_by(Metric.id.asc())
        .limit(BASELINE_WINDOW_COUNT)
        .all()
    )
    if len(valid_rows) < BASELINE_WINDOW_COUNT:
        return None

    values = [r.p95_ms for r in valid_rows]
    med = round(float(statistics.median(values)), 2)
    mad = round(float(statistics.median([abs(v - med) for v in values])), 2)
    baseline = {"median": med, "mad": mad, "count": len(values)}
    _baselines[service] = baseline
    return baseline


def _record_rule(
    db: Session,
    metric: Metric,
    rule: str,
    breached: bool,
    observed: float,
    threshold: float,
    baseline: dict,
    background_tasks: BackgroundTasks | None,
) -> None:
    """Track 3 consecutive breaches and emit an Alert if not in 120 s cooldown."""
    key = (metric.service, rule)
    if not breached:
        _streaks[key] = []
        return

    streak = _streaks.setdefault(key, [])
    streak.append(metric.id)
    if len(streak) < CONSECUTIVE_REQUIRED:
        return

    now_dt = _parse_ts(metric.ts)
    last_dt = _cooldowns.get(key)
    if last_dt and (now_dt - last_dt).total_seconds() < COOLDOWN_SECONDS:
        return

    _cooldowns[key] = now_dt
    window_ids = [f"M-{mid}" for mid in streak[-CONSECUTIVE_REQUIRED:]]
    _streaks[key] = []

    alert = Alert(
        incident_id=None,
        ts=metric.ts,
        rule=rule,
        service=metric.service,
        observed=round(observed, 2),
        threshold=round(threshold, 2),
        baseline=baseline,
        window_ids=window_ids,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    handle_alert(db, alert, background_tasks)


def evaluate_window(
    db: Session, metric: Metric, background_tasks: BackgroundTasks | None = None
) -> None:
    """Evaluate Rules R1 (latency) and R3 (CPU) on one incoming metric window."""
    baseline = get_or_build_baseline(db, metric.service)
    if baseline is None:
        return

    # Rule R1: sustained latency spike (ignore low-traffic windows)
    if metric.req_count >= MIN_VALID_REQ_COUNT and baseline["median"] > 0:
        r1_threshold = max(
            2.5 * baseline["median"],
            baseline["median"] + 6.0 * 1.4826 * baseline["mad"],
        )
        _record_rule(
            db,
            metric,
            "R1",
            metric.p95_ms > r1_threshold,
            metric.p95_ms,
            r1_threshold,
            baseline,
            background_tasks,
        )

    # Rule R3: sustained high CPU
    _record_rule(
        db,
        metric,
        "R3",
        metric.cpu_pct > CPU_THRESHOLD,
        metric.cpu_pct,
        CPU_THRESHOLD,
        baseline,
        background_tasks,
    )
