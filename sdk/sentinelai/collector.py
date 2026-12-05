import threading
import time
from datetime import datetime, timezone

import httpx
import psutil

from sentinelai.client import post_metrics


def _percentile(values: list[float], pct: float) -> float:
    """Compute a simple percentile from a list of floats."""
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = int(round((pct / 100.0) * (len(ordered) - 1)))
    return round(ordered[idx], 1)


class MetricsCollector:
    """Collects per-request timing and system/worker CPU over 5-second windows."""

    def __init__(
        self,
        service: str,
        server_url: str,
        api_key: str,
        component: str | None = None,
        health_url: str | None = None,
    ) -> None:
        self.service = service
        self.server_url = server_url
        self.api_key = api_key
        self.component = component
        self.health_url = health_url
        self._lock = threading.Lock()
        self._latencies: list[float] = []
        self._req_count = 0
        self._error_count = 0
        self._proc_cache: dict[int, psutil.Process] = {}

    def record(self, duration_ms: float, is_error: bool) -> None:
        """Record one completed HTTP request into the current 5-second window."""
        with self._lock:
            self._latencies.append(duration_ms)
            self._req_count += 1
            if is_error:
                self._error_count += 1

    def _check_health(self) -> bool:
        """Ping local /health endpoint with a 1-second timeout."""
        if not self.health_url:
            return True
        try:
            resp = httpx.get(self.health_url, timeout=1.0)
            return resp.status_code == 200
        except Exception:
            return False

    def _sample_top_process(self) -> tuple[float, dict | None]:
        """Measure CPU via psutil across live processes, naming worker.py as report-worker."""
        seen_pids: set[int] = set()
        busiest: dict | None = None
        worker_cpu = 0.0

        for proc in psutil.process_iter(["pid", "name", "cmdline"]):
            pid = proc.info["pid"]
            if pid == 0:
                continue
            seen_pids.add(pid)
            cached = self._proc_cache.get(pid)
            if cached is None:
                cached = proc
                self._proc_cache[pid] = cached
                try:
                    cached.cpu_percent(interval=None)
                except Exception:
                    pass
                continue
            try:
                cpu = min(100.0, round(cached.cpu_percent(interval=None), 1))
                cmdline = " ".join(proc.info.get("cmdline") or [])
                name = "report-worker" if "worker.py" in cmdline else (proc.info.get("name") or "unknown")
                if name == "report-worker":
                    worker_cpu = max(worker_cpu, cpu)
                if busiest is None or cpu > busiest["cpu_pct"]:
                    busiest = {"name": name, "pid": pid, "cpu_pct": cpu}
            except Exception:
                continue

        for stale in list(self._proc_cache):
            if stale not in seen_pids:
                del self._proc_cache[stale]

        sys_cpu = round(psutil.cpu_percent(interval=None), 1)
        return max(sys_cpu, worker_cpu), busiest

    def flush_once(self) -> None:
        """Build one 5-second metric payload and send it to Sentinel Server."""
        with self._lock:
            latencies = self._latencies
            req_count = self._req_count
            error_count = self._error_count
            self._latencies = []
            self._req_count = 0
            self._error_count = 0

        cpu_pct, top_process = self._sample_top_process()
        mem_pct = round(psutil.virtual_memory().percent, 1)
        payload = {
            "service": self.service,
            "component": self.component,
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "window_s": 5,
            "req_count": req_count,
            "error_count": error_count,
            "p50_ms": _percentile(latencies, 50),
            "p95_ms": _percentile(latencies, 95),
            "cpu_pct": cpu_pct,
            "mem_pct": mem_pct,
            "health_ok": self._check_health(),
            "top_process": top_process,
        }
        post_metrics(self.server_url, self.api_key, payload)

    def start(self) -> None:
        """Start the background daemon thread that flushes metrics every 5 seconds."""
        psutil.cpu_percent(interval=None)
        self._sample_top_process()

        def loop() -> None:
            while True:
                time.sleep(5)
                try:
                    self.flush_once()
                except Exception:
                    pass

        threading.Thread(target=loop, daemon=True, name="sentinelai-collector").start()
