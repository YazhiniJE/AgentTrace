"""Conservative interpretation of public claims over scoped, typed evidence."""
import re


def norm(text):
    return " ".join(text.casefold().split()).rstrip(".")


def missing_column(text, component):
    """Parse the relation and its arguments, including the failure subject."""
    noun = r"(?:required )?(?:column|field)"
    field = r"""['`"]?([\w.-]+?)['`"]?"""
    subject = re.escape(norm(component)) if component else r"(?!)"
    patterns = (
        rf"(?:the )?{subject}(?: step)? failed (?:due to|because of) (?:a )?missing {noun} {field}",
        rf"missing {noun} {field}",
        rf"(?:the )?{noun} {field} (?:is |was )?(?:absent|missing)(?: from (?:the )?(?:input|source))?",
        rf"(?:the )?(?:input|source|delivered file) (?:lacks|is missing) (?:the )?{noun} {field}",
    )
    for pattern in patterns:
        match = re.fullmatch(pattern, norm(text))
        if match:
            return match[1]
    return None


def source_decrease(text):
    verb = r"(?:declined|decreased|fell|dropped|is lower)"
    return bool(re.fullmatch(rf"(?:the )?(?:source revenue {verb}|revenue {verb} at (?:the )?source)", norm(text)))


def mechanism(text):
    """Parse entire propositions. Extra clauses, entities and negations fail closed."""
    if source_decrease(text):
        return "demand"
    patterns = {
        "schema": r"(?:(?:incoming |input |source )?(?:contract|schema) (?:changed|mismatch|renamed a required field)|missing required (?:field|column)(?: [\w.-]+)?)",
        "delivery": r"(?:missing source delivery|source delivery failed(?: before ingestion)?|source file missing)",
        "quality": r"(?:source |data )?constraint violations?",
        "count": r"(?:source |delivery )?count mismatch",
        "loss": r"(?:the )?pipeline (?:dropped|lost) records",
        "demand": r"(?:(?:the )?source (?:genuinely )?produced lower revenue|source revenue (?:is lower|declined)|source and fresh report agree(?:; the revenue signal is not a pipeline failure)?)",
    }
    return next((key for key, pattern in patterns.items() if re.fullmatch(pattern, norm(text))), None)


def prove(store, candidates, structural, visible):
    """Bind each assessment to a corroborated comparison or its counterexample."""
    available = {h["id"]: h for h in structural}
    source = store.first("source")
    expected = store.first("config").get("expected_schema", [])
    absent = set(expected) - set(source.get("columns", []))
    added = set(source.get("columns", [])) - set(expected)
    refs = store.refs
    changes = [r["id"] for r in store.retrieved.get("changes", [])
               if r["id"] in available.get("schema", {}).get("evidence_ids", [])]
    # Open vocabulary for typed measurements. Component, quantity, value and
    # reference value must all match the same scoped observation.
    measurements = {}
    for row in store.retrieved.get("observations", []):
        data = row["data"]
        comp = data.get("component")
        comparison = data.get("comparison")
        if not comparison:
            continue
        for finding in structural:
            if (finding["status"] == "supported" and finding["strength"] == 1
                    and row["id"] in finding["evidence_ids"] and comp == finding["component"]):
                label = f"{comp} {comparison['attribute']}={comparison['actual']} expected {comparison['expected']}"
                measurements[norm(label)] = dict(finding, observation=row["id"], label=norm(label))
                from .measurements import rejection
                for log in store.retrieved.get("logs", []):
                    if log["id"] not in finding["evidence_ids"] or not finding["id"].startswith("measurement_"):
                        continue
                    reason = rejection(comparison["attribute"], comparison["actual"], comparison["expected"], log["data"])
                    if reason:
                        claim = f"{comp} failed because {reason}"
                        measurements[norm(claim)] = dict(finding, label=norm(claim), observation=row["id"],
                            diagnostic=log["id"], strength=2, cause=claim, missing_evidence=[])
    proofs = {}
    for item in candidates:
        statement = norm(item["hypothesis"])
        named = missing_column(statement, available.get("schema", {}).get("component"))
        key = "schema" if named else mechanism(statement)
        monitored = available.get("demand", {}).get("component")
        if monitored and re.fullmatch(
                re.escape(norm(monitored)) + r"(?: component)? failed to process all (?:source )?records",
                statement):
            key = "loss"
        h = measurements.get(statement, available.get(key, {}))
        ids = set(item["evidence_ids"]) & visible
        status = item["status"]
        needs = []
        field = None
        if status == "open":
            item["reason"] = "No verified conclusion for this candidate."
            continue
        item["status"] = "open"
        item["reason"] = "No checked comparison establishes this assessment."
        if status in ("ruled_out", "weakened"):
            if statement == "all tasks completed successfully" and any(
                    step["status"] == "FAILED" for step in store.first("run").get("steps", [])):
                needs = refs("run")
                reason = "The execution history records a failed task."
            elif key == "delivery" and source and h.get("status") == "weakened":
                needs = refs("source")
                reason = "The source file was delivered and read."
            elif key == "demand":
                current = store.first("manifest").get("source_revenue")
                previous = store.first("metrics").get("previous_revenue")
                if (type(current) in (int, float) and type(previous) in (int, float)
                        and current >= previous):
                    needs = refs("manifest", "metrics")
                    reason = "The current source value did not fall below the previous reported value."
                    status = "weakened"
            elif key == "loss" and available.get("demand", {}).get("status") == "supported":
                needs = refs("source", "manifest", "run")
                reason = "Delivered count matches the manifest in a successful run."
                status = "weakened"
            elif h.get("status") == "weakened" and key in ("schema", "count", "quality"):
                needs = refs("source", "manifest" if key == "count" else "config")
                reason = "The source comparison did not show this discrepancy."
                status = "weakened"
        elif h.get("status") == "supported":
            comp = h["component"]
            failed = [r["id"] for r in store.retrieved.get("logs", [])
                      if r["data"].get("component") == comp and r["data"].get("event") == "failed"]
            if "observation" in h:
                needs = h["evidence_ids"]
            elif key == "schema" and failed:
                field = named
                if field and field not in {x.casefold() for x in absent}:
                    continue
                if "renamed" in statement and not (len(added) == len(absent) == 1 and changes):
                    continue
                needs = refs("config", "source", "run") + [failed[0]]
                if "changed" in statement or "renamed" in statement:
                    if not changes:
                        continue
                    needs += changes
            elif key in ("count", "demand"):
                needs = refs("source", "manifest", "metrics", "run")
            elif key in ("quality", "delivery"):
                needs = h["evidence_ids"]
            reason = "The delivered file lacks a required field." if key == "schema" else h["cause"]
        if needs and not set(needs) <= ids:
            item["reason"] = "Missing comparison citations: " + ", ".join(sorted(set(needs) - ids))
        if needs and set(needs) <= ids:
            item.update(status=status, reason=reason, evidence_ids=needs)
            if status == "supported":
                item["support"] = "inferred" if "renamed" in statement else "observed"
                proofs[item["id"]] = dict(h, assessment_ids=needs, field=field)

    return proofs


