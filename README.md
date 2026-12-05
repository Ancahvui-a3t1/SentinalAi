# SentinelAI (6-Hour Solo Prototype)

SentinelAI watches a local FastAPI demo app (**ShopDemo** + `report-worker`), detects sustained latency/CPU anomalies, investigates with cited evidence (via Gemini or labelled `REPLAY` JSON), waits for human operator approval, runs one allow-listed local recovery action (`restart_worker`), and verifies recovery independently.

## Quick Setup (Windows PowerShell)

1. **Create a virtual environment and install dependencies:**
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   python -m pip install -e ./sdk
   ```
2. **Create `.env` from `.env.example`:**
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env` to set `SENTINEL_API_KEY`, `OPERATOR_TOKEN`, `AI_MODE` (`replay` or `live`), `LLM_MODEL`, and `SENTINEL_SERVER_URL` (`http://localhost:8000` locally, or your Render URL).

## Run Locally (3 Terminals)

- **Terminal 1 — Sentinel Server (port 8000):**
  ```powershell
  .\venv\Scripts\Activate.ps1
  python -m uvicorn server.main:app --reload
  ```
- **Terminal 2 — ShopDemo + `report-worker` (port 8001):**
  ```powershell
  .\venv\Scripts\Activate.ps1
  python -m uvicorn shopdemo.app:app --port 8001
  ```
- **Terminal 3 — Load Generator:**
  ```powershell
  .\venv\Scripts\Activate.ps1
  python shopdemo\loadgen.py
  ```

Open the dashboard at `http://127.0.0.1:8000/` and the presenter fault panel at `http://127.0.0.1:8001/admin`.

## Tests & Smoke Checks

- **Validator unit tests (6 cases):**
  ```powershell
  python -m pytest tests\test_validator.py
  ```
- **AI wrapper smoke test:**
  ```powershell
  python scripts\test_llm.py
  ```
- **Fake metric burst test (12 healthy + 6 abnormal windows):**
  ```powershell
  python scripts\fake_agent.py
  ```

## Render Cloud Note (SQLite Persistence)
This 6-hour solo build uses **SQLite** (`sqlite:///./sentinel.db`) everywhere. On Render's free tier, local files are wiped on restart/redeploy; use `POST /api/admin/seed` (with `X-Operator-Token`) to load a sample incident or `POST /api/admin/reset` to clear state before a live demo run.

## Real vs Simulated

| Category | What it is |
|---|---|
| **Real** | ShopDemo HTTP latency/error measurements (`sdk/`), OS process CPU via `psutil`, statistical baseline (`median` + `MAD`, Rules R1 & R3, 3 consecutive breaches), SQLite incident/alert/action/ai_runs/timeline rows, citation & allow-list validator, operator-token approval, real `report-worker` process termination & restart, independent 3-window recovery verifier, Render cloud deployment |
| **Simulated / Replay** | `loadgen.py` traffic, `/admin` fault button, code-coupled API slowdown while `report-worker` burns CPU, 3 fixed log lines bundled per incident, and `AI_MODE=replay` responses (labelled **`REPLAY`** on the dashboard when active) |
| **Cut for 6h Solo Scope** | Postgres, topology/correlator, SDK log handler & `logs` table, `stubborn_worker` failure path, `reinvestigate`, `History` & `AI Evaluation` tabs, `eval/` harness, offline CDN assets |
