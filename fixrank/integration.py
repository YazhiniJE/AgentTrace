"""Map verified AgentTrace alternatives to FixRank's supported training labels."""
from .predict_fix import rank_fixes
from .train_model import EXAMPLES

LIMITATION = ("FixRank scores come from 18 synthetic training examples. They are "
              "ranking hints, not calibrated recovery probabilities or validation results.")

# Only use classes whose semantics match available evidence. A rejected
# session is not necessarily an expired token, nor is HTTP 503 a rate limit.
DOMAIN_CLASSES = {
    "Data pipeline failure": ("pipeline_failure", "retry_pipeline", "check_pipeline_logs"),
    "Schema or data-contract change": ("schema_mismatch", "update_schema", None),
    "SQL or transformation error": ("runtime_error", "fix_code", None),
    "Framework or application-code defect": ("runtime_error", "fix_code", None),
    "Cloud service degradation or misconfiguration": ("cloud_degradation", "check_service_status", "check_service_status"),
}


def rank_candidates(report, eligible):
    result = {"status": "not_run", "model": "RandomForestClassifier", "seed": 42,
              "training_examples": len(EXAMPLES), "limitation": LIMITATION, "rankings": []}
    diagnosis = report["diagnosis"]
    supported = [h for h in report["hypotheses"] if h["status"] == "supported"]
    if (report["decision"] != "real_incident" or report.get("partial") or report.get("status") == "timeout"
            or report.get("conflicts") or diagnosis.get("confidence") not in ("medium", "high")
            or not diagnosis.get("primary_root_cause") or diagnosis.get("missing_evidence")
            or not diagnosis.get("evidence_ids") or len(supported) != 1):
        return dict(result, reason="A uniquely supported cause with complete evidence is required.")
    category = DOMAIN_CLASSES.get(diagnosis["domain"])
    readings = [r["data"].get("comparison", {}) for r in report["evidence"]
                if r["id"] in diagnosis["evidence_ids"] and r["source"] == "observations.json"
                and r["data"].get("component") == diagnosis["first_affected_component"]]
    if diagnosis["domain"] == "Authentication, permission or connectivity":
        # Only a corroborated explicit expiry event may use this training class.
        if any(r["id"] in diagnosis["evidence_ids"] and r["source"] == "logs.jsonl"
               and r["data"].get("error_type") in ("TOKEN_EXPIRED", "EXPIRED_TOKEN") for r in report["evidence"]):
            category = ("expired_token", "refresh_token", None)
    elif diagnosis["domain"] == "Infrastructure or configuration change":
        if any(r.get("attribute") == "worker_pool_size" for r in readings):
            category = ("configuration_error", "review_configuration", "review_configuration")
    elif diagnosis["domain"] == "API, rate limit or dependency failure":
        if any(r.get("attribute") == "http_status" and r.get("actual") == 429 for r in readings):
            category = ("api_rate_limit", "add_retry", None)
    if not category:
        return dict(result, reason="No matching FixRank training category for this evidence.")
    failure, recover, investigate = category
    actions = {"advisory_recovery": recover, "proposed_patch": recover, "investigate": investigate}
    mapped = {c["id"]: actions[c["action_type"]] for c in eligible if actions.get(c["action_type"])}
    if not mapped:
        return dict(result, reason="No verified candidate matches a FixRank action.")
    try:
        import sklearn
        ranking = rank_fixes(failure, 1, list(dict.fromkeys(mapped.values())))
    except (ImportError, ValueError, RuntimeError, OSError):
        return dict(result, reason="Local FixRank model unavailable.")
    scores = {row["fix"]: row["model_score"] for row in ranking}
    rows = [{"candidate_id": c, "fix": fix, "model_score": scores[fix]}
            for c, fix in mapped.items() if fix in scores]
    return dict(result, status="ranked", training_category=failure, sklearn_version=sklearn.__version__,
                evidence_ids=diagnosis["evidence_ids"], rankings=sorted(rows, key=lambda r: -r["model_score"]))
