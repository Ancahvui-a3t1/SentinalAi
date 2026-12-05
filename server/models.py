from sqlalchemy import Boolean, Column, Float, Integer, JSON, String, UniqueConstraint

from server.db import Base


class Metric(Base):
    """Stores 5-second metric windows sent by the SDK."""

    __tablename__ = "metrics"
    __table_args__ = (UniqueConstraint("service", "ts", name="uq_metric_service_ts"),)

    id = Column(Integer, primary_key=True, index=True)
    ts = Column(String, nullable=False, index=True)
    service = Column(String, nullable=False, index=True)
    component = Column(String, nullable=True)
    window_s = Column(Integer, nullable=False, default=5)
    req_count = Column(Integer, nullable=False, default=0)
    error_count = Column(Integer, nullable=False, default=0)
    p50_ms = Column(Float, nullable=False, default=0.0)
    p95_ms = Column(Float, nullable=False, default=0.0)
    cpu_pct = Column(Float, nullable=False, default=0.0)
    mem_pct = Column(Float, nullable=False, default=0.0)
    health_ok = Column(Boolean, nullable=False, default=True)
    top_process = Column(JSON, nullable=True)


class Incident(Base):
    """Stores detected incidents, evidence bundles, and AI/verification state."""

    __tablename__ = "incidents"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    service = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, default="open")
    opened_at = Column(String, nullable=False)
    resolved_at = Column(String, nullable=True)
    baseline = Column(JSON, nullable=True)
    bundle = Column(JSON, nullable=True)
    ai = Column(JSON, nullable=True)
    fallback = Column(Boolean, nullable=False, default=False)
    verify_started_at = Column(String, nullable=True)
    result_summary = Column(JSON, nullable=True)


class Alert(Base):
    """Stores detector rule alerts linked to an incident."""

    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, index=True)
    incident_id = Column(Integer, nullable=True, index=True)
    ts = Column(String, nullable=False)
    rule = Column(String, nullable=False)
    service = Column(String, nullable=False)
    observed = Column(Float, nullable=False)
    threshold = Column(Float, nullable=False)
    baseline = Column(JSON, nullable=True)
    window_ids = Column(JSON, nullable=True)


class Action(Base):
    """Stores human-approved or rejected remediation commands."""

    __tablename__ = "actions"

    id = Column(Integer, primary_key=True, index=True)
    incident_id = Column(Integer, nullable=False, index=True)
    action = Column(String, nullable=False)
    status = Column(String, nullable=False, default="proposed")
    approved_by = Column(String, nullable=True)
    created_at = Column(String, nullable=False)
    run_at = Column(String, nullable=True)
    detail = Column(String, nullable=True)


class AIRun(Base):
    """Stores each AI investigation attempt, mode, latency, and validation errors."""

    __tablename__ = "ai_runs"

    id = Column(Integer, primary_key=True, index=True)
    incident_id = Column(Integer, nullable=False, index=True)
    ts = Column(String, nullable=False)
    mode = Column(String, nullable=False)
    model = Column(String, nullable=False)
    latency_ms = Column(Integer, nullable=True)
    prompt_hash = Column(String, nullable=True)
    output = Column(JSON, nullable=True)
    validation_errors = Column(JSON, nullable=True)


class Timeline(Base):
    """Stores chronological events for an incident."""

    __tablename__ = "timeline"

    id = Column(Integer, primary_key=True, index=True)
    incident_id = Column(Integer, nullable=False, index=True)
    ts = Column(String, nullable=False)
    type = Column(String, nullable=False)
    text = Column(String, nullable=False)
