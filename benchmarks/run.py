"""Sequential, local-only benchmark. No reference labels are read here."""
import argparse
import hashlib
import json
from pathlib import Path
import time

from agent import evidence
from agent import llm_graph
from agent.llm_graph import ModelFailure

ROOT = Path(__file__).resolve().parent
MODELS = ("qwen2.5:3b", "qwen2.5:7b")
# Preserve the original experiment inputs independently of the live agent.
TOOL_NAMES = ("query_logs", "get_recent_changes", "get_metrics")
PROMPTS = json.loads((ROOT / "stage3/original.json").read_text(encoding="utf8"))


def local_format(stage):
    return llm_graph.local_format(stage, tool_names=TOOL_NAMES, include_reason=False)


class ModelClient(llm_graph.ModelClient):
    response_format = staticmethod(local_format)

    def usage(self):
        stats = super().usage()
        stats["prompt_sha256"] = hashlib.sha256((PROMPTS["initial"] + PROMPTS["revision"]).encode()).hexdigest()
        return stats


def inputs(path=ROOT / "cases.json"):
    cases = json.loads(path.read_text(encoding="utf8"))
    for key, case in cases.items():
        for phase in PROMPTS:
            rows = case["initial"].copy()
            panel = []
            if phase == "revision":
                rows.extend(case["additional"])
                panel = [{"id": f"H{i}", "hypothesis": h, "status": "open", "evidence_ids": []}
                         for i, h in enumerate(case["panel"], 1)]
            yield key, phase, {
                "selected_signals": ["E-1"],
                "retrieved_evidence": [{"id": f"E-{i}", "source": src, "record": i,
                                        "data": {"observation": obs}}
                                       for i, (src, obs) in enumerate(rows, 1)],
                "candidate_hypotheses": panel, "previous_assessments": [],
                "allowed_tools": list(TOOL_NAMES),
            }


def sanitize(text):
    # Apply project patterns without redact()'s 1000-character display limit.
    for pattern in (evidence.PRIVATE_KEY, evidence.SECRET_TEXT, evidence.EMAIL, evidence.PHONE):
        text = pattern.sub("[REDACTED]", text)
    return text


class Recorder:
    def __init__(self, llm, row):
        self.llm, self.row = llm, row

    async def ainvoke(self, messages, **kwargs):
        response = await self.llm.ainvoke(messages, **kwargs)
        if isinstance(response.content, str):
            clean = sanitize(response.content)
            self.row.update(raw=clean, redacted=clean != response.content)
        return response


def run_one(model, key, phase, payload):
    stage = "diagnostician" if phase == "initial" else "verifier"
    material = [PROMPTS[phase], payload, local_format(stage)]
    row = dict(case=key, phase=phase, model=model, error=None, raw=None,
               input_hash=hashlib.sha256(json.dumps(material).encode()).hexdigest())
    start = time.monotonic()
    client = ModelClient("local", model, seconds=300, request_timeout=300)
    try:
        client.llm = Recorder(client.llm, row)
        client.call(PROMPTS[phase], payload, stage=stage)
    except ModelFailure as exc:
        row["error"] = str(exc)
    finally:
        client.close()
    row["usage"] = client.usage()
    row["elapsed"] = round(time.monotonic() - start, 3)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    out = parser.parse_args().directory
    out.mkdir(parents=True, exist_ok=False)
    tasks = list(inputs())
    (out / "inputs.json").write_text(json.dumps(tasks, indent=2), encoding="utf8")
    with (out / "responses.jsonl").open("x", encoding="utf8") as stream:
        for model in MODELS:
            for key, phase, payload in tasks:
                row = run_one(model, key, phase, payload)
                print(json.dumps(row), file=stream, flush=True)
                print(model, key, phase, row["elapsed"], row["error"] or "ok", flush=True)
                if row["error"] and any(x in row["error"] for x in ("timeout:", "deadline:")):
                    raise SystemExit("Stopped after timeout to avoid overlapping requests.")


if __name__ == "__main__":
    main()
