"""Bounded workflow: observe → validate → hypothesize → retrieve → diagnose.

Evidence-derived comparisons, not practice IDs or exception-string lookups.
Unsupported or conflicting cases terminate as uncertain.
"""
import hashlib
import json
import time
from collections import deque
from pathlib import Path

from .evidence import EvidenceStore, FILES, instant
from .measurements import supported_measurements
from .conflicts import check
from .publication import publication_issue
from .planner import LocalPlanner

PLAYBOOK_PATH = Path(__file__).with_name("playbooks.json")
PLAYBOOKS = {p["id"]:p for p in json.loads(PLAYBOOK_PATH.read_text(encoding="utf-8"))}


def reachable(graph, start, direction):
    edges = {}
    for e in graph:
        if not isinstance(e, dict):
            continue
        a, b = e.get("upstream"), e.get("downstream")
        if not isinstance(a, str) or not isinstance(b, str):
            continue
        if direction == "upstream":
            a, b = b, a
        edges.setdefault(a, set()).add(b)
    visited = {start}
    queue = deque([start])
    while queue:
        for nxt in sorted(edges.get(queue.popleft(), set())):
            if nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)
    return sorted(visited - {start})


def select_alerts(store, requested):
    alerts = store.retrieved.get("alerts", [])
    if not alerts:
        if requested:
            raise ValueError("Requested alert ID was not present in the bundle")
        return []
    initial = next((a for a in alerts if a["data"].get("alert_id") == requested), None) if requested else alerts[0]
    if initial is None:
        raise ValueError("Requested alert ID was not present in the bundle")
    anchor = initial["data"]
    component = anchor["component"]
    config = store.first("config")
    graph = config.get("dependencies", [])
    related = {component, *reachable(graph, component, "upstream"),
               *reachable(graph, component, "downstream")}
    run = store.first("run")
    keys = ("batch_id", "execution_id", "run_id", "incident_id")
    when = anchor.get("timestamp")

    def matches(data, *, alert=False):
        for key in keys:
            left = anchor.get(key)
            right = data.get(key)
            if left and right and left != right:
                return False
            if alert and bool(left) != bool(right):
                return False
        stamp = data.get("timestamp") or data.get("ended_at")
        if alert and bool(when) != bool(stamp):
            return False
        return not (when and stamp and abs((instant(when)-instant(stamp)).total_seconds()) > 900)

    selected = [initial] + [a for a in alerts if a is not initial
                            and a["data"]["component"] in related and matches(a["data"], alert=True)]
    ids = {a["data"]["alert_id"] for a in selected}
    steps = run.get("steps", [])
    local = [step for step in steps if step["component"] in related]
    # Unlabelled batch aggregates belong only to a demonstrably related execution.
    identified = any(anchor.get(k) and anchor[k] == run.get(k) for k in keys)
    batch = bool(local and matches(run) and (len(local) == len(steps) or identified)
                 and run.get("component", component) in related)
    # An ambiguous second execution must not borrow unlabelled batch facts.
    for other in alerts:
        data = other["data"]
        if data["alert_id"] in ids or data["component"] not in related:
            continue
        if all(not run.get(k) or not data.get(k) or run[k] == data[k] for k in keys):
            if not (data.get("timestamp") and run.get("ended_at") and
                    abs((instant(data["timestamp"]) - instant(run["ended_at"])).total_seconds()) > 900):
                batch = False
    if batch and len(local) != len(steps):
        run["steps"] = local
        # A mixed run cannot establish unlabelled aggregate facts.
        store.excluded.update(("source", "manifest", "metrics", "report"))
    nodes = [c for c in config.get("components", []) if c.get("id") in related]
    edges = [e for e in graph if e.get("upstream") in related and e.get("downstream") in related]
    if config:
        config["components"], config["dependencies"] = nodes, edges
        if not batch:
            config.pop("expected_schema", None)
            config.pop("sla", None)

    def keep(kind, data):
        if kind == "alerts":
            return data["alert_id"] in ids
        if kind == "config":
            return bool(nodes or edges or batch)
        if kind in ("metrics", "manifest", "source", "report", "run") and not batch:
            return False
        if data.get("component", component) not in related:
            return False
        if data.get("alert_id") and data["alert_id"] not in ids:
            return False
        if kind == "report":
            return data.get("batch_id") == run.get("batch_id")
        if not batch and run and kind in ("logs","changes","history","code"):
            if not any(anchor.get(k) and anchor[k] == data.get(k) for k in keys):
                return False
        if not matches(data):
            return False
        for key in keys:
            if batch and run.get(key) and data.get(key) and data[key] != run[key]:
                return False
        return batch or ("component" in data and kind not in ("run","metrics","manifest","source","report"))

    if not batch:
        store.excluded.update(("source", "manifest", "metrics", "report"))
        store.contract = {}
    store.scope = keep
    for kind, records in store.retrieved.items():
        store.retrieved[kind] = [r for r in records if keep(kind, r["data"])]
    store.retrieved["alerts"] = selected
    visible = {r["id"] for r in store.all()}
    for event in store.trace:
        if "evidence_ids" in event:
            event["evidence_ids"] = [x for x in event["evidence_ids"] if x in visible]
    store.flags[:] = [f for f in store.flags if f.get("evidence_id") in visible or "evidence_id" not in f]
    return selected


