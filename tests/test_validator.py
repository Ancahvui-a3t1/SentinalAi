from server.ai.validator import validate

POLICY = {
    "actions": {
        "restart_worker": {"risk": "medium", "requires_approval": True},
        "escalate_to_human": {"risk": "none", "requires_approval": False},
    }
}

BUNDLE = {
    "alerts": [{"id": "A-1", "rule": "R3", "observed": 96.0}],
    "metrics": [{"id": "M-15", "p95_ms": 1400.0, "cpu_pct": 96.0}],
    "logs": [{"id": "L-2", "msg": "report batch started"}],
}


def _valid_output() -> dict:
    """Return a baseline valid diagnosis dict for test mutations."""
    return {
        "summary": "Latency spiked while report-worker saturated CPU.",
        "likely_cause": "report-worker stuck in CPU loop.",
        "cause_category": "resource_exhaustion",
        "confidence": "high",
        "evidence": [{"id": "M-15", "why": "CPU hit 96%"}],
        "alternatives": ["escalate_to_human"],
        "recommended_action": "restart_worker",
        "risk": "medium",
        "verification_plan": "Check 3 healthy windows.",
    }


def test_valid_diagnosis_passes():
    assert validate(_valid_output(), BUNDLE, POLICY) == []


def test_invented_id_m9999_rejected():
    bad = _valid_output()
    bad["evidence"] = [{"id": "M-9999", "why": "Made up ID"}]
    errors = validate(bad, BUNDLE, POLICY)
    assert any("M-9999" in e for e in errors)


def test_non_allowlisted_action_delete_all_rejected():
    bad = _valid_output()
    bad["recommended_action"] = "delete_all"
    errors = validate(bad, BUNDLE, POLICY)
    assert any("delete_all" in e for e in errors)


def test_high_confidence_without_evidence_rejected():
    bad = _valid_output()
    bad["evidence"] = []
    errors = validate(bad, BUNDLE, POLICY)
    assert len(errors) > 0


def test_resolved_claim_rejected():
    bad = _valid_output()
    bad["summary"] = "The incident is resolved now."
    errors = validate(bad, BUNDLE, POLICY)
    assert any("resolved" in e for e in errors)


def test_insufficient_evidence_requires_escalate():
    bad = _valid_output()
    bad["confidence"] = "insufficient_evidence"
    bad["recommended_action"] = "restart_worker"
    errors = validate(bad, BUNDLE, POLICY)
    assert any("escalate_to_human" in e for e in errors)
