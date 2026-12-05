import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server.ai.llm import LLMUnavailable, call_llm_with_meta
from server.ai.prompts import SCHEMA, SYSTEM


def main() -> None:
    """Smoke-test call_llm_with_meta in the configured AI_MODE (replay or live)."""
    sample = json.dumps({"message": "say hello as JSON", "evidence": "smoke test"})
    try:
        output, meta = call_llm_with_meta(SYSTEM, sample, SCHEMA)
        print("META:", meta)
        print("OUTPUT:", json.dumps(output, indent=2))
    except LLMUnavailable as exc:
        print("LLMUnavailable:", exc)


if __name__ == "__main__":
    main()
