"""Original fixrank-crt training examples and RandomForest configuration.

Train the model in memory from the versioned data. No serialized executable
model object from an incident bundle is loaded.
"""
from functools import lru_cache

# Preserved from origin/fixrank-crt (4eab622).
EXAMPLES = (
    ("schema_mismatch", "update_schema", 1, 1),
    ("schema_mismatch", "restart_service", 1, 0),
    ("api_rate_limit", "add_retry", 1, 1),
    ("api_rate_limit", "increase_timeout", 0, 0),
    ("expired_token", "refresh_token", 1, 1),
    ("expired_token", "restart_service", 0, 0),
    ("disk_full", "clear_temp_files", 1, 1),
    ("disk_full", "increase_timeout", 0, 0),
    ("runtime_error", "fix_code", 1, 1),
    ("runtime_error", "restart_service", 0, 0),
    ("missing_data", "restore_data", 1, 1),
    ("missing_data", "restart_service", 0, 0),
    ("cloud_degradation", "check_service_status", 1, 1),
    ("cloud_degradation", "review_configuration", 0, 0),
    ("pipeline_failure", "check_pipeline_logs", 1, 1),
    ("pipeline_failure", "retry_pipeline", 0, 0),
    ("configuration_error", "review_configuration", 1, 1),
    ("configuration_error", "rollback_configuration", 0, 0),
)


@lru_cache(maxsize=1)
def train():
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.preprocessing import LabelEncoder

    failures, fixes, complete, outcomes = zip(*EXAMPLES)
    failure_encoder = LabelEncoder().fit(failures)
    fix_encoder = LabelEncoder().fit(fixes)
    features = list(zip(failure_encoder.transform(failures), fix_encoder.transform(fixes), complete))
    model = RandomForestClassifier(n_estimators=100, random_state=42)
    model.fit(features, outcomes)
    return model, failure_encoder, fix_encoder
