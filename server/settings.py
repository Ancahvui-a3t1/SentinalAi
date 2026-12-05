import os
from pathlib import Path


def _load_dotenv() -> None:
    """Load key=value pairs from .env into os.environ if not already set."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


_load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./sentinel.db")
SENTINEL_API_KEY = os.getenv("SENTINEL_API_KEY", "")
OPERATOR_TOKEN = os.getenv("OPERATOR_TOKEN", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-2.5-flash")
AI_MODE = os.getenv("AI_MODE", "replay")