def hypotheses(store, selected):
    config, metrics, run, manifest, source = (store.first(k) for k in
                                               ("config","metrics","run","manifest","source"))
    steps = run.get("steps", [])
    failures = [s["component"] for s in steps if s.get("status") == "FAILED" and s.get("component")]
    failed = failures[0] if len(failures) == 1 else None
    components = [a["data"].get("component") for a in selected]
    graph = config.get("dependencies", [])
    affected = components[0] if components else None
    relevant = not affected or failed == affected or failed in reachable(graph, affected, "upstream")
    failure_logs = [x for x in store.data("logs") if x.get("component")==failed and x.get("event")=="failed"]
    actual = source.get("columns", metrics.get("actual_columns"))
    expected = config.get("expected_schema")
    mismatch = sorted(set(expected)-set(actual)) if isinstance(expected,list) and isinstance(actual,list) else None
    data = []
    refs = store.refs

    def add(id, domain, title, status="open", evidence=(), cause=None,
            component=None, missing=(), strength=0):
        data.append({"id":id,"domain":domain,"hypothesis":title,"status":status,
                     "evidence_ids":list(dict.fromkeys(evidence)), "cause":cause,
                     "component":component,"missing_evidence":list(missing),"strength":strength})

    if mismatch:
        contract_stage = any(x.get("component")==failed and x.get("expected_columns")==expected for x in store.data("logs"))
        confirmed = (failed and relevant and run.get("status") == "FAILED"
                     and source and failure_logs and contract_stage)
        change = store.data("changes")
        change_record = next((x for x in change if x.get("previous_version") is not None and x.get("current_version") is not None
                              and x["previous_version"] != x["current_version"]
                              and x.get("component") in {n.get("id") for n in config.get("components",[]) if n.get("kind")=="source"}
                              and x.get("timestamp") and run.get("started_at") and run.get("ended_at")
                              and instant(run["started_at"]) <= instant(x["timestamp"]) <= instant(run["ended_at"])
                              and x.get("current_version") == manifest.get("schema_version")
                              and (x.get("component") == failed or x.get("component") in reachable(graph, failed, "upstream"))
                              and all(not log.get("timestamp") or instant(x["timestamp"]) <= instant(log["timestamp"])
                                      for log in failure_logs)
                              and x.get("event") == "source_contract_version_changed"), None)
        why = "Delivered data lacks required schema fields: " + ", ".join(mismatch)
        if change_record:
            why += "; a source contract version change was recorded for this batch"
        ids = refs("config","source","run") + [
            r["id"] for r in store.retrieved.get("logs", [])
            if r["data"].get("component") == failed and
            (r["data"].get("event") == "failed" or r["data"].get("expected_columns") == expected)]
        if change_record:
            ids += refs("manifest") + [r["id"] for r in store.retrieved["changes"] if r["data"] == change_record]
        add("schema","schema","Incoming schema violates expected contract",
            "supported" if confirmed else "open",ids,why,failed,
            ([] if change_record else ["Source schema-change history"]) if confirmed else ["Independent source schema and relevant failed stage/logs"], 3 if confirmed and change_record else 2 if confirmed else 0)
    elif mismatch == []:
        add("schema","schema","Incoming schema violates expected contract","weakened",refs("config","metrics","source"))
    else:
        add("schema","schema","Incoming schema violates expected contract", missing=["Expected and observed schemas"])

    # Source never arrived; distinguish observed failure from unobserved cause upstream.
    delivery = [r for r in store.retrieved.get("logs", []) if r["data"].get("event") == "delivery_status"]
    delivered = delivery[0]["data"] if len(delivery) == 1 else {}
    if (delivered.get("file_present") is False and failed and relevant
            and run.get("status") == "FAILED"
            and delivered.get("component") in [failed, *reachable(graph, failed, "upstream")]):
        add("delivery","pipeline","A source delivery did not arrive","supported",refs("run") + [delivery[0]["id"]],
            "Expected source batch was not delivered; the underlying reason for non-delivery is not in the evidence",
            failed,["Upstream delivery service status or transport logs"],2)
    elif delivered.get("file_present") is True or source:
        add("delivery","pipeline","A source delivery did not arrive","weakened",refs("logs","source"))
    else:
        add("delivery","pipeline","A source delivery did not arrive",missing=["Delivery status"])

    violations = source.get("contract_violations",[])
    if violations and failed and relevant and failure_logs and run.get("status") == "FAILED":
        details = "; ".join(f"{v['field']} / {v['constraint']} ({v['count']} violations)" for v in violations)
        add("quality","quality","Delivered rows violate configured data constraints","supported",
            refs("source","config","run") + [r["id"] for r in store.retrieved["logs"] if r["data"] in failure_logs],
            "Delivered rows violate the data contract: "+details,failed,
            ["Upstream reason for invalid values is not established"],2)
    elif source.get("constraints_evaluated"):
        add("quality","quality","Delivered rows violate configured data constraints","weakened",
            refs("source","config"))
    else:
        add("quality","quality","Delivered rows violate configured data constraints",
            missing=["Source and typed data contract"])

    count, intended, reported = source.get("rows"), manifest.get("expected_rows"), metrics.get("report_rows")
    if isinstance(count,int) and isinstance(intended,int) and count != intended:
        if run.get("status") == "SUCCESS" and metrics.get("fresh") is True and reported == count:
            add("count","quality","Source delivery count differs from producer manifest","supported",
                refs("source","manifest","metrics","run"),
                f"Only {count} of {intended} expected source rows were delivered" if count < intended
                else f"Source delivery contains {count} rows versus {intended} expected",
                next((c.get("id") for c in config.get("components",[]) if c.get("kind")=="source"),None),
                ["Why producer or transport delivered a different count"],2)
        else:
            add("count","quality","Source delivery count differs from producer manifest","open",
                refs("source","manifest","metrics"),missing=["Evidence that the discrepancy caused the report symptom"])
    elif isinstance(count,int) and count == intended:
        add("count","quality","Source delivery count differs from producer manifest","weakened",refs("source","manifest"))
    else:
        add("count","quality","Source delivery count differs from producer manifest",missing=["Source count and independent manifest"])

    revenue_alert = selected and all(a["data"].get("metric") == "revenue_drop" for a in selected)
    if (revenue_alert and not publication_issue(store) and steps and all(s.get("status") == "SUCCESS" for s in steps)
            and not violations and not mismatch and run.get("status")=="SUCCESS" and metrics.get("fresh") is True
            and isinstance(intended,int) and intended == reported == count
            and isinstance(manifest.get("source_revenue"),(float,int))
            and manifest["source_revenue"] == metrics.get("report_revenue")
            and isinstance(metrics.get("previous_revenue"),(float,int))
            and manifest["source_revenue"] < metrics["previous_revenue"]):
        add("demand","quality","Revenue decline reflects source activity, not a platform fault","supported",
            refs("alerts","source","manifest","metrics","run","report"),
            "Fresh report matches the source manifest and delivered count; lower source revenue explains the signal",
            affected,[],3)
    else:
        add("demand","quality","Revenue decline reflects source activity, not a platform fault",
            "weakened" if failed or (isinstance(count,int) and isinstance(intended,int) and count != intended) else "open",
            refs("run","metrics","manifest","source"),missing=["Fresh successful run and matching independent source revenue/count"])

    upstream = set(reachable(graph, affected, "upstream")) | {affected}
    seen = set()
    for domain, comp, field, expected_value, value, obs, log in supported_measurements(store, upstream):
        signature = (domain, comp, field, expected_value, value)
        if signature in seen:
            continue
        seen.add(signature)
        add("measurement_" + obs, domain, PLAYBOOKS[domain]["description"], "supported",
            [obs, log] + refs("run", "config"),
            f"{comp} recorded {field}={value} (expected {expected_value}) before its failure",
            comp, ["Confirm the causal mechanism with independent service diagnostics"], 1)

    # Adapter contract for heterogeneous systems: independent, structured
    # observations of a measured configuration/behavior mismatch and a failure
    # on the same component; no matching free-text exception patterns.
    observations = store.retrieved.get("observations",[])
    for playbook in (p["id"] for p in PLAYBOOKS.values() if p.get("mode")=="structured"):
        candidates = []
        for deviation in observations:
            d = deviation["data"]
            comp, comparison = d.get("component"), d.get("comparison",{})
            if d.get("domain") != playbook or not isinstance(comparison,dict):
                continue
            if not all(k in comparison for k in ("attribute","expected","actual")) or comparison["expected"] == comparison["actual"]:
                continue
            if comp != affected and comp not in reachable(graph,affected,"upstream"):
                continue
            for outcome in observations:
                o = outcome["data"]
                if (o.get("component") == comp and o.get("outcome") == "failed"
                    and o.get("source_kind") and d.get("source_kind")
                    and o["source_kind"] != d["source_kind"]
                    and isinstance(o.get("timestamp"),str) and isinstance(d.get("timestamp"),str)
                    and d.get("batch_id") == o.get("batch_id")
                    and 0 <= (instant(o["timestamp"]) - instant(d["timestamp"])).total_seconds() <= 900):
                    signature = (playbook, comp, comparison["attribute"], comparison["expected"], comparison["actual"])
                    if signature not in seen:
                        seen.add(signature)
                        candidates.append((deviation,outcome))
                    break
        for d, o in candidates:
            comparison = d["data"]["comparison"]
            ident = playbook if len(candidates) == 1 else playbook + "_" + d["id"] + "_" + o["id"]
            add(ident,playbook,PLAYBOOKS[playbook]["description"],"supported",
                [d["id"],o["id"]]+refs("config"),
                "Observed deviation in "+str(comparison["attribute"])+" precedes a failure on the same component",
                d["data"]["component"],["Mechanism linking deviation to downstream symptom; verify with source-specific evidence"],1)
        if not candidates:
            add(playbook,playbook,PLAYBOOKS[playbook]["description"],missing=["Independent typed observations of deviation and failure on a related component"])
    return data


