"""Run manually with python -m benchmarks.member1_live. No fallback."""
import argparse
import json
import tempfile
from pathlib import Path

import showcase
from agent.llm_graph import investigate_llm, ModelFailure
from main import run_batch, start_session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", choices=(*showcase.CASES, "schema"))
    for case in parser.parse_args().case or ("demand", "incomplete", "concurrent", "schema", "contradiction"):
        with tempfile.TemporaryDirectory() as folder:
            if case == "schema":
                session = start_session(folder)
                run_batch(session, 1, "normal")
                bundle = Path(run_batch(session, 2, case)["run"])
            else:
                bundle = Path(folder)/"batch"
                showcase.make_case(bundle, case)
            try:
                result = investigate_llm(bundle, "qwen2.5:7b", allow_fallback=False)
                summary = {k: result[k] for k in ("usage", "decision", "model_classification",
                                                   "diagnosis", "hypotheses", "guardrails")}
                summary["rounds"] = [
                    e for e in result["trace"]
                    if e["event"] in ("hypothesis_generated", "hypothesis_review", "comparison_review")
                ]
            except ModelFailure as exc:
                summary = {"failure": str(exc)}
            print(json.dumps(dict(case=case, **summary)), flush=True)


if __name__ == "__main__":
    main()
