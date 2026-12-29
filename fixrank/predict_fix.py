"""Rank known remediation classes using the original FixRank model."""
from .train_model import train


def rank_fixes(failure_type, evidence_complete, candidate_fixes):
    if evidence_complete != 1:
        return []
    model, failures, fixes = train()
    if failure_type not in failures.classes_:
        return []
    failure = failures.transform([failure_type])[0]
    known = [fix for fix in candidate_fixes if fix in fixes.classes_]
    if not known:
        return []
    features = [[failure, encoded, evidence_complete] for encoded in fixes.transform(known)]
    scores = model.predict_proba(features)[:, list(model.classes_).index(1)]
    return sorted(
        [{"fix": fix, "model_score": round(float(score) * 100, 2)}
         for fix, score in zip(known, scores)],
        key=lambda row: row["model_score"], reverse=True,
    )
