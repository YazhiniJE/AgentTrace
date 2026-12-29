"""Level 2 workflow, producing a self-contained advisory package."""
import copy
import time
from .tools import read_targets, inspect_changes
from .planner import candidates, choose, generate, PLAYBOOK_PATH
from .counterfactual import read_contracts
from .search import bounded_search
from .grounding import check_query_shape, schema_advice
from .verifier import verify
from .impact import assess
from fixrank.crt import test_schema_candidates
from fixrank.integration import rank_candidates
import hashlib


def recommend(diagnosis, *, bundle=None, model=None, seconds=45, feedback='', progress=None):
    from typing import TypedDict
    started = time.monotonic()
    diagnosis = copy.deepcopy(diagnosis)
    # The embedded investigation is part of this Level 2 package.
    diagnosis.get("review", {}).pop("level_02_remediation", None)
    trace = []
    def event(stage, **values):
        row = dict(stage=stage, **values)
        trace.append(row)
        if progress:
            progress(row.copy())
    class State(TypedDict, total=False):
        snapshots: list
        options: list
        contracts: list
        generation_usage: dict
        checked: dict
        selected: dict
        usage: dict
        risk: dict
        selection_reason: str
        crt: dict
        fixrank: dict
    def plan(_):
        event('remediation_planning')
        additions, change_status = inspect_changes(bundle, diagnosis)
        diagnosis['evidence'].extend(additions)
        event('change_inspection', status=change_status, evidence_ids=[r['id'] for r in additions])
        if change_status in ('Incident scope changed','Diagnosis source snapshot changed'):
            snapshots, status = [], 'Target inspection blocked because the incident snapshot changed'
        else:
            snapshots, status = read_targets(bundle, diagnosis)
        event('target_inspection', status=status, evidence_ids=[r['id'] for r in snapshots])
        if check_query_shape(diagnosis, snapshots):
            event('query_conflict', evidence_ids=diagnosis['diagnosis']['evidence_ids'])
            snapshots = []
        contracts, contract_status=read_contracts(bundle,snapshots)
        event('contract_inspection',status=contract_status,evidence_ids=[r['id'] for r in contracts])
        options=candidates(diagnosis,snapshots)
        schema_recovery = schema_advice(diagnosis, options)
        crt = {"status": "not_run", "reason": "No captured data or acceptance contract supports a repair test for this incident."}
        if diagnosis["decision"] != "real_incident":
            crt["reason"] = "No confirmed technical incident to test."
        elif diagnosis.get("conflicts") or not diagnosis["diagnosis"].get("primary_root_cause"):
            crt["reason"] = "Resolve the cause before testing a repair."
        elif snapshots and not contracts:
            crt["reason"] = "A target revision is available, but no independent behavioral contract was supplied."
        if (diagnosis["decision"] == "real_incident" and diagnosis["diagnosis"]["domain"] == "Schema or data-contract change"
                and diagnosis["diagnosis"]["primary_root_cause"] and not diagnosis.get("conflicts")
                and diagnosis["diagnosis"]["confidence"] in ("medium", "high") and not diagnosis.get("partial")):
            crt = test_schema_candidates(bundle, diagnosis)
            if schema_recovery and not any(t["fix"] == "rename_field" and t["status"] == "passed" for t in crt.get("trials", [])):
                options.remove(schema_recovery)
        event("crt_validation", status=crt["status"], evidence_ids=crt.get("evidence_ids", []),
              trials=crt.get("trials", []))
        event('remediation_generation')
        generated,generation_usage=generate(diagnosis,snapshots,contracts,model=model,seconds=seconds,feedback=feedback)
        event('remediation_generated',candidates=len(generated),mode=generation_usage.get('mode') if generation_usage else 'not_run')
        search=[]; attempts=0
        if contracts and diagnosis['decision']=='real_incident' and diagnosis['diagnosis'].get('confidence') in ('medium','high') and diagnosis['diagnosis'].get('primary_root_cause') and not diagnosis.get('conflicts'):
            contract=contracts[0]; snapshot=next(r for r in snapshots if r['id']==contract['data']['target_id'])
            # Search repairs from public evidence only. Verification sees the complete contract.
            search,attempts=bounded_search(diagnosis,snapshot,contract,[r['replacement'] for r in generated])
        event('bounded_repair_search',attempts=attempts,candidates=len(search))
        return {'snapshots':snapshots,'contracts':contracts,'options':options+generated+search,'generation_usage':generation_usage or {}, 'crt':crt}
    def verification(state):
        event('remediation_verification')
        checked = {c['id']: verify(diagnosis, c, state['snapshots'],state['contracts']) for c in state['options']}
        for key,verdict in checked.items():
            if verdict.get('counterfactual'):
                trial=verdict['counterfactual'];event('counterfactual_validation',candidate=key,status=trial['status'],baseline_passed=trial['baseline_passed'],candidate_passed=trial['candidate_passed'],total=trial['total'])
        crt = state["crt"]
        if crt["status"] != "completed" and state["contracts"]:
            trials = []
            evidence_ids = set()
            for candidate in state["options"]:
                verdict = checked[candidate["id"]]
                trial = verdict.get("counterfactual")
                if trial:
                    evidence_ids.update(verdict["evidence_ids"])
                    trials.append({"fix": candidate["id"], "description": candidate["description"],
                                   "status": trial["status"], "baseline_passed": trial["baseline_passed"],
                                   "candidate_passed": trial["candidate_passed"], "total": trial["total"]})
            if trials:
                crt = {"scope": "patch", "status": "completed", "trials": trials,
                       "evidence_ids": sorted(evidence_ids),
                       "limitation": "Uses the existing isolated SQL, Python or configuration acceptance tests for each candidate."}
                event("crt_patch_comparison", trials=trials, evidence_ids=crt["evidence_ids"])
            else:
                crt = dict(crt, reason="A captured acceptance contract was available, but no candidate met the execution prerequisites.")
        return {'checked': checked, 'crt': crt}
    def select(state):
        eligible = [c for c in state['options'] if state['checked'][c['id']]['status'] != 'rejected']
        if not eligible:
            raise ValueError('No eligible advisory option')
        tested=[c for c in eligible if state['checked'][c['id']].get('behavioral_validation')=='passed']
        fixrank = rank_candidates(diagnosis, eligible, crt=state["crt"])
        event("fixrank_ranking", status=fixrank["status"], rankings=fixrank["rankings"],
              evidence_ids=fixrank.get("evidence_ids", []))
        selection_usage={'mode':'deterministic_verification_ranking','model_calls':0,'input_tokens':0,'output_tokens':0,'external_services':[]}
        if tested:
            # Compare only validated proposals, preferring fewer changed lines.
            selected=min(tested,key=lambda c:sum(1 for line in c['proposed_diff'].splitlines() if line.startswith(('+','-')) and not line.startswith(('+++','---'))))['id']
            usage,reason=selection_usage,'Selected the smallest measured passing proposal from the independent behavioral checks.'
        elif state['contracts'] and any(c['action_type']=='investigate' for c in eligible):
            selected=next(c['id'] for c in eligible if c['action_type']=='investigate')
            usage,reason=selection_usage,'No candidate demonstrated recovery against the supplied behavioral contract. Further investigation is required.'
        else:
            selected,usage,reason=choose(diagnosis,eligible,model=model,seconds=seconds,feedback=feedback,fixrank=fixrank)
        generation=state['generation_usage']
        if generation:
            selection=usage
            usage=dict(selection,mode='llm_generation_and_verification',generation=generation,selection=selection,
                       model_calls=generation.get('model_calls',0)+selection.get('model_calls',0),
                       input_tokens=None if generation.get('input_tokens') is None or selection.get('input_tokens') is None else generation['input_tokens']+selection['input_tokens'],
                       output_tokens=None if generation.get('output_tokens') is None or selection.get('output_tokens') is None else generation['output_tokens']+selection['output_tokens'])
        candidate = next(c for c in eligible if c['id'] == selected)
        event('remediation_selected', candidate=selected, mode=usage['mode'])
        return {'selected': candidate, 'usage': usage, 'selection_reason': reason, 'fixrank':fixrank}
    def risk(state):
        event('risk_assessment')
        return {'risk': assess(diagnosis, state['selected'],state['checked'][state['selected']['id']])}
    if model:
        from langgraph.graph import StateGraph, START, END
        from langsmith import tracing_context
        graph = StateGraph(State)
        for name, fn in [('plan',plan),('verify',verification),('select',select),('risk',risk)]:
            graph.add_node(name, fn)
        for a,b in [(START,'plan'),('plan','verify'),('verify','select'),('select','risk'),('risk',END)]:
            graph.add_edge(a,b)
        with tracing_context(enabled=False):
            state = graph.compile().invoke({})
    else:
        state = {}
        for fn in (plan, verification, select, risk):
            state.update(fn(state))
    selected = state['selected']
    event('approval_ready')
    return {'schema_version': 2, 'level': '02', 'investigation': diagnosis,
            'evidence': diagnosis['evidence'] + state['snapshots'] + state['contracts'], 'recommendation': selected,
            'verification': state['checked'][selected['id']], 'alternatives': [dict(c, verification=state['checked'][c['id']]) for c in state['options'] if c['id'] != selected['id']],
            'risk': state['risk'], 'selection_reason': state['selection_reason'], 'trace': diagnosis['trace'] + trace,
            'fixrank': state['fixrank'], 'crt': state['crt'],
            'usage': {'investigation': diagnosis['usage'], 'remediation': dict(state['usage'], tool_calls=3 + state['crt'].get("tool_calls", 0), wall_seconds=round(time.monotonic()-started,3), playbook_sha256=hashlib.sha256(PLAYBOOK_PATH.read_bytes()).hexdigest()),
                      'fixrank': {k: state['fixrank'][k] for k in ("status", "model", "seed", "training_examples", "sklearn_version") if k in state['fixrank']},
                      'crt': {"status": state['crt']["status"], "tool_calls": state['crt'].get("tool_calls", 0)}},
            'changes_applied': False, 'status': 'proposed'}
