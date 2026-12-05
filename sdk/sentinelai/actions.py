from collections.abc import Callable

_REGISTRY: dict[str, Callable] = {}


def action(name: str):
    """Register a fixed local function under an allow-listed action name."""
    def decorator(fn: Callable) -> Callable:
        _REGISTRY[name] = fn
        return fn
    return decorator


def run_action(name: str, params: dict | None = None) -> tuple[bool, str]:
    """Run a registered action by name; reject anything not registered."""
    fn = _REGISTRY.get(name)
    if fn is None:
        return False, f"Action '{name}' is not registered"
    try:
        result = fn(**params) if params else fn()
        return True, str(result or "ok")
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"
