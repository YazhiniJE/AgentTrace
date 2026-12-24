"""Offline comparison against a separate answer key. Never calls a model."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median

from benchmarks.report import grade
from benchmarks.run import MODELS


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def check_reference(tasks, truth):
    if len(tasks) != 2 * len(truth) or not truth:
        raise ValueError("Expected two tasks per case")
    seen = set()
    for key, phase, payload in tasks:
        if key not in truth or phase not in ("initial", "revision") or (key, phase) in seen:
            raise ValueError("Case or phase mismatch")
        seen.add((key, phase))
        if phase == "initial":
            continue
        target = truth[key]
        candidates = {item["id"] for item in payload["candidate_hypotheses"]}
        visible = {item["id"] for item in payload["retrieved_evidence"]}
        statuses = target["statuses"]
        if set(statuses) != candidates or set(statuses.values()) - {"supported", "weakened", "open"}:
            raise ValueError("Reference statuses do not match panel")
        supported = {k for k, value in statuses.items() if value == "supported"}
        if target["selected"] is not None and supported != {target["selected"]}:
            raise ValueError("Selection must be uniquely supported")
        for k, refs in target["anchors"].items():
            if k not in supported or not refs or set(refs) - visible:
                raise ValueError("Invalid reference anchor")


def score(out, truth):
    tasks = read(out / "inputs.json")
    prompts = read(out / "prompts.json")
    check_reference(tasks, truth)
    rows = [json.loads(line) for line in (out / "responses.jsonl").read_text(encoding="utf8").splitlines()]
    if set(prompts) not in ({"original", "candidate"}, {"original", "refined"}):
        raise ValueError("Expected an original and one trial version")
    order = [(m, v) for m in reversed(MODELS) for v in prompts]
    data = {pair: {} for pair in order}
    for r in rows:
        key = (r["model"], r["version"])
        task = (r["case"], r["phase"])
        if key not in data or task in data[key]:
            raise ValueError("Unexpected model, duplicate or unknown prompt version")
        data[key][task] = r

    scores = {}
    for (model, version), group in data.items():
        if set(group) != {(k, phase) for k, phase, _ in tasks}:
            raise ValueError("Missing or extra trials")
        pair = prompts[version]
        digest = hashlib.sha256((pair["initial"] + pair["revision"]).encode()).hexdigest()
        results = []
        for k, phase, payload in tasks:
            row = group[k, phase]
            u = row["usage"]
            if (u["prompt_sha256"] != digest or u["provider"] != "local" or u["test_model_injected"]
                    or u["seed"] != 42 or u["temperature"] != 0 or u["model_calls"] != 1
                    or u["external_services"] or u["model_requested"] != model):
                raise ValueError("Unexpected inference settings or prompt version")
            result = grade(row, payload, truth[k], pair)
            if phase == "revision" and result.get("contract") and "selection" in result:
                obj = json.loads(row["raw"])
                assessments = obj["assessments"]
                ids = [a["id"] for a in assessments]
                expected = set(truth[k]["statuses"])
                result["panel_ids"] = len(ids) == len(expected) and set(ids) == expected
                result["legal_status"] = bool(ids) and all(
                    a["status"] in ("open", "supported", "weakened") for a in assessments)
                result["unseen_ids"] = sum(i not in expected for i in ids)
            result.update(case=k, phase=phase, elapsed=row["elapsed"],
                          input_tokens=u["input_tokens"], output_tokens=u["output_tokens"])
            results.append(result)
        scores[f"{model} {version}"] = results
    return scores


def report(out, truth):
    scores = score(out, truth)
    n = len(truth)
    lines = ["# Paired prompt comparison", "",
             "Each column contains one local call per case and phase. The selection and domain "
             "checks use the separate reference key. A correct status does not guarantee a relevant citation.",
             "", "| Automated check | " + " | ".join(scores) + " |", "|---|---:|---:|---:|---:|"]

    def metric(label, fn):
        lines.append("| " + label + " | " + " | ".join(str(fn(d)) for d in scores.values()) + " |")

    for name, field, total in [
        ("Matching model", "identity", 2*n), ("JSON syntax", "valid_json", 2*n),
        ("Contract", "contract", 2*n), ("Initial count and IDs", "initial_shape", n),
        ("Each supplied ID exactly once", "panel_ids", n),
        ("Only valid status words", "legal_status", n),
        ("All statuses correct in case", "panel", n),
        ("Individual statuses", "status_hits", sum(len(x["statuses"]) for x in truth.values())),
        ("Valid selection syntax", "valid_selection", n), ("Correct selection", "selection", n),
        ("Select vs abstain", "abstention", n), ("Decision", "decision", n),
        ("Domain where specified", "domain", sum("failure_domain" in x for x in truth.values())),
        ("Supported with key citation", "anchor_hits", sum(len(x["anchors"]) for x in truth.values())),
    ]:
        if total:
            metric(name, lambda d: f"{sum(x.get(field, 0) for x in d)}/{total}")
    metric("Visible references", lambda d: f"{sum(x['valid_refs'] for x in d)}/{sum(x['refs'] for x in d)}")
    metric("Citation gaps", lambda d: sum(x["citation_gaps"] for x in d))
    metric("Call errors", lambda d: sum(bool(x["error"]) for x in d))
    for field in ("input_tokens", "output_tokens", "elapsed"):
        metric(field.replace("_", " ").capitalize(), lambda d: round(sum(x[field] or 0 for x in d), 2))
    metric("Median call seconds", lambda d: round(median(x["seconds"] for x in d), 2))
    metric("Peak tokens / context", lambda d: max(
        ((x["tokens"]/x["window"], f"{x['tokens']}/{x['window']}") for x in d if "window" in x),
        default=(0, "unavailable"))[1])
    lines.extend(["", "## Revision details", "",
                  "Each cell shows status matches followed by decision, selection and domain checks. "
                  "A dash means no single reference domain was supplied.",
                  "", "| Case | " + " | ".join(scores) + " |", "|---|---|---|---|---|"])
    for key, ref in truth.items():
        cells = []
        for results in scores.values():
            s = next(x for x in results if x["case"] == key and x["phase"] == "revision")
            checks = ["pass" if s.get(f) else "fail" for f in ("decision", "selection", "domain")]
            if "failure_domain" not in ref:
                checks[-1] = "-"
            cells.append(f"{s.get('status_hits', 0)}/{len(ref['statuses'])} " + ", ".join(checks))
        lines.append("| " + key + " | " + " | ".join(cells) + " |")
    lines.extend(["", "Elapsed seconds include client setup. Token totals use available counts. "
                  "Citation gaps count causal steps and non-open assessments without a visible ID. "
                  "Review the response text separately for invented observations, contradictions and causal support."])
    (out / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    (out / "scores.json").write_text(json.dumps(scores, indent=2), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--reference", required=True, type=Path)
    args = parser.parse_args()
    report(args.out, read(args.reference))
