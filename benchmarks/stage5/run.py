"""Local, sequential Stage 5 experiment. No answer key is loaded."""
import argparse
import json
from pathlib import Path
from benchmarks.stage3.run import trial
from benchmarks.stage4.run import trajectory, parse, STEPS, VERSIONS
from benchmarks.stage4.contract import validate
from .method import PROMPT, independent, reconcile

ROOT = Path(__file__).parent
FROZEN = ROOT.parent / "stage4" / "dev"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def branch(base, invoke=trial):
    first, second, third, fourth = base
    key, version = first["case"], first["version"]
    if [r["step"] for r in base] != list(STEPS):
        raise ValueError("Incomplete baseline")
    if any(not validate(r["raw"], r["phase"], r["payload"])["accepted"]
           or r["error"] or r["redacted"] for r in (first, second)):
        raise ValueError("Unsafe shared prefix")
    pair = {**VERSIONS[version], "initial": PROMPT}
    source = third["payload"]
    payload = independent(source)
    row = invoke(first["model"], (key, "initial", payload), version, {version: pair})
    row.update(step="regenerate", payload=payload)
    checks = validate(row["raw"], "initial", payload)
    if row["error"] or row.get("redacted") or not checks["accepted"]:
        yield row
        return
    initial_ids = {e["id"] for e in first["payload"]["retrieved_evidence"]}
    panel, log = reconcile(source, initial_ids, parse(row["raw"])["hypotheses"])
    row.update(merge=log)
    yield row
    final = {**payload, "candidate_hypotheses": panel}
    # Same verifier and candidate representation as the paired baseline.
    result = invoke(first["model"], (key, "revision", final), version, VERSIONS)
    result.update(step="verify", payload=final)
    yield result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    if VERSIONS != read(FROZEN / "prompts.json"):
        p.error("Stage 4 prompts have changed")
    frozen = [json.loads(line) for line in (FROZEN / "responses.jsonl").read_text(encoding="utf8").splitlines()]
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "prompt.txt").write_text(PROMPT, encoding="utf8")
    with (args.out / "responses.jsonl").open("x", encoding="utf8") as stream:
        def save(row, arm):
            print(json.dumps(dict(row, arm=arm)), file=stream, flush=True)
            print(row["case"], row["version"], arm, row["step"], row["elapsed"], row["error"] or "ok", flush=True)
            if row["error"]:
                raise SystemExit("Stopped on model error")

        for key, version in dict.fromkeys((r["case"], r["version"]) for r in frozen):
            base = [r for r in frozen if (r["case"], r["version"]) == (key, version)]
            for row in branch(base):
                save(row, "experiment")
        for key, batches in read(ROOT / "control.json").items():
            for version in VERSIONS:
                base = []
                for row in trajectory(key, batches, version):
                    save(row, "control_baseline")
                    base.append(row)
                for row in branch(base):
                    save(row, "experiment")


if __name__ == "__main__":
    main()
