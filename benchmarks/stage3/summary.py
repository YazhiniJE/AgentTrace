"""Compare standalone revision responses, keeping each observed call once."""
import argparse
import json
from pathlib import Path
from statistics import median

from benchmarks.report import grade
from benchmarks.run import MODELS
from .report import read, check_reference


def summarize(root, truth):
    tasks = read(root / "dev/inputs.json")
    check_reference(tasks, truth)
    payloads = {k: payload for k, phase, payload in tasks if phase == "revision"}
    if tasks != read(root / "v2/inputs.json"):
        raise ValueError("Payload mismatch")
    groups = {}
    for folder in ("dev", "v2", "v3"):
        versions = read(root / folder / "prompts.json")
        for line in (root / folder / "responses.jsonl").read_text(encoding="utf8").splitlines():
            r = json.loads(line)
            if r["phase"] != "revision" or r.get("reused_baseline"):
                continue
            k = r["case"]
            u = r["usage"]
            if (u["model_requested"] != r["model"] or u["provider"] != "local"
                    or u["seed"] != 42 or u["temperature"] != 0 or u["test_model_injected"]):
                raise ValueError("Unexpected client settings")
            result = grade(r, payloads[k], truth[k], versions[r["version"]])
            result.update(case=k, input_tokens=u["input_tokens"], output_tokens=u["output_tokens"])
            group = groups.setdefault((r["model"], r["version"]), {})
            if k in group:
                raise ValueError("Duplicate response")
            group[k] = result
    expected = {(m, v) for m in MODELS for v in ("original", "candidate", "refined")}
    if set(groups) != expected | {("qwen2.5:7b", "focused")}:
        raise ValueError("Unexpected or incomplete development trials")
    lines = ["# Revision calls only", "", "One sample per development case. Times exclude client setup. "
             "Status, selection, decision and domain columns compare exact labels. Anchors count supported "
             "assessments with at least one designated citation.", "",
             "| Model | Prompt | Status | Selection | Decision | Domain | Anchors | Schema | Errors | Median s | Input | Output |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for (model, version), group in sorted(groups.items(), key=lambda x: (
            -MODELS.index(x[0][0]), ["original", "candidate", "refined", "focused"].index(x[0][1]))):
        if set(group) != set(truth):
            raise ValueError("Incomplete revision run")
        records = list(group.values())

        def total(field):
            return sum(item.get(field) or 0 for item in records)

        n = len(records)
        cells = [model, version, f"{total('status_hits')}/{sum(len(t['statuses']) for t in truth.values())}",
                 f"{total('selection')}/{n}", f"{total('decision')}/{n}",
                 f"{total('domain')}/{sum('failure_domain' in t for t in truth.values())}",
                 f"{total('anchor_hits')}/{sum(len(t['anchors']) for t in truth.values())}",
                 f"{total('contract')}/{n}", sum(bool(i["error"]) for i in records),
                 round(median(i["seconds"] for i in records), 2), total("input_tokens"), total("output_tokens")]
        lines.append("| " + " | ".join(map(str, cells)) + " |")
    (root / "revisions.md").write_text("\n".join(lines) + "\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--reference", required=True, type=Path)
    args = parser.parse_args()
    summarize(args.root, read(args.reference))
