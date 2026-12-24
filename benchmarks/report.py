"""Offline paired comparisons. No model or network calls."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median

from .run import MODELS, PROMPTS, ROOT, local_format


def conforms(value, schema):
    """Validate the subset of JSON Schema used by local_format."""
    if "enum" in schema:
        return value in schema["enum"]
    kind = schema["type"]
    if kind == "object":
        return (isinstance(value, dict) and set(schema["required"]) <= value.keys()
                and value.keys() <= schema["properties"].keys()
                and all(conforms(v, schema["properties"][k]) for k, v in value.items()))
    if kind == "array":
        return isinstance(value, list) and all(conforms(v, schema["items"]) for v in value)
    if kind == ["string", "null"]:
        return value is None or isinstance(value, str)
    if kind == "string":
        return isinstance(value, str)
    raise ValueError("Unexpected schema type")


def reject_constant(value):
    raise ValueError("Non-JSON number")


def grade(row, payload, truth, prompts=PROMPTS):
    initial = row["phase"] == "initial"
    stage = "diagnostician" if initial else "verifier"
    fmt = local_format(stage)
    material = [prompts[row["phase"]], payload, fmt]
    if row["input_hash"] != hashlib.sha256(json.dumps(material).encode()).hexdigest():
        raise ValueError("Input or response contract changed")
    usage = row["usage"]
    stats = usage["inference"][0] if usage["inference"] else {}
    result = dict(identity=usage["model_returned"] == [row["model"]],
                  valid_json=False, contract=False, valid_refs=0, refs=0,
                  citation_gaps=0, seconds=stats.get("seconds"), error=row["error"])
    if stats.get("context_window"):
        result.update(tokens=stats["input_tokens"] + stats["output_tokens"],
                      window=stats["context_window"])
    try:
        obj = json.loads(row["raw"], parse_constant=reject_constant)
    except (ValueError, TypeError):
        return result
    result["valid_json"] = True
    result["contract"] = conforms(obj, fmt["json_schema"]["schema"])
    if not result["contract"] or row["error"] or not result["identity"]:
        return result
    visible = {e["id"] for e in payload["retrieved_evidence"]}
    items = obj["hypotheses" if initial else "assessments"]
    chain = obj.get("causal_chain", [])
    for item in items + chain:
        refs = item["evidence_ids"]
        valid = [r for r in refs if r in visible]
        result["valid_refs"] += len(valid)
        result["refs"] += len(refs)
        if not valid and ("claim" in item or item.get("status") in ("supported", "weakened")):
            result["citation_gaps"] += 1
    ids = [item["id"] for item in items]
    if initial:
        result["initial_shape"] = (2 <= len(ids) <= 4 and len(set(ids)) == len(ids)
                                   and set(ids) <= {"H1", "H2", "H3", "H4"}
                                   and all(i["statement"].strip() for i in items))
        return result
    expected = truth["statuses"]
    statuses = {i["id"]: i["status"] for i in items}
    selected = obj["selected_hypothesis"]
    result.update(
        status_hits=sum(ids.count(k) == 1 and statuses[k] == v for k, v in expected.items()),
        panel=(len(ids) == len(expected) and statuses == expected),
        selection=selected == truth["selected"],
        valid_selection=selected is None or selected in expected,
        abstention=(selected is None if truth["selected"] is None else selected in expected),
        decision=obj["decision"] == truth["decision"],
        anchor_hits=sum(any(i["id"] == k and i["status"] == "supported"
                            and set(i["evidence_ids"]).intersection(anchors) for i in items)
                        for k, anchors in truth["anchors"].items()),
    )
    if "failure_domain" in truth:
        result["domain"] = obj["failure_domain"] == truth["failure_domain"]
    return result


def compare(out):
    truth = json.loads((ROOT / "reference.json").read_text(encoding="utf8"))
    tasks = json.loads((out / "inputs.json").read_text(encoding="utf8"))
    rows = [json.loads(line) for line in (out / "responses.jsonl").read_text(encoding="utf8").splitlines()]
    index = {(r["model"], r["case"], r["phase"]): r for r in rows}
    expected = {(m, k, p) for m in MODELS for k in truth for p in PROMPTS}
    if set(index) != expected or len(rows) != len(expected):
        raise ValueError("Missing, duplicate or unexpected responses")
    if [(k, p) for k, p, _ in tasks] != [(k, p) for k in truth for p in PROMPTS]:
        raise ValueError("Unexpected task order or missing input")
    for r in rows:
        u = r["usage"]
        if (u["seed"], u["temperature"], u["provider"], u["test_model_injected"]) != (42, 0, "local", False):
            raise ValueError("Uncontrolled inference settings")

    scores = {m: [grade(index[m, k, p], payload, truth[k]) for k, p, payload in tasks] for m in MODELS}
    lines = ["# Local Ollama comparison", "", "## Automated checks", "",
             "| Metric | " + " | ".join(MODELS) + " |", "|---|---:|---:|"]

    def metric(label, fn):
        lines.append("| " + label + " | " + " | ".join(str(fn(scores[m], m)) for m in MODELS) + " |")

    for label, field, total in [
        ("Model identity", "identity", len(tasks)), ("Parseable JSON", "valid_json", len(tasks)),
        ("JSON Schema match", "contract", len(tasks)), ("Initial count and IDs", "initial_shape", len(truth)),
        ("Exact revised panel", "panel", len(truth)),
        ("Correct revised statuses", "status_hits", sum(len(t["statuses"]) for t in truth.values())),
        ("Selection is a panel ID or JSON null", "valid_selection", len(truth)),
        ("Selection including null", "selection", len(truth)),
        ("Correct select vs abstain", "abstention", len(truth)),
        ("Decision", "decision", len(truth)),
        ("Domain including unknown, excluding D", "domain", sum("failure_domain" in t for t in truth.values())),
        ("Supported assessments citing a key record", "anchor_hits", sum(len(t["anchors"]) for t in truth.values())),
    ]:
        metric(label, lambda data, m: f"{sum(x.get(field, 0) for x in data)}/{total}")
    metric("Visible references / all references", lambda d, m: f"{sum(x['valid_refs'] for x in d)}/{sum(x['refs'] for x in d)}")
    metric("Claims or non-open assessments without a visible citation", lambda d, m: sum(x["citation_gaps"] for x in d))
    metric("Errors", lambda d, m: sum(bool(x["error"]) for x in d))
    for field in ("input_tokens", "output_tokens"):
        metric(field.replace("_", " ").capitalize(), lambda d, m: sum(r["usage"][field] or 0 for r in rows if r["model"] == m))
    metric("Median call seconds", lambda d, m: round(median([x["seconds"] for x in d if x["seconds"] is not None] or [0]), 2))
    metric("Total elapsed seconds including setup", lambda d, m: round(sum(r["elapsed"] for r in rows if r["model"] == m), 2))
    metric("Peak context use", lambda d, m: format(max(
        (x["tokens"]/x["window"] for x in d if "window" in x), default=0), ".1%"))
    lines.extend(["", "## Individual requests", "",
                  "| Case and phase | " + " | ".join(MODELS) + " |", "|---|---|---|"])
    for n, (k, phase, _) in enumerate(tasks):
        cells = []
        for model in MODELS:
            s = scores[model][n]
            detail = s["error"] or ("passed schema" if s["contract"] else "invalid format")
            if "status_hits" in s:
                detail += f", {s['status_hits']}/{len(truth[k]['statuses'])} statuses"
            cells.append(f"{s['seconds']} s, {s.get('tokens','?')}/{s.get('window','?')} tokens, {detail}")
        lines.append(f"| {k} {truth[k]['domain']} {phase} | " + " | ".join(cells) + " |")
    lines.extend(["", "One sequential pass, 3B first. Model loading and caching can affect timing. "
                  "Token totals include reported counts only. Each context figure includes input and output.",
                  "", "A visible ID can still be irrelevant. Citation gaps flag missing references only. "
                  "Correct null selection does not establish that the prose abstains. "
                  "Review the sanitized responses against the reference before judging meaning or unsupported claims."])
    if (out / "review-notes.md").is_file():
        lines.extend(["", "[Provisional semantic review by case](review-notes.md)"])
    (out / "scores.json").write_text(json.dumps(scores, indent=2), encoding="utf8")
    (out / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    compare(parser.parse_args().directory)
