"""Standalone sequential paired trials. Never import a grading key here."""
import argparse
import json
from pathlib import Path

from agent import llm_graph
from benchmarks import run
from .prompts import INITIAL, REVISION
from . import refined

ROOT = Path(__file__).parent
ORIGINAL = json.loads((ROOT / "original.json").read_text(encoding="utf8"))
VERSIONS = {"original": ORIGINAL, "candidate": {"initial": INITIAL, "revision": REVISION}}


REFINED = {"initial": refined.INITIAL, "revision": refined.REVISION}


def trial(model, task, version, versions=VERSIONS):
    # Stage 1 routes schema selection by equality with DIAGNOSIS_PROMPT.
    # Bind both prompts only in this isolated, single-threaded CLI process.
    old = llm_graph.DIAGNOSIS_PROMPT, llm_graph.VERIFIER_PROMPT, run.PROMPTS
    pair = versions[version]
    try:
        llm_graph.DIAGNOSIS_PROMPT = pair["initial"]
        llm_graph.VERIFIER_PROMPT = pair["revision"]
        run.PROMPTS = pair
        return dict(run.run_one(model, *task), version=version)
    finally:
        llm_graph.DIAGNOSIS_PROMPT, llm_graph.VERIFIER_PROMPT, run.PROMPTS = old


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--cases", type=Path, default=run.ROOT / "cases.json")
    parser.add_argument("--refined", action="store_true", help="Pair the original with v2 instead of v1")
    args = parser.parse_args()
    versions = {"original": ORIGINAL, "refined": REFINED} if args.refined else VERSIONS
    tasks = list(run.inputs(args.cases))
    if not tasks or any(not 2 <= len(p["candidate_hypotheses"]) <= 4
                        for _, phase, p in tasks if phase == "revision"):
        parser.error("Need cases with two to four shared candidates")
    args.out.mkdir(parents=True, exist_ok=False)
    for name, obj in (("inputs", tasks), ("prompts", versions)):
        (args.out / (name + ".json")).write_text(json.dumps(obj, indent=2), encoding="utf8")
    with (args.out / "responses.jsonl").open("x", encoding="utf8") as stream:
        for model in reversed(run.MODELS):
            for i, task in enumerate(tasks):
                # Alternate which version runs first for each phase across cases.
                for version in (list(versions) if i // 2 % 2 == 0 else list(reversed(versions))):
                    row = trial(model, task, version, versions)
                    print(json.dumps(row), file=stream, flush=True)
                    print(model, *task[:2], version, row["elapsed"], row["error"] or "ok", flush=True)
                    if row["error"] and any(x in row["error"] for x in ("timeout:", "deadline:")):
                        raise SystemExit("Stopped after timeout")


if __name__ == "__main__":
    main()
