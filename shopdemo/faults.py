import subprocess
import sys
import time
from pathlib import Path

WORKER_SCRIPT = Path(__file__).resolve().parent / "worker.py"
FAULT_FLAG = Path(__file__).resolve().parent / ".worker_fault"
MAX_FAULT_SECONDS = 600

_worker_proc: subprocess.Popen | None = None
_fault_started_at: float | None = None


def ensure_worker_running() -> int:
    """Start report-worker as a child process if not already running."""
    global _worker_proc
    if _worker_proc is None or _worker_proc.poll() is not None:
        _worker_proc = subprocess.Popen([sys.executable, "-u", str(WORKER_SCRIPT)])
    return _worker_proc.pid


def start_fault(fault_type: str = "runaway_worker") -> dict:
    """Trigger the runaway_worker fault (10-minute auto-stop safety net)."""
    global _fault_started_at
    if fault_type != "runaway_worker":
        raise ValueError("Only runaway_worker fault is supported")
    pid = ensure_worker_running()
    FAULT_FLAG.write_text("active", encoding="utf-8")
    _fault_started_at = time.monotonic()
    return {"active": True, "type": "runaway_worker", "worker_pid": pid}


def stop_fault() -> dict:
    """Clear the fault flag so the worker and ShopDemo return to normal."""
    global _fault_started_at
    FAULT_FLAG.unlink(missing_ok=True)
    _fault_started_at = None
    return {"active": False}


def is_fault_active() -> bool:
    """Return True if the fault flag is active and within the 10-minute safety window."""
    if not FAULT_FLAG.exists():
        return False
    if _fault_started_at and (time.monotonic() - _fault_started_at) >= MAX_FAULT_SECONDS:
        stop_fault()
        return False
    return True


def restart_worker() -> str:
    """Terminate only the worker process started by ShopDemo and start a fresh one."""
    global _worker_proc
    stop_fault()
    if _worker_proc is not None and _worker_proc.poll() is None:
        _worker_proc.terminate()
        try:
            _worker_proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            _worker_proc.kill()
            _worker_proc.wait(timeout=2)
    _worker_proc = None
    new_pid = ensure_worker_running()
    return f"Restarted report-worker cleanly (new pid={new_pid})"


def shutdown_worker() -> None:
    """Cleanly stop the child worker when ShopDemo exits."""
    global _worker_proc
    stop_fault()
    if _worker_proc is not None and _worker_proc.poll() is None:
        _worker_proc.terminate()
    _worker_proc = None
