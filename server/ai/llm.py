import json
import time
from pathlib import Path

from google import genai
from google.genai import types

from server.settings import AI_MODE, GEMINI_API_KEY, LLM_MODEL

REPLAY_DIR = Path(__file__).resolve().parent / "replay"


class LLMUnavailable(Exception):
    """Raised when live Gemini fails after retries or is misconfigured."""


def _is_retryable(exc: Exception) -> bool:
    """Return True if the exception looks like a 429 rate-limit or 5xx transient error."""
    msg = str(exc).lower()
    return any(code in msg for code in ("429", "500", "502", "503", "504", "resource_exhausted"))


def call_llm(
    system: str,
    user_json: str,
    schema: dict,
    scenario_key: str = "runaway_worker",
) -> dict:
    """Return structured JSON diagnosis from replay file or live Gemini API."""
    output, _ = call_llm_with_meta(system, user_json, schema, scenario_key=scenario_key)
    return output


def call_llm_with_meta(
    system: str,
    user_json: str,
    schema: dict,
    scenario_key: str = "runaway_worker",
) -> tuple[dict, dict]:
    """Call replay JSON or Gemini API (20 s timeout, 2 retries) and return (output, meta)."""
    t0 = time.perf_counter()
    if AI_MODE.lower() == "replay":
        replay_path = REPLAY_DIR / f"{scenario_key}.json"
        data = json.loads(replay_path.read_text(encoding="utf-8"))
        latency_ms = int((time.perf_counter() - t0) * 1000)
        return data, {"mode": "replay", "model": LLM_MODEL, "latency_ms": latency_ms}

    if not GEMINI_API_KEY or "your-google" in GEMINI_API_KEY:
        raise LLMUnavailable("GEMINI_API_KEY is missing or still a placeholder")

    client = genai.Client(
        api_key=GEMINI_API_KEY,
        http_options=types.HttpOptions(timeout=20000),
    )
    config = types.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json",
        response_schema=schema,
        temperature=0.1,
    )

    last_err: Exception | None = None
    backoffs = [2, 6]
    for attempt in range(3):
        try:
            resp = client.models.generate_content(
                model=LLM_MODEL,
                contents=user_json,
                config=config,
            )
            parsed = json.loads(resp.text)
            latency_ms = int((time.perf_counter() - t0) * 1000)
            return parsed, {"mode": "live", "model": LLM_MODEL, "latency_ms": latency_ms}
        except Exception as exc:
            last_err = exc
            if attempt < 2 and _is_retryable(exc):
                time.sleep(backoffs[attempt])
                continue
            break

    raise LLMUnavailable(f"Gemini failed: {last_err}")
