"""Sequential autonomous experiment. No reference data or tools are loaded."""
import argparse
import json
from pathlib import Path

from benchmarks.run import TOOL_NAMES
from benchmarks.report import conforms, reject_constant
from benchmarks.stage3.run import ORIGINAL, REFINED, trial
from agent.llm_graph import local_format

ROOT = Path(__file__).parent
VERSIONS = {"original": ORIGINAL, "v2": REFINED}
STEPS = ("generate", "reassess", "regenerate", "verify")


def records(batches):
    return [{"id": f"E-{i}", "source": src, "record": i, "data": {"observation": obs}}
            for i, (src, obs) in enumerate((r for batch in batches for r in batch), 1)]


def schema(phase):
    stage = "diagnostician" if phase == "initial" else "verifier"
    return local_format(stage)["json_schema"]["schema"]


def parse(raw):
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("duplicate JSON key")
        return dict(pairs)
    return json.loads(raw, parse_constant=reject_constant, object_pairs_hook=unique)


def trajectory(key, batches, version, invoke=trial):
    candidates, prior = [], []
    for i, step in enumerate(STEPS):
        phase = "revision" if i % 2 else "initial"
        payload = {"selected_signals": ["E-1"],
                   "retrieved_evidence": records(batches[:1] if i == 0 else batches),
                   "candidate_hypotheses": candidates,
                   "previous_assessments": prior if step == "regenerate" else [],
                   "allowed_tools": list(TOOL_NAMES)}
        row = invoke("qwen2.5:7b", (key, phase, payload), version, VERSIONS)
        row.update(step=step, payload=payload)
        yield row
        if row["error"] or row.get("redacted"):
            return
        try:
            obj = parse(row["raw"])
        except (ValueError, TypeError):
            return
        if not conforms(obj, schema(phase)):
            return
        # Carry observations and untrusted model text only, never a corrected
        # choice, a reviewer label or a synthesized fallback hypothesis.
        if phase == "initial":
            candidates = [{"id": h["id"], "hypothesis": h["statement"], "status": "open",
                           "evidence_ids": h["evidence_ids"]} for h in obj["hypotheses"]]
            if not candidates:
                return
        else:
            prior = obj["assessments"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--cases", type=Path, default=ROOT / "cases.json")
    args = p.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf8"))
    if not cases or any(not isinstance(b, list) or len(b) != 2 or not all(b) for b in cases.values()):
        p.error("Each incident requires two nonempty batches")
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "prompts.json").write_text(json.dumps(VERSIONS, indent=2), encoding="utf8")
    with (args.out / "responses.jsonl").open("x", encoding="utf8") as stream:
        for i, (key, batches) in enumerate(cases.items()):
            for version in list(VERSIONS)[::1 if i % 2 == 0 else -1]:
                for row in trajectory(key, batches, version):
                    print(json.dumps(row), file=stream, flush=True)
                    print(key, version, row["step"], row["elapsed"], row["error"] or "ok", flush=True)
                    if row["error"] and any(x in row["error"] for x in ("timeout:", "deadline:")):
                        raise SystemExit("Stopped after timeout")


if __name__ == "__main__":
    main()
