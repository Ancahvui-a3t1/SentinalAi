# SentinelAI API & Data Contract (6-Hour Emergency Scope)

Source of truth for all endpoints, payloads, database tables, and state names.
Do not rename fields. If a field must change, stop and tell the user first.

## 1. Conventions & Auth
- **SDK auth**: Header `X-Sentinel-Key: <SENTINEL_API_KEY>` (401 if missing/wrong).
- **Operator auth**: Header `X-Operator-Token: <OPERATOR_TOKEN>` on approve, reject, reset, seed (401 if missing/wrong).
- **Timestamps**: ISO-8601 UTC strings (e.g., `2026-12-05T16:30:00Z`).
- **Human IDs** (store integer primary key, format on output):
  - `M-<n>` metric window
  - `L-<n>` fixed log line (stored in incident bundle; `logs` table is cut)
  - `A-<n>` alert
  - `INC-<n>` incident

## 2. Endpoints

### Sentinel Server (`server/`)
| Method + Path | Who Calls | Auth | Request Body / Query | Response (key fields) |
|---|---|---|---|---|
| `GET /api/health` | Anyone | None | - | `{"ok": true, "db": true}` |
| `POST /api/ingest/metrics` | SDK | `X-Sentinel-Key` | `{service, component?, ts, window_s, req_count, error_count, p50_ms, p95_ms, cpu_pct, mem_pct, health_ok, top_process: {name, pid, cpu_pct} \| null}` | `{"id": "M-n"}` |
| `GET /api/agent/commands` | SDK agent (2 s) | `X-Sentinel-Key` | `?service=<name>` | `[{"command_id": int, "action": str, "params": dict}]` (approved, not yet run only) |
| `POST /api/agent/commands/{id}/result` | SDK agent | `X-Sentinel-Key` | `{"ok": bool, "detail": str}` | Triggers `verifying` (if `ok: true`) or `recovery_failed` |
| `GET /api/overview` | Dashboard (2 s) | None | - | `{"services": [{"name", "status", "p95_ms", "error_rate", "cpu_pct", "health_ok", "open_incident"}], "open_incidents": [...]}` |
| `GET /api/services/{name}/metrics` | Dashboard | None | `?minutes=10` | `[{"id", "ts", "p95_ms", "error_rate", "cpu_pct", "mem_pct", "health_ok"}]` |
| `GET /api/incidents` | Dashboard | None | - | `[{"id", "title", "status", "service", "opened_at", "resolved_at", "action", "result"}]` |
| `GET /api/incidents/{id}` | Dashboard | None | - | `{id, status, alerts[], evidence: {metrics[], logs[]}, ai: {summary, likely_cause, cause_category, confidence, evidence[], alternatives[], recommended_action, risk, verification_plan, fallback, model, mode}, proposal, actions[], verification: {before, after, windows_ok, result}, timeline[]}` |
| `POST /api/incidents/{id}/approve` | Dashboard | `X-Operator-Token` | `{"action": "restart_worker"}` | Creates command (idempotent); moves to `executing` |
| `POST /api/incidents/{id}/reject` | Dashboard | `X-Operator-Token` | `{}` | Closes incident as `rejected` |
| `POST /api/admin/reset` | Presenter | `X-Operator-Token` | `{}` | Clears demo tables for a fresh run |
| `POST /api/admin/seed` | Presenter | `X-Operator-Token` | `{}` | Seeds sample incident data after Render SQLite wipe |

*Cut in 6-hour scope*: `POST /api/ingest/logs`, `POST /api/incidents/{id}/reinvestigate`, `GET /api/eval/latest`, `severity` field.

### ShopDemo (`shopdemo/`, presenter only — not part of SentinelAI API)
- `GET /api/products` — returns 20 fake products (20–60 ms delay; 1000–1600 ms when fault active)
- `POST /api/checkout` — returns order receipt (80 ms delay; ~1% 500 normally, ~8% 500 when fault active)
- `GET /health` — returns `{"ok": true}`
- `POST /admin/fault/start` — `{"type": "runaway_worker"}`
- `POST /admin/fault/stop` — stops active fault

## 3. Incident State Machine
```
open -> investigating -> awaiting_approval -> executing -> verifying -> resolved
                              |                                |
                              +-> rejected                     +-> recovery_failed -> awaiting_approval (escalate_to_human)
```
- `open`: 3 consecutive breaches on Rule R1 (`p95_ms > max(2.5 * median, median + 6 * 1.4826 * MAD)`) or R3 (`cpu_pct > 85`); 120 s cooldown per `(service, rule)`. Any alert within 60 s joins the open incident.
- `investigating`: background task runs Gemini (or replay JSON in `AI_MODE=replay`) with evidence bundle (includes 3 fixed log lines) + validator.
- `awaiting_approval`: human clicks Approve or Reject on dashboard.
- `executing`: command queued; SDK agent polls and runs `restart_worker`.
- `verifying`: needs 3 consecutive 5 s windows with `p95_ms < 1.5 * baseline_median`, `cpu_pct < 60`, `health_ok == true` within 60 s.
- `resolved` / `recovery_failed`: set ONLY by the verifier, never by the AI.

## 4. Database Tables (SQLite only)
6 tables (`logs` table skipped; 3 fixed log lines live inside `incidents.bundle`):
- `metrics`: `id, ts, service, component, window_s, req_count, error_count, p50_ms, p95_ms, cpu_pct, mem_pct, health_ok, top_process (JSON)`
- `incidents`: `id, title, service, status, opened_at, resolved_at, baseline (JSON), bundle (JSON), ai (JSON), fallback (bool), verify_started_at, result_summary (JSON)`
- `alerts`: `id, incident_id, ts, rule, service, observed, threshold, baseline (JSON), window_ids (JSON)`
- `actions`: `id, incident_id, action, status (proposed / approved / running / ok / failed / rejected), approved_by, created_at, run_at, detail`
- `ai_runs`: `id, incident_id, ts, mode (live/replay/fallback), model, latency_ms, prompt_hash, output (JSON), validation_errors (JSON)`
- `timeline`: `id, incident_id, ts, type, text`

## 5. Allow-List (`server/policy.json`)
- `restart_worker`: `risk: "medium"`, `requires_approval: true`, `target: "report-worker"`
- `escalate_to_human`: `risk: "none"`, `requires_approval: false`

## 6. Environment Variables
`DATABASE_URL`, `SENTINEL_API_KEY`, `OPERATOR_TOKEN`, `GEMINI_API_KEY`, `LLM_MODEL`, `AI_MODE`, `SENTINEL_SERVER_URL`.
