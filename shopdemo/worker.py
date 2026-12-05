import math
import time
from pathlib import Path

FAULT_FLAG = Path(__file__).resolve().parent / ".worker_fault"
MAX_FAULT_SECONDS = 600


def _burn_cpu_briefly() -> None:
    """Run a tight math loop for ~50 ms to consume one CPU core."""
    end = time.monotonic() + 0.05
    x = 1.0001
    while time.monotonic() < end:
        x = math.sqrt(x * x + 1.2345)


def main() -> None:
    """Run healthy sleep/log loop or enter CPU loop when fault flag exists."""
    last_healthy_log = 0.0
    fault_logged = False
    fault_started: float | None = None

    while True:
        if FAULT_FLAG.exists():
            if not fault_logged:
                print("[report-worker] report batch started", flush=True)
                fault_logged = True
                fault_started = time.monotonic()
            if fault_started and (time.monotonic() - fault_started) >= MAX_FAULT_SECONDS:
                FAULT_FLAG.unlink(missing_ok=True)
                fault_logged = False
                fault_started = None
                continue
            _burn_cpu_briefly()
        else:
            fault_logged = False
            fault_started = None
            now = time.monotonic()
            if now - last_healthy_log >= 10.0:
                print("[report-worker] report batch complete", flush=True)
                last_healthy_log = now
            time.sleep(0.5)


if __name__ == "__main__":
    main()
