import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import LabelEncoder
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score
import joblib

# Sample incident and remediation dataset
data = {
    "failure_type": [
        "schema_mismatch", "schema_mismatch",
        "api_rate_limit", "api_rate_limit",
        "expired_token", "expired_token",
        "disk_full", "disk_full",
        "runtime_error", "runtime_error",
        "missing_data", "missing_data",
        "cloud_degradation", "cloud_degradation",
        "pipeline_failure", "pipeline_failure",
        "configuration_error", "configuration_error"
    ],

    "candidate_fix": [
        "update_schema", "restart_service",
        "add_retry", "increase_timeout",
        "refresh_token", "restart_service",
        "clear_temp_files", "increase_timeout",
        "fix_code", "restart_service",
        "restore_data", "restart_service",
        "check_service_status", "review_configuration",
        "check_pipeline_logs", "retry_pipeline",
        "review_configuration", "rollback_configuration"
    ],

    "evidence_complete": [
        1, 1, 1, 0, 1, 0, 1, 0, 1,
        0, 1, 0, 1, 0, 1, 0, 1, 0
    ],

    "fix_success": [
        1, 0, 1, 0, 1, 0, 1, 0, 1,
        0, 1, 0, 1, 0, 1, 0, 1, 0
    ]
}

df = pd.DataFrame(data)

# Convert text categories into numbers
encoders = {}

for column in ["failure_type", "candidate_fix"]:
    encoder = LabelEncoder()
    df[column] = encoder.fit_transform(df[column])
    encoders[column] = encoder

X = df[["failure_type", "candidate_fix", "evidence_complete"]]
y = df["fix_success"]

# Train the model
model = RandomForestClassifier(
    n_estimators=100,
    random_state=42
)

model.fit(X, y)

# Save the model and encoders
joblib.dump(model, "fixrank_model.pkl")
joblib.dump(encoders, "fixrank_encoders.pkl")

print("FixRank model trained successfully!")
print("Model saved successfully!")
print("Training accuracy:", round(model.score(X, y) * 100, 2), "%")
