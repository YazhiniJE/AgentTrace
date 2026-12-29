
import joblib
import pandas as pd

# Load trained model and encoders
model = joblib.load("fixrank_model.pkl")
encoders = joblib.load("fixrank_encoders.pkl")


def rank_fixes(failure_type, evidence_complete, candidate_fixes):

    # Do not rank fixes without sufficient evidence
    if evidence_complete != 1:
        return []

    results = []

    try:
        failure_encoded = encoders["failure_type"].transform(
            [failure_type]
        )[0]
    except ValueError:
        print(f"Unknown failure type: {failure_type}")
        return []

    for fix in candidate_fixes:

        try:
            fix_encoded = encoders["candidate_fix"].transform(
                [fix]
            )[0]

        except ValueError:
            print(f"Skipping unknown candidate fix: {fix}")
            continue

        input_data = pd.DataFrame([{
            "failure_type": failure_encoded,
            "candidate_fix": fix_encoded,
            "evidence_complete": evidence_complete
        }])

        probability = model.predict_proba(input_data)[0][1]

        results.append({
            "fix": fix,
            "success_probability": round(
                probability * 100, 2
            )
        })

    return sorted(
        results,
        key=lambda x: x["success_probability"],
        reverse=True
    )


# Test FixRank
failure = "schema_mismatch"

fixes = [
    "update_schema",
    "restart_service"
]

ranked = rank_fixes(failure, 1, fixes)

print("\nFIXRANK PREDICTIONS")
print("-------------------")

if not ranked:
    print("No recommendations available.")

for index, item in enumerate(ranked, 1):
    print(
        f"{index}. {item['fix']} "
        f"-> {item['success_probability']}%"
    )
