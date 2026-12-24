"""Focused 7B verifier ablation using the saved development inputs."""
import argparse
import json
from pathlib import Path

from .run import ORIGINAL, REFINED, trial

REVISION = ORIGINAL["revision"].replace('"H1 or null"', 'null').replace(
    '"observed component ID or null"', 'null').replace(
    'Return ONLY JSON:', """Assess every candidate_hypotheses id exactly once. For each status cite records
that directly support or contradict the mechanism. Missing evidence leaves it
open. Check scope before treating two observations as contradictory.
Return ONLY JSON:""") + """
A confirmed operational failure is a real_incident even when its deeper cause
is unknown. Label the mechanism: schema for contract mismatch, pipeline for
orchestration, sql for query logic, cloud for provider failure, access for
authentication or permission, infra for resources, dependency for upstream
service faults, quality for values or completeness, code for demonstrated
implementation errors. Use unknown when ambiguous.
Select a single exact supported id only if unique. If separate mechanisms
are demonstrated, mark each supported and cite each in its own causal step.
Never merge IDs. Use JSON null for ambiguous component or selection.
Do not put assumptions in the chain. Use [] if nothing is established."""

PAIR = {"initial": REFINED["initial"], "revision": REVISION}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    tasks = json.loads((args.previous / "inputs.json").read_text(encoding="utf8"))
    args.out.mkdir(parents=True, exist_ok=False)
    versions = {"focused": PAIR}
    (args.out / "prompts.json").write_text(json.dumps(versions, indent=2), encoding="utf8")
    with (args.out / "responses.jsonl").open("x", encoding="utf8") as stream:
        for task in tasks:
            if task[1] != "revision":
                continue
            row = trial("qwen2.5:7b", task, "focused", versions)
            print(json.dumps(row), file=stream, flush=True)
            print(task[0], row["elapsed"], row["error"] or "ok", flush=True)
            if row["error"] and any(x in row["error"] for x in ("timeout:", "deadline:")):
                raise SystemExit("Stopped after timeout")


if __name__ == "__main__":
    main()
