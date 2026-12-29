"""Independent, deterministic checks of remediation proposals."""
from .tools import proposed_diff, syntax_check, matching_target_evidence


def verify(diagnosis, proposal, snapshots, contracts=()):
    from .counterfactual import compare
    records = {r['id']: r for r in diagnosis['evidence'] + snapshots + list(contracts)}
    experiment = None
    refs = proposal['evidence_ids']
    d = diagnosis['diagnosis']
    action = proposal['action_type']
    checks = []
    def check(name, passed, detail):
        checks.append(dict(check=name, passed=bool(passed), detail=detail))
    check('Evidence references', all(i in records for i in refs) and (bool(refs) or action == 'monitor'), 'References resolve to retrieved records')
    if action in ('advisory_recovery', 'proposed_patch'):
        check('Cause and target', diagnosis['decision'] == 'real_incident' and bool(d.get('primary_root_cause')) and
              d.get('confidence') in ('medium','high') and not diagnosis.get('conflicts') and
              bool(d.get('evidence_ids')) and set(d['evidence_ids']) <= set(refs) and
              proposal['target']['component'] == d['first_affected_component'], 'Requires an established unique cause and consistent target')
    if action == 'proposed_patch':
        snapshot = records.get(proposal.get('snapshot_id'))
        valid = snapshot in snapshots and snapshot['id'] in refs
        generated = proposal.get('origin') in ('model_generated','bounded_search')
        contract = next((c for c in contracts if valid and c['data']['target_id'] == snapshot['id']), None)
        if valid:
            data = snapshot['data']
            valid = (all(proposal['target'][key] == data[key] for key in ('component','repository','path')) and
                     proposal['target']['revision'] == data['current_revision'])
        check('Captured target and revision', valid, 'Target is bound to the supplied snapshot and affected execution')
        if valid:
            linking = matching_target_evidence(diagnosis,snapshot)
            if not generated:
                check('Captured change and revision', bool(linking) and set(linking) <= set(refs), 'Change evidence binds the prior revision')
            replacement = proposal.get('replacement') if generated else data['previous']
            from .tools import safe_source
            safe = safe_source(replacement)
            check('Source safety',safe,'Bounded sanitized proposal')
            if safe:
                trial = dict(snapshot,data=dict(data,previous=replacement))
                passed, detail = syntax_check(trial)
                check('Static parse', passed, detail)
                diff = proposed_diff(snapshot,replacement)
                changes=sum(1 for line in diff.splitlines() if line.startswith(('+','-')) and not line.startswith(('+++','---')))
                minimal=bool(diff) and changes <= 12
                if generated and data['language']=='json':
                    import json
                    try:
                        old,new=json.loads(data['current']),json.loads(replacement)
                        minimal=minimal and isinstance(old,dict) and isinstance(new,dict) and old.keys()==new.keys() and sum(old[k]!=new[k] for k in old)==1
                    except (ValueError,TypeError): minimal=False
                check('Bounded diff',minimal,'At most 12 added or removed lines; generated JSON changes exactly one existing key')
                if passed and minimal:
                    proposal['proposed_diff'] = diff
                    if contract:
                        experiment=compare(data['current'],replacement,contract)
                        check('Isolated counterfactual',experiment['status']=='passed','Current behavior must fail and the candidate must pass every acceptance case without regression')
                    elif generated:
                        check('Isolated counterfactual',False,'Generated changes require a scoped behavioral acceptance contract')
            if generated:
                check('Independent contract linkage',contract is not None and contract['id'] in refs,'Generated changes require an independently retrieved contract')
    status = 'rejected' if not all(c['passed'] for c in checks) else ('insufficient_evidence' if action == 'investigate' else 'supported_advice')
    validation = list(proposal.get("validation_steps", []))
    if action != 'investigate':
        validation.append('Confirm the next execution completes successfully and the original alert clears.')
        for signal in diagnosis['incident'].get('signals', []):
            if signal.get('metric') == 'report_freshness':
                validation.append("Confirm the published batch ID matches the new execution.")
                continue
            validation.append(f"Compare {signal.get('metric','the original signal')} on {signal.get('component','the affected resource')} with its recorded expectation ({signal.get('expected','unknown')}).")
        for row in diagnosis['evidence']:
            reading=row['data']; comparison=reading.get('comparison',{})
            if row['id'] in refs and reading.get('component')==proposal['target'].get('component') and comparison:
                if comparison.get('attribute') != 'report_freshness':
                    validation.append(f"Confirm {comparison.get('attribute')} returns from observed {comparison.get('actual')} to the recorded expectation {comparison.get('expected')} on {reading.get('component')}.")
        validation.append('Reconcile source and published output, checking for loss, duplicates and downstream regressions.')
    elif not validation:
        validation.extend(d.get('missing_evidence', []) or ['Collect independent corroboration and rerun diagnosis.'])
    if action == 'proposed_patch':
        rollback = 'Have the engineer preserve the captured current revision before any external change, and restore it if validation fails.'
    elif action == 'advisory_recovery':
        rollback = 'Capture the current settings and state before action. The resource owner must define a reversible procedure and a safe retry boundary; exact rollback steps require the target configuration.'
    else:
        rollback = 'No system modification is proposed. Reassess if evidence or service conditions change.'
    return dict(status=status, checks=checks, evidence_ids=refs, validation_plan=validation,
                rollback=proposal.get('rollback_plan', rollback), behavioral_validation=experiment['status'] if experiment else 'not_run', counterfactual=experiment)
