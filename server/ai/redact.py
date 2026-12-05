import re

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_BEARER_RE = re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_KEY_RE = re.compile(r"(AIza[0-9A-Za-z\-_]{16,}|sk-[A-Za-z0-9]{16,}|api[_-]?key\s*[:=]\s*\S+)", re.IGNORECASE)


def redact_text(text: str) -> str:
    """Replace emails, Bearer tokens, and API-key-like strings with [REDACTED]."""
    cleaned = _EMAIL_RE.sub("[REDACTED]", text)
    cleaned = _BEARER_RE.sub("Bearer [REDACTED]", cleaned)
    return _KEY_RE.sub("[REDACTED]", cleaned)


def redact_bundle(obj):
    """Recursively redact sensitive strings inside dicts and lists before AI calls."""
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, list):
        return [redact_bundle(item) for item in obj]
    if isinstance(obj, dict):
        return {k: redact_bundle(v) for k, v in obj.items()}
    return obj
