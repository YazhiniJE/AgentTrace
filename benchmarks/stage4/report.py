"""Score saved responses only. No grading labels enter inference."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median

from agent.llm_graph import local_format
from .contract import validate
from .run import STEPS, parse, trajectory


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]


def audit(rows, prompts, truth):
    """Replay transitions without inference to check provenance and pairing."""
    results = []
    index = {(r["case"], r["version"], r["step"]): r for r in rows}
    if len(index) != len(rows):
        raise ValueError("Duplicate trial")
    for key in truth:
        for version in ("original", "v2"):
            group = [index[key, version, step] for step in STEPS if (key, version, step) in index]
            if not group or group[0]["step"] != STEPS[0]:
                raise ValueError("Missing initial generation")
            for row in group:
                other = index.get((key, "v2" if version == "original" else "original", row["step"]))
                if other and row["payload"]["retrieved_evidence"] != other["payload"]["retrieved_evidence"]:
                    raise ValueError("Evidence mismatch")
            def observations(r):
                return [(e["source"], e["data"]["observation"]) for e in r["payload"]["retrieved_evidence"]]
            first, last = observations(group[0]), observations(group[-1])
            pending = iter(group)

            def replay(model, task, name, versions):
                r = next(pending, None)
                if r is None or task != (r["case"], r["phase"], r["payload"]):
                    raise ValueError("Broken trajectory")
                u = r["usage"]
                if (r["model"] != model or u["model_requested"] != model or u["provider"] != "local"
                        or u["seed"] != 42 or u["temperature"] != 0 or u["test_model_injected"]
                        or u["external_services"] or u["model_calls"] != 1):
                    raise ValueError("Uncontrolled inference settings")
                stage = "diagnostician" if r["phase"] == "initial" else "verifier"
                material = [prompts[name][r["phase"]], task[2], local_format(stage)]
                if hashlib.sha256(json.dumps(material).encode()).hexdigest() != r["input_hash"]:
                    raise ValueError("Request hash mismatch")
                return r.copy()

            replayed = list(trajectory(key, [first, last[len(first):]], version, replay))
            if replayed != group:
                raise ValueError("Unexpected order or missing rounds")
            for row in group:
                u = row["usage"]
                s = validate(row["raw"], row["phase"], row["payload"])
                s.update(case=key, version=version, step=row["step"], error=row["error"],
                         identity=u["model_returned"] == [row["model"]], elapsed=row["elapsed"],
                         input_tokens=u["input_tokens"], output_tokens=u["output_tokens"],
                         seconds=u["inference"][0]["seconds"] if u["inference"] else None)
                if s["shape"]:
                    obj = parse(row["raw"])
                    s["requests"] = obj["requests"]
                    if row["step"] == "regenerate":
                        old = {h["hypothesis"] for h in row["payload"]["candidate_hypotheses"]}
                        new = {h["statement"] for h in obj["hypotheses"]}
                        s.update(retained=len(old & new), added=len(new - old), removed=len(old - new))
                    if row["phase"] == "revision":
                        s.update(decision_match=obj["decision"] == truth[key]["decision"],
                                 domain_match=obj["failure_domain"] == truth[key]["domain"])
                results.append(s)
    if len(results) != len(rows):
        raise ValueError("Unexpected case or version")
    return results


def historical(root):
    # Count actual trials once. Stage 3 v2 copied the original rows.
    for folder in ("results", "stage3/dev", "stage3/v2", "stage3/v3"):
        path = root / folder
        inputs = root / "stage3/dev" if folder == "stage3/v3" else path
        tasks = json.loads((inputs / "inputs.json").read_text(encoding="utf8"))
        lookup = {(k, phase): p for k, phase, p in tasks}
        for row in read_rows(path / "responses.jsonl"):
            if not row.get("reused_baseline"):
                result = validate(row["raw"], row["phase"], lookup[row["case"], row["phase"]])
                result.update(folder=folder, model=row["model"], case=row["case"], phase=row["phase"],
                              version=row.get("version", "original"))
                yield result


def report(out, truth):
    scores = audit(read_rows(out / "responses.jsonl"),
                   json.loads((out / "prompts.json").read_text(encoding="utf8")), truth)
    previous = list(historical(Path(__file__).resolve().parents[1]))
    lines = ["# Offline validation", "", "Each column adds constraints to the preceding column. "
             "Acceptance is a contract check only. The same text was replayed under every rule set.",
             "", "| Set | Calls | JSON | Production shape | Enums | Bound IDs | Cross-field checks |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    versions = {v: [r for r in scores if r["version"] == v] for v in ("original", "v2")}
    for name, group in [("Stages 2 and 3", previous), *versions.items()]:
        counts = [sum(r[f] for r in group) for f in ("json", "shape", "enums", "bound", "accepted")]
        lines.append(f"| {name} | {len(group)} | " + " | ".join(map(str, counts)) + " |")
    lines.extend(["", "| Prompt | Final decisions | Final domains | Median call s | Elapsed s | Input tokens | Output tokens | Errors |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|"])
    for version, group in versions.items():
        final = [r for r in group if r["step"] == "verify"]
        matches = [f"{sum(bool(r.get(f)) for r in final)}/{len(truth)}" for f in ("decision_match", "domain_match")]
        times = [r["seconds"] for r in group if r["seconds"] is not None]
        values = [version, *matches, round(median(times), 2) if times else "-",
                  round(sum(r["elapsed"] for r in group), 2), sum(r["input_tokens"] or 0 for r in group),
                  sum(r["output_tokens"] or 0 for r in group), sum(bool(r["error"]) for r in group)]
        lines.append("| " + " | ".join(map(str, values)) + " |")
    lines.extend(["", "## Regeneration", "",
                  "Exact statement matches only. A reworded idea counts as new. IDs may be reused.",
                  "", "| Case | Prompt | Retained | Added | Removed |", "|---|---|---:|---:|---:|"])
    for r in scores:
        if "retained" in r:
            lines.append("| " + " | ".join(str(r[k]) for k in
                         ("case", "version", "retained", "added", "removed")) + " |")
    lines.extend(["", "## Individual calls", "",
                  "| Case | Prompt | Step | Seconds | Input | Output | Requests | Proposed checks |",
                  "|---|---|---|---:|---:|---:|---:|---|"])
    for r in scores:
        fields = [r["case"], r["version"], r["step"], r["seconds"], r["input_tokens"],
                  r["output_tokens"], len(r.get("requests", [])), "pass" if r["accepted"] else "reject"]
        lines.append("| " + " | ".join(map(str, fields)) + " |")
    lines.extend(["", "Final label matches include rejected outputs for diagnosis. Missing final calls earn no credit. "
                  "Elapsed time includes setup. Calls were sequential.", "", "## Contract violations", ""])
    if not any(r["issues"] for r in scores):
        lines.append("No contract violations in this batch. See the separate semantic review.")
    for r in scores:
        if r["issues"]:
            lines.append(f"- {r['case']} {r['version']} {r['step']} — " + ", ".join(r["issues"]))
    for name, data in (("checks", scores), ("historical-checks", previous)):
        (out / (name + ".json")).write_text(json.dumps(data, indent=2), encoding="utf8")
    (out / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--reference", type=Path, required=True)
    args = parser.parse_args()
    report(args.out, json.loads(args.reference.read_text(encoding="utf8")))
