import random
import time

import httpx

BASE_URL = "http://127.0.0.1:8001"


def main() -> None:
    """Send 4-6 requests/sec to ShopDemo until Ctrl+C and print rolling latency."""
    print(f"Sending 4-6 req/s to {BASE_URL} (press Ctrl+C to stop)...")
    count = 0
    errors = 0
    total_ms = 0.0

    with httpx.Client(timeout=5.0) as client:
        try:
            while True:
                t0 = time.perf_counter()
                try:
                    if random.random() < 0.8:
                        resp = client.get(f"{BASE_URL}/api/products")
                    else:
                        resp = client.post(f"{BASE_URL}/api/checkout")
                    if resp.status_code >= 500:
                        errors += 1
                except Exception:
                    errors += 1

                total_ms += (time.perf_counter() - t0) * 1000.0
                count += 1
                if count % 10 == 0:
                    avg = round(total_ms / count, 1)
                    print(f"[loadgen] sent={count} errors={errors} avg_ms={avg}")
                    count = 0
                    errors = 0
                    total_ms = 0.0

                time.sleep(random.uniform(0.16, 0.24))
        except KeyboardInterrupt:
            print("\nLoad generator stopped.")


if __name__ == "__main__":
    main()