def relationships(store, supported, conflicts):
    """Describe observed faults separately from inferred propagation."""
    graph = store.first("config").get("dependencies", [])
    steps = store.first("run").get("steps", [])
    failed = {s["component"] for s in steps if s.get("status") == "FAILED"}
    result = {k: [] for k in ("independent_faults", "cascading_failures",
                              "contributing_factors", "competing_explanations")}
    if any(c["kind"] in ("status","measurement","delivery","schema") for c in conflicts):
        return result
    for h in supported:
        node = h["component"]
        finding = dict(component=node, claim=h["cause"], evidence_ids=h["evidence_ids"],
                       support="observed", missing_evidence=h["missing_evidence"])
        if len(supported) > 1:
            others = [x["component"] for x in supported if x is not h]
            related = set(reachable(graph, node, "upstream") + reachable(graph, node, "downstream"))
            if node in failed and all(n in failed and n != node and n not in related for n in others):
                finding["justification"] = ["Separate failed branches in this execution with no recorded dependency path"]
                result["independent_faults"].append(finding)
            elif node in others or node not in failed or not all(n in failed for n in others):
                finding["justification"] = [
                    "The observations do not isolate separate failed components for these explanations"]
                result["competing_explanations"].append(finding)
            else:
                finding["support"] = "inferred"
                finding["justification"] = ["A related component also failed. The direction of causation remains unverified."]
                result["contributing_factors"].append(finding)
    for node in sorted(failed):
        downstream = reachable(graph, node, "downstream")
        for step in steps:
            target = step["component"]
            if step.get("status") == "SKIPPED" and target in downstream:
                result["cascading_failures"].append(dict(
                    component=target, upstream=node, support="inferred",
                    claim=f"{target} was skipped downstream of failed {node}",
                    evidence_ids=store.refs("run", "config")))
    return result


