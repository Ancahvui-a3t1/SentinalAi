from pydantic import BaseModel


class TopProcess(BaseModel):
    """Busiest process info captured by psutil."""

    name: str
    pid: int
    cpu_pct: float


class MetricIn(BaseModel):
    """Incoming 5-second metric window payload from the SDK."""

    service: str
    component: str | None = None
    ts: str
    window_s: int
    req_count: int
    error_count: int
    p50_ms: float
    p95_ms: float
    cpu_pct: float
    mem_pct: float
    health_ok: bool
    top_process: TopProcess | None = None


class IngestMetricResponse(BaseModel):
    """Response returned after storing one metric window."""

    id: str


class MetricOut(BaseModel):
    """Metric window returned to the dashboard or /docs."""

    id: str
    ts: str
    p95_ms: float
    error_rate: float
    cpu_pct: float
    mem_pct: float
    health_ok: bool


class IncidentSummary(BaseModel):
    """Summary item returned by GET /api/incidents."""

    id: str
    title: str
    status: str
    service: str
    opened_at: str
    resolved_at: str | None = None
    action: str | None = None
    result: str | None = None


class ApproveRequest(BaseModel):
    """Request body for POST /api/incidents/{id}/approve."""

    action: str = "restart_worker"


class CommandResultIn(BaseModel):
    """Payload posted by the SDK agent after executing a command."""

    ok: bool
    detail: str = ""
