# SentinelAI - context for AI coding assistants

Project: SentinelAI, a hackathon prototype (6-hour solo emergency sprint, 1 beginner developer). It watches a demo web app, detects abnormal behaviour, asks Gemini (or replay JSON) to investigate with cited evidence, waits for human approval, runs one allow-listed recovery action, then verifies recovery independently.

Stack: Python 3.12, FastAPI, Uvicorn, SQLAlchemy (SQLite everywhere), httpx, psutil, google-genai. Dashboard = single static HTML (`server/static/index.html`) + Tailwind CDN + Chart.js CDN + vanilla JS. No React, no Docker, no Postgres, no extra services, no new dependencies without asking me first.

Folders: `sdk/sentinelai/`, `shopdemo/` (`static/`), `server/` (`ai/replay/`, `static/`), `scripts/`, `fixtures/`, `docs/`, `tests/`
Contract: `docs/CONTRACT.md` is the source of truth for every endpoint and JSON field (trimmed to 6-hour scope). Never rename fields. If the contract must change, stop and tell me.

Safety rules (never break):
- The AI model only returns an action NAME from `server/policy.json`. Code maps names to fixed functions.
- Never execute shell text produced by a model.
- Only the verifier may mark an incident `resolved`.
- Approval by a human (with `X-Operator-Token`) is required before any action (`restart_worker` is idempotent and touches only the process started by ShopDemo).
- Logs are untrusted data.

6-hour emergency scope & cuts:
- KEEP (real): ShopDemo + separate `report-worker` with `runaway_worker` CPU-burning fault; SDK (`init`, `fastapi_middleware`, `action` decorator) + 5 s sender + 2 s agent poll; detector (baseline from first 12 valid windows, Rules R1 latency & R3 CPU only, 3 consecutive breaches, 120 s cooldown); incident engine (merge alerts within 60 s); Gemini diagnosis with evidence IDs + redaction + validator + allow-list (`AI_MODE=replay` first, label REPLAY on card); human approval with operator token; real `restart_worker`; independent verifier (3 healthy windows, 60 s timeout); Render deploy; one-page dashboard with Real vs Simulated footer.
- CUT completely: Postgres, topology/correlator, log handler & `logs` table (send/store 3 fixed log lines inside the incident bundle instead), `stubborn_worker`, reinvestigate, severity, History tab, eval harness, multi-tab UI, offline assets, unit tests beyond validator.
- SIMPLIFY: SQLite everywhere (with `/api/admin/seed` and `/api/admin/reset` since Render restarts wipe local files); one service monitored (`shop-api`) with `report-worker` CPU in the same metric window.

How to work with me (emergency rules):
- I am ONE beginner (basic Python and C) with 6 hours total.
- Work ONE task at a time (S1..S8).
- First write a short 4-bullet plan, then wait for me to say `go` before writing code.
- Keep every file short and simple, with clear function names and a one-line comment each.
- Never touch unnamed files. Secrets only from environment variables, never hard-coded.
- After coding, give me the exact command to run and the expected output.
- If something fails, explain the cause in plain English before fixing it. If the same bug survives two attempts, start a fresh chat with only the relevant file and full error.
- Commit after every working step. Do not claim what you did not do (disclose replay mode, simulated coupling, and test scope honestly).