def report_for(store, selected, hypotheses_, planner, loop_trace, elapsed):
    config, metrics, run = (store.first(k) for k in ("config","metrics","run"))
    graph = config.get("dependencies",[])
    affected = selected[0]["data"].get("component") if selected else None
    supported = sorted((h for h in hypotheses_ if h["status"]=="supported"), key=lambda x:x["id"])
    conflicts = check(store, supported) if selected else []
    best = supported[0] if len(supported) == 1 and not conflicts else None
    demand = best and best["id"]=="demand"
    relations = relationships(store, supported, conflicts)
    if not selected:
        decision = "no_signal"
    elif demand:
        decision = "technical_false_alarm"
    elif best or len(relations["independent_faults"]) >= 2 or any(c["kind"] in ("count", "freshness") for c in conflicts) or (run.get("status")=="FAILED" and metrics.get("fresh") is False) or (
        metrics.get("fresh") is True and isinstance(metrics.get("report_rows"),int)
        and isinstance(store.first("manifest").get("expected_rows"),int)
        and metrics["report_rows"] != store.first("manifest")["expected_rows"]):
        decision = "real_incident"
    else:
        decision = "insufficient_evidence"
    ref = store.refs
    first = best["component"] if best else None
    downstream = reachable(graph,first,"downstream") if first else []
    upstream = reachable(graph,affected,"upstream") if affected else []
    critical = {c.get("id") for c in config.get("components",[]) if c.get("criticality")=="high"}
    stale_sla = (config.get("sla",{}).get("report_must_match_latest_batch") is True
                 and metrics.get("fresh") is False)
    count_sla = (config.get("sla",{}).get("record_count_must_match_source_manifest") is True
                 and metrics.get("fresh") is True and isinstance(metrics.get("report_rows"),int)
                 and isinstance(store.first("manifest").get("expected_rows"),int)
                 and metrics["report_rows"] != store.first("manifest")["expected_rows"])
    if decision == "real_incident":
        severity = "high" if affected in critical and (stale_sla or count_sla) else "medium"
        severity_reason = "Critical reporting component and verified freshness/count SLA breach" if severity=="high" else "Observed platform failure; critical impact or SLA breach not fully established"
    elif decision in ("technical_false_alarm","no_signal"):
        severity,severity_reason = "none","No technical incident established"
    else:
        severity,severity_reason = "unknown","Evidence insufficient to establish business impact"
    refs_alert = [a["id"] for a in selected]
    chain = []
    if best:
        chain.append({"claim":best["cause"],"evidence_ids":best["evidence_ids"],"support":"inferred"})
        if run.get("status")=="FAILED":
            for s in run.get("steps",[]):
                if (s.get("status") in ("FAILED","SKIPPED")
                        and s.get("component") in [first, *downstream]):
                    chain.append({"claim":str(s.get("component"))+" "+s["status"].lower(),
                                  "evidence_ids":ref("run")})
        if stale_sla:
            chain.append({"claim":"Report did not refresh for the expected batch","evidence_ids":ref("metrics","config")})
        elif count_sla:
            chain.append({"claim":"Fresh report contains a different row count than source manifest","evidence_ids":ref("metrics","manifest")})
        if selected:
            chain.append({"claim":"Downstream monitor raised the selected abnormal signal(s)","evidence_ids":refs_alert})
        for step in chain[1:]:
            step["support"] = "observed"
    confidence = "high" if best and best["strength"]==3 else "medium" if best and best["strength"]==2 else "low"
    missing = [] if best and confidence=="high" else list(best["missing_evidence"] if best else ["Discriminating evidence for a single root cause"])
    missing.extend(c["verify"] for c in conflicts)
    if any(f["kind"] == "unsupported_observation" for f in store.flags):
        missing.append("An unsupported measurement was quarantined. Supply a typed observation adapter.")
    if len(supported) > 1:
        missing.append("Separate concurrent or competing explanations before naming a primary cause")
    for kind, items in store.retrieved.items():
        if not items and kind in ("logs","run","metrics","config","manifest","source","observations","code","history"):
            missing.append("Unavailable or empty evidence: "+FILES[kind])
    timeline = []
    for rec in store.all():
        data = rec["data"]
        time_ = data.get("timestamp") or data.get("started_at")
        if isinstance(time_,str):
            timeline.append({"timestamp":time_,"component":data.get("component"),
                             "event":data.get("event",data.get("status",rec["source"])),
                             "evidence_ids":[rec["id"]]})
    timeline.sort(key=lambda x:x["timestamp"])
    usage=planner.usage()
    usage.update({"tool_calls":store.calls,"wall_seconds":round(elapsed,3),
                  "playbook_sha256":hashlib.sha256(PLAYBOOK_PATH.read_bytes()).hexdigest()})
    return {
        "conflicts":conflicts, "schema_version":1,"level":"01","decision":decision,"severity":severity,
        "severity_justification":{"claim":severity_reason,"evidence_ids":ref("config","run","metrics","manifest")},
        "incident":{"affected_component":affected,"signals":[a["data"] for a in selected],
                    "evidence_ids":refs_alert},
        "diagnosis":{**relations,
                     "primary_root_cause":best["cause"] if best and confidence != "low" else None,
                     "unresolved_hypotheses":[h["hypothesis"] for h in hypotheses_ if h["status"] == "open"],
                     "domain":PLAYBOOKS[best["domain"]]["domain"] if best else "Unclassified",
                     "first_affected_component":first,"what_went_wrong":best["cause"] if best else "No uniquely supported root cause",
                     "confidence":confidence,"confidence_basis":"Ordinal evidence coverage, independent comparisons and competing hypotheses; not a calibrated probability",
                     "evidence_ids":best["evidence_ids"] if best else [],"causal_chain":chain,
                     "missing_evidence":list(dict.fromkeys(missing))},
        "observed_impact": {
            "failed": [step["component"] for step in run.get("steps", []) if step["status"] == "FAILED"],
            "skipped": [step["component"] for step in run.get("steps", []) if step["status"] == "SKIPPED"],
            "evidence_ids": ref("run")},
        "dependencies":{"upstream_of_signal":upstream,"potential_downstream_of_first_component":downstream,
                        "evidence_ids":ref("config"),"note":"Potential blast radius from lineage, not a count of confirmed affected users"},
        "hypotheses":hypotheses_,"timeline":timeline,"evidence":store.all(),
        "coverage":{"available_tools":list(store.available),"retrieved_tools":list(store.retrieved),"unavailable_tools":[k for k in FILES if k not in store.available]},
        "guardrails":{"flags":store.flags,"read_only":True,"recommendation_applied":False},
        "review":{"status":"awaiting_engineer_review","changes_applied":False},
        "trace":loop_trace,"usage":usage,
    }


