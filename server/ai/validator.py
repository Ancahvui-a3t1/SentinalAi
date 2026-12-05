import re

VALID_CATEGORIES = {"resource_exhaustion", "error_burst", "dependency_failure", "unknown"}
VALID_CONFIDENCES = {"high", "medium", "low", "insufficient_evidence"}
_RESOLVED_CLAIM_RE = re.compile(r"\b(resolved|fixed)\b", re.IGNORECASE)


def _collect_bundle_ids(bundle: dict) -> set[str]:
    """Gather all valid M-, L-, and A- IDs present in the evidence bundle."""
    ids: set[str] = set()
    for alert in bundle.get("alerts", []):
        if alert.get("id"):
            ids.add(alert["id"])
    for metric in bundle.get("metrics", []):
        if metric.get("id"):
            ids.add(metric["id"])
    for log in bundle.get("logs", []):
        if log.get("id"):
            ids.add(log["id"])
    return ids


def validate(output: dict, bundle: dict, policy: dict) -> list[str]:
    """Validate AI JSON output against schema, bundle IDs, policy allow-list, and safety rules."""
    errors: list[str] = []
    if not isinstance(output, dict):
        return ["Output must be a JSON object"]

    for str_field in ("summary", "likely_cause", "recommended_action", "risk", "verification_plan"):
        if not isinstance(output.get(str_field), str) or not output.get(str_field).strip():
            errors.append(f"Field '{str_field}' must be a non-empty string")

    if output.get("cause_category") not in VALID_CATEGORIES:
        errors.append(f"Invalid cause_category: {output.get('cause_category')}")

    confidence = output.get("confidence")
    if confidence not in VALID_CONFIDENCES:
        errors.append(f"Invalid confidence: {confidence}")

    if not isinstance(output.get("alternatives"), list) or not all(
        isinstance(a, str) for a in output.get("alternatives", [])
    ):
        errors.append("Field 'alternatives' must be a list of strings")

    evidence = output.get("evidence")
    valid_ids = _collect_bundle_ids(bundle)
    if not isinstance(evidence, list):
        errors.append("Field 'evidence' must be a list")
    else:
        for item in evidence:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not isinstance(item.get("why"), str):
                errors.append("Each evidence item must have string 'id' and 'why'")
                continue
            if item["id"] not in valid_ids:
                errors.append(f"Cited evidence ID '{item['id']}' does not exist in bundle")
        if confidence in {"high", "medium"} and len(evidence) == 0:
            errors.append("High/medium confidence requires at least one evidence ID")

    allowed_actions = set(policy.get("actions", {}).keys())
    action = output.get("recommended_action")
    if action not in allowed_actions:
        errors.append(f"Action '{action}' is not in policy allow-list")

    if confidence == "insufficient_evidence" and action != "escalate_to_human":
        errors.append("confidence='insufficient_evidence' must recommend 'escalate_to_human'")

    combined_text = f"{output.get('summary', '')} {output.get('likely_cause', '')}"
    if _RESOLVED_CLAIM_RE.search(combined_text):
        errors.append("AI output must not claim the incident is resolved or fixed")

    return errors
