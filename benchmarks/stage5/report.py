"""Replay the saved experiment without inference and calculate exact checks."""
import argparse
import hashlib
import json
from pathlib import Path

from agent.llm_graph import local_format
from benchmarks.stage4.report import read_rows, audit
from benchmarks.stage4.contract import validate
from .run import branch, parse, read, FROZEN, VERSIONS, STEPS, PROMPT


def check_branch(base, rows):
    pending = iter(rows)

    def replay(model, task, version, pairs):
        row = next(pending, None)
        if row is None or task != (row["case"], row["phase"], row["payload"]):
            raise ValueError("Missing call or changed input")
        u = row["usage"]
        if (row["version"] != version or row["model"] != model or u["model_requested"] != model
                or u["provider"] != "local" or u["test_model_injected"] or u["external_services"]
                or u["model_calls"] != 1 or u["temperature"] != 0 or u["seed"] != 42):
            raise ValueError("Uncontrolled experiment")
        stage = "diagnostician" if task[1] == "initial" else "verifier"
        material = [pairs[version][task[1]], task[2], local_format(stage)]
        if hashlib.sha256(json.dumps(material).encode()).hexdigest() != row["input_hash"]:
            raise ValueError("Request hash mismatch")
        return {k: v for k, v in row.items() if k not in ("step", "payload", "merge")}

    if list(branch(base, replay)) != rows:
        raise ValueError("Reconciliation or sequence mismatch")


def metrics(rows, truth):
    checks = [validate(r["raw"], r["phase"], r["payload"]) for r in rows]
    complete = len(rows) == 2
    verified = complete and checks[-1]["shape"]
    final = parse(rows[-1]["raw"]) if verified else {}
    chosen = final.get("selected_hypothesis")
    citations = next((a["evidence_ids"] for a in final.get("assessments", []) if a["id"] == chosen), [])
    return dict(checks=checks, accepted=sum(c["accepted"] for c in checks),
                decision=final.get("decision") == truth["decision"],
                domain=final.get("failure_domain") == truth["domain"],
                abstention=verified and (chosen is None) == truth["abstain"],
                selected=chosen, anchor=truth["anchor"] in citations if truth["anchor"] else None,
                identity=all(r["usage"]["model_returned"] == ["qwen2.5:7b"] for r in rows),
                errors=sum(bool(r["error"]) for r in rows),
                seconds=round(sum(r["elapsed"] for r in rows), 3),
                input_tokens=sum(r["usage"]["input_tokens"] or 0 for r in rows),
                output_tokens=sum(r["usage"]["output_tokens"] or 0 for r in rows))


def report(out, reference):
    if (out / "prompt.txt").read_text(encoding="utf8") != PROMPT:
        raise ValueError("Prompt differs from experiment")
    trials = read_rows(out / "responses.jsonl")
    baseline = read_rows(FROZEN / "responses.jsonl") + [
        r for r in trials if r["arm"] == "control_baseline"]
    audit(baseline, read(FROZEN / "prompts.json"), reference)
    results = []
    for case, truth in reference.items():
        for version in VERSIONS:
            base = [r for r in baseline if (r["case"], r["version"]) == (case, version)]
            if [r["step"] for r in base] != list(STEPS):
                raise ValueError("Incomplete baseline")
            fresh = [r for r in trials if (r["case"], r["version"], r["arm"]) == (case, version, "experiment")]
            check_branch(base, fresh)
            for arm, rows in [("baseline", base[2:]), ("independent", fresh)]:
                results.append(dict(case=case, version=version, arm=arm, calls=len(rows),
                                    **metrics(rows, truth)))
    if len(trials) != sum(r["calls"] for r in results if r["arm"] == "independent") + sum(
            r["arm"] == "control_baseline" for r in trials):
        raise ValueError("Unknown experiment rows")
    lines = ["# Stage 5 paired measurements", "",
             "Only calls 3 and 4 are compared. The first two calls are identical within each pair. "
             "Seconds include setup. Anchor checks look for a designated ID in the selected assessment. "
             "They cannot determine whether the explanation is correct.", "",
             "| Case | Prompt | Arm | Decision | Domain | Select vs abstain | Anchor | Contract | Seconds | Input | Output |",
             "|---|---|---|---|---|---|---|---|---:|---:|---:|"]
    for r in results:
        marks = ["-" if r[k] is None else "yes" if r[k] else "no"
                 for k in ("decision", "domain", "abstention", "anchor")]
        cells = [r["case"], r["version"], r["arm"], *marks, f"{r['accepted']}/{r['calls']}",
                 round(r["seconds"], 2), r["input_tokens"], r["output_tokens"]]
        lines.append("| " + " | ".join(map(str, cells)) + " |")
    for arm in ("baseline", "independent"):
        group = [r for r in results if r["arm"] == arm]
        lines.extend(["", f"**{arm.capitalize()} totals**"])
        for k in ("decision", "domain", "abstention", "anchor", "accepted", "calls", "errors",
                  "seconds", "input_tokens", "output_tokens"):
            lines.append(f"- {k.replace('_',' ')} {round(sum(r[k] or 0 for r in group), 2)}")
    (out / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    (out / "scores.json").write_text(json.dumps(results, indent=2), encoding="utf8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--reference", type=Path, required=True)
    args = p.parse_args()
    report(args.out, read(args.reference))
