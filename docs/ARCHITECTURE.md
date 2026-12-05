# SentinelAI Architecture & Judge Explain-Back Guide

Each folder explained in 8 plain bullets, followed by 3 tough judge questions with honest answers.

---

## Folder 1: `sdk/` (The Monitor & Nurse)
1. **What it does:** Wraps ShopDemo to measure request speed/errors, read CPU with `psutil`, and run approved restarts.
2. **Public API:** Exposes only `init()`, `fastapi_middleware()`, and `@action()` in `sdk/sentinelai/__init__.py`.
3. **Data in:** Every HTTP request's duration and status code, plus OS process CPU every 5 seconds.
4. **Data out:** JSON metric windows (`POST /api/ingest/metrics`) every 5 s and action results every 2 s (`POST /api/agent/commands/{id}/result`).
5. **Why pull-based:** The agent polls outbound over HTTPS (`GET /api/agent/commands`) so the cloud server never needs inbound access or tunnels into your laptop.
6. **Safety guard:** `@action('restart_worker')` registers a fixed Python function; unknown action names are rejected without running shell commands.
7. **Reliability risk:** If the Sentinel Server is asleep or offline, `client.py` swallows errors so ShopDemo stays online, though metrics during downtime are dropped (no local buffer yet).
8. **How tested:** Verified with ShopDemo + `loadgen.py` sending real 5 s windows to both localhost and Render, and executing real `report-worker` restarts.

## Folder 2: `shopdemo/` (The Patient)
1. **What it does:** A small FastAPI demo shop (`/api/products`, `/api/checkout`, `/health`) plus a separate `report-worker` subprocess and `loadgen.py`.
2. **Data in:** 4–6 synthetic requests/sec from `loadgen.py`, plus presenter clicks on `/admin` (`Start runaway worker` / `Stop fault`).
3. **Data out:** Shop JSON responses, `[report-worker]` logs, and real CPU load when the fault runs.
4. **Why separate worker:** Having a real OS subprocess (`worker.py`) lets `psutil` measure genuine CPU saturation instead of faking a metric flag.
5. **Simulated coupling:** While `runaway_worker` burns one CPU core for real, `shopdemo/app.py` deliberately slows `/api/products` and `/api/checkout` (1000–1600 ms, ~8% errors) so the demo is repeatable.
6. **Bounded restart:** `restart_worker()` in `faults.py` terminates and restarts **only** the child PID spawned by `shopdemo`.
7. **Safety net / risk:** Faults auto-stop after 10 minutes; if `loadgen.py` stops, `req_count` drops below 3 so Rule R1 skips low-traffic windows.
8. **How tested:** Verified via `/admin` fault button, `loadgen.py` latency jump (`~45 ms` -> `~1350 ms`), and real PID replacement on restart.

## Folder 3: `server/` (The Doctor's Office & Screen)
1. **What it does:** Receives metrics, learns a 12-window latency baseline (`median` + `MAD`), detects sustained R1/R3 breaches, manages incidents/approvals, verifies recovery, and serves `static/index.html`.
2. **Data in:** SDK metric JSONs (`X-Sentinel-Key`), operator clicks (`X-Operator-Token`), and dashboard polls every 2 s.
3. **Data out:** Overview/incident JSONs, queued agent commands, SQLite rows (`metrics`, `incidents`, `alerts`, `actions`, `ai_runs`, `timeline`), and the single-page UI.
4. **Why deterministic detect/verify:** Statistical thresholds (`detector.py`) and 3-window verification (`verifier.py`) never depend on an LLM, so AI hiccups cannot cause false alarms or fake `resolved` states.
5. **Merge & idempotency:** Alerts within 60 s merge into the open incident; duplicate metric timestamps and double-clicks on Approve are harmless.
6. **Risk (SQLite on Render):** Render's free tier wipes SQLite on restart/redeploy, mitigated by `/api/admin/seed` and turning Auto-Deploy OFF before demo.
7. **How tested:** Tested with `scripts/fake_agent.py` and 3 full end-to-end runs from `POST /api/admin/reset` (localhost and Render).
8. **Design choice:** One FastAPI monolith with a static HTML/Tailwind/Chart.js page avoids Docker, React build steps, and multi-service sync bugs.

## Folder 4: `server/ai/` (The Specialist Second Opinion)
1. **What it does:** Builds a redacted evidence bundle, asks Gemini (or loads `replay/runaway_worker.json` when `AI_MODE=replay`) for structured JSON, validates citations/actions, and logs to `ai_runs`.
2. **Data in:** Baseline stats, alerts (`A-*`), last 12 metrics (`M-*` with `top_process`), 3 fixed log lines (`L-1..L-3`), and `server/policy.json`.
3. **Data out:** Structured diagnosis JSON (`summary`, `likely_cause`, `evidence`, `recommended_action`, `risk`, `verification_plan`) saved on the incident.
4. **Why constrained:** Logs are marked untrusted in `prompts.py`, `redact.py` removes emails/keys/Bearer tokens, and `validator.py` rejects invented IDs, `'resolved'` claims, or non-allow-listed actions.
5. **Fallback safety:** Invalid JSON gets 1 retry with error feedback; if still invalid or Gemini returns 429/timeout, it safely falls back to `escalate_to_human`.
6. **Honest replay labelling:** Whenever `AI_MODE=replay`, the UI shows an orange **`REPLAY`** badge and `ai_runs.mode` records `"replay"`.
7. **Risk:** On a free Gemini key, rate limits (429) can happen during back-to-back runs, which is why `AI_MODE=replay` is the safe default.
8. **How tested:** `python -m pytest tests\test_validator.py` (6 cases passing, including `'M-9999'` and `'delete_all'`), plus `scripts/test_llm.py`.

---

## 3 Tough Judge Questions & Honest Answers

1. **"Wait—is the failure actually real, or did you fake the slowdown?"**
   - *Honest answer:* Both, and we disclose it in the footer and `DISCLOSURES.md`. The `report-worker` CPU spike (90%+) measured by `psutil` and the OS process restart are 100% real; the slow API response (`1000–1600 ms`) when the worker is busy is simulated in `shopdemo/app.py` so the fault is safe and repeatable on any laptop.
2. **"If `AI_MODE=replay` is on, is the AI actually doing anything live?"**
   - *Honest answer:* In `replay` mode, the LLM call returns our recorded JSON template and we visibly label **`REPLAY`** right on the AI card so we never pretend it was a live call. The redaction, evidence bundle builder, and `validator.py` anti-hallucination checks still run on every incident, and switching `AI_MODE=live` with a Gemini key uses the exact same pipeline.
3. **"What happens if the Render server restarts or goes down mid-incident?"**
   - *Honest answer:* ShopDemo keeps serving users because the SDK swallows network errors (though metrics sent during the outage are dropped—local buffering is future work). Because this 6-hour build uses SQLite on Render's free tier, a Render restart wipes history, so we added `POST /api/admin/seed` and turned Auto-Deploy off before the demo.
