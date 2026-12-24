"""Run only the second candidate on an already completed development panel."""
import argparse
import json
from pathlib import Path

from benchmarks import run
from .run import ORIGINAL, REFINED, trial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    prev = args.previous
    tasks = json.loads((prev / "inputs.json").read_text(encoding="utf8"))
    old = json.loads((prev / "prompts.json").read_text(encoding="utf8"))
    if old["original"] != ORIGINAL:
        parser.error("Baseline prompt changed")
    rows = [json.loads(line) for line in (prev / "responses.jsonl").read_text(encoding="utf8").splitlines()]
    expected = {(m, v, k, p) for m in run.MODELS for v in old for k, p, _ in tasks}
    if len(rows) != len(expected) or {(r["model"], r["version"], r["case"], r["phase"]) for r in rows} != expected:
        parser.error("Complete the previous paired run first")
    versions = {"original": ORIGINAL, "refined": REFINED}
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "prompts.json").write_text(json.dumps(versions, indent=2), encoding="utf8")
    (args.out / "inputs.json").write_text(json.dumps(tasks, indent=2), encoding="utf8")
    with (args.out / "responses.jsonl").open("x", encoding="utf8") as stream:
        for row in rows:
            if row["version"] == "original":
                print(json.dumps(dict(row, reused_baseline=True)), file=stream)
        for model in reversed(run.MODELS):
            for task in tasks:
                row = trial(model, task, "refined", versions)
                print(json.dumps(row), file=stream, flush=True)
                print(model, *task[:2], row["elapsed"], row["error"] or "ok", flush=True)
                if row["error"] and any(x in row["error"] for x in ("timeout:", "deadline:")):
                    raise SystemExit("Stopped after timeout")


if __name__ == "__main__":
    main()