def check_chain(store, proof, cause, steps):
    """Return checked observations only when both mechanism and outcome are covered."""
    key, component = proof["id"], proof["component"]
    refs = store.refs
    run = store.first("run")
    source = store.first("source")
    missing = set(store.first("config").get("expected_schema", [])) - set(source.get("columns", []))
    if proof["field"]:
        missing = {field for field in missing if field.casefold() == proof["field"]}
    changes = set(refs("changes")).intersection(proof["evidence_ids"])
    root = norm(cause)
    valid = mechanism(root) == key or root in (proof.get("label"), norm(proof["cause"]))
    if "after a contract change" in root and not changes.intersection(proof["assessment_ids"]):
        return False
    if key == "schema":
        valid = root in {"schema mismatch", "input schema mismatch", "source schema mismatch"}
        valid |= missing_column(root, component) in {x.casefold() for x in missing}
        for field in missing:
            valid |= root in {"missing required field "+field.casefold(), "missing required column "+field.casefold()}
            if changes:
                valid |= bool(re.fullmatch(r"(?:the )?(?:delivered )?(?:source|input) (?:no longer contains|lacks) required "
                                           + re.escape(field.casefold()) + r" after a contract change", root))
    if not valid:
        return False
    order = ("mechanism", "outcome", "signal")
    for index, step in enumerate(steps):
        text = norm(step["claim"])
        ids = set(step["evidence_ids"])
        role = None
        if text == proof.get("label") and proof["observation"] in ids and ("diagnostic" not in proof or proof["diagnostic"] in ids):
            role = "mechanism"
        elif key == "schema" and changes & ids and text in ("input contract changed", "source contract changed"):
            role = "mechanism"
        elif key == "schema" and set(refs("source","config")) <= ids and (
                text == "required columns missing" or missing_column(text, component) in {x.casefold() for x in missing}):
            role = "mechanism"
        elif key == "demand" and source_decrease(text) and set(refs("manifest","metrics")) <= ids:
            role = "mechanism"
        elif key == "demand" and (
                text == "report refreshed with all expected records" or
                re.fullmatch(r"(?:the )?(?:fresh|refreshed) report matches (?:the )?source", text)) and set(refs("run","source","metrics")) <= ids:
            role = "outcome"
        elif key == "count" and text == "source count mismatch" and set(refs("source","manifest")) <= ids:
            role = "mechanism"
        elif key == "count" and text == "fresh report matches source" and set(refs("metrics","source")) <= ids:
            role = "outcome"
        elif key == "quality" and mechanism(text) == key and set(refs("source","config")) <= ids:
            role = "mechanism"
        elif key == "delivery" and mechanism(text) == key and set(proof["evidence_ids"]) <= ids:
            role = "mechanism"
        elif (set(refs("run")) <= ids and run.get("status") == "FAILED" and component
              and any(s["component"] == component and s["status"] == "FAILED" for s in run["steps"])):
            failure = component.casefold()+" failed"
            skipped = [s["component"].casefold() for s in run["steps"] if s["status"] == "SKIPPED"]
            if text in (failure, "the "+component.casefold()+" step failed", component.casefold()+" step failed") or text in {failure+" and "+s+" was skipped" for s in skipped}:
                role = "outcome"
        if text == "report freshness alert" and any(r["id"] in ids and r["data"].get("metric") == "report_freshness"
                                                     for r in store.retrieved.get("alerts", [])):
            role = "signal"
        if index >= len(order) or role != order[index]:
            return False
        step["support"] = "observed"
    return len(steps) >= 2