def investigate(bundle, alert_id=None, model=None, max_calls=16, seconds=60, *, followup=False):
    started=time.monotonic()
    store=EvidenceStore(bundle,max_calls=max_calls)
    planner=LocalPlanner(model)
    loops=store.trace
    store.read("alerts")
    store.read("config")
    store.read("run")
    selected=select_alerts(store,alert_id)
    if followup:
        for kind in ("report", "observations", "logs", "changes", "code", "history"):
            if time.monotonic()-started >= seconds:
                break
            store.read(kind)
    for kind in ("metrics","manifest"):
        if time.monotonic()-started >= seconds:
            break
        store.read(kind)
    if not selected:
        return report_for(store,selected,[],planner,loops,time.monotonic()-started)
    previous={}
    h=hypotheses(store,selected)
    for cycle in range(1,max_calls+1):
        changes=[{"id":x["id"],"from":previous.get(x["id"],"new"),"to":x["status"],
                  "evidence_ids":x["evidence_ids"]} for x in h if previous.get(x["id"])!=x["status"]]
        previous={x["id"]:x["status"] for x in h}
        loops.append({"event":"hypothesis_review","loop":cycle,"changes":changes})
        if time.monotonic()-started>=seconds or store.calls>=max_calls:
            loops.append({"event":"stop","reason":"budget_reached"}); break
        # Candidate tools derive from the open or supported hypotheses.
        prioritized = []
        if any(a["data"].get("metric") == "revenue_drop" for a in selected):
            prioritized.extend(("source", "report"))
        failed_nodes = {step["component"] for step in store.first("run").get("steps", [])
                        if step.get("status") == "FAILED"}
        corroborated = False
        if failed_nodes:
            prioritized.append("logs")
            # Follow failed steps with corroborating measurements. If the log
            # cannot confirm a failure, look for prior changes and run history.
            corroborated = any(log.get("event") == "failed" and log.get("component") in failed_nodes
                               for log in store.data("logs"))
            if corroborated:
                prioritized.extend(("observations", "source"))
            elif "logs" in store.retrieved:
                prioritized.extend(("changes", "history"))
        candidates=sorted(h,key=lambda x: (x["status"]!="supported", -x["strength"]))
        for candidate in candidates:
            if candidate["status"]!="weakened":
                prioritized.extend(PLAYBOOKS[candidate["domain"]]["tools"])
        prioritized.extend(PLAYBOOKS["unknown"]["tools"])
        options=list(dict.fromkeys(k for k in prioritized if k not in store.retrieved and k in store.available))
        # Even an absent source is a useful missing-evidence observation.
        if not options:
            loops.append({"event":"stop","reason":"available_evidence_exhausted"}); break
        tool, method=planner.choose(options,h,seconds-(time.monotonic()-started))
        plan = {"event":"plan","loop":cycle,"tool":tool,"planner":method}
        if tool == "report":
            plan["reason"] = "Compare the published artifact with independent source totals"
        elif tool == "observations" and failed_nodes and corroborated:
            plan["reason"] = "Compare recorded failures with measured deviations"
        loops.append(plan)
        store.read(tool)
        h=hypotheses(store,selected)
    # Chronology of tool calls and decisions is maintained via a shared trace below.
    return report_for(store,selected,h,planner,loops,time.monotonic()-started)
