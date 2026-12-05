# Disclosures & Honesty Checklist

## 1. Third-Party Libraries
- **Backend & SDK:** FastAPI, Uvicorn, SQLAlchemy, Pydantic, httpx, psutil, google-genai, pytest
- **Dashboard (`server/static/index.html`):** Tailwind CSS (CDN), Chart.js (CDN)

## 2. External Services
- **Render:** Hosts the Sentinel Server (`server.main:app`) and serves the dashboard. Uses SQLite (`sqlite:///./sentinel.db`); local files reset on Render restarts/redeploys (`POST /api/admin/seed` and `POST /api/admin/reset` handle demo setup).
- **GitHub:** Hosts the source repository (built during the hackathon; `.env` and `*.db` excluded via `.gitignore`).
- **Google Gemini API:** Supported via `google-genai` when `AI_MODE=live`. When `AI_MODE=replay` is used (default for reliability), the dashboard displays a visible **`REPLAY`** badge and `ai_runs.mode` records `"replay"`.

## 3. AI Development Tools Used
- **Google Antigravity** (agentic IDE) was used to scaffold and iterate on the repository one small step at a time, following `AI_CONTEXT.md` and `docs/CONTRACT.md`.

## 4. Data, Privacy & Safety Boundaries
- **Synthetic data only:** All products, traffic (`loadgen.py`), and logs are synthetic. Before any AI call, `server/ai/redact.py` strips emails, `Bearer ...` tokens, and API-key-like strings.
- **No autonomous execution:** The AI only proposes an action name from `server/policy.json` (`restart_worker` or `escalate_to_human`). Code maps names to fixed functions; no shell commands from AI are ever executed.
- **Human approval & bounded scope:** `POST /api/incidents/{id}/approve` requires `X-Operator-Token`. `restart_worker()` terminates and restarts **only** the `report-worker` child process started by `shopdemo/faults.py`.
- **Independent verification:** Only `server/verifier.py` marks an incident `resolved` (`RECOVERED`), after 3 consecutive healthy 5-second windows (`p95_ms < 1.5 * baseline_median`, `cpu_pct < 60`, `health_ok == true`).

## 5. Honest Test Scope
- Automated unit tests (`tests/test_validator.py`, 6 cases passing via `pytest`) cover the AI output validator (schema, invented ID `'M-9999'`, non-allow-listed action `'delete_all'`, missing citations, `'resolved'` claim rejection, and `insufficient_evidence` escalation).
- The multi-scenario `eval/` harness and detector unit tests were cut in the 6-hour solo sprint; detector, approval, agent restart, and verifier were verified end-to-end across 3 clean live runs from reset.
