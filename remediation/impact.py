"""Risk is a qualitative policy assessment, with evidence provenance."""


def assess(diagnosis, proposal, verification=None):
    observed = diagnosis.get('observed_impact', {})
    dependencies = diagnosis.get('dependencies', {})
    action = proposal['action_type']
    affected = list(dict.fromkeys(observed.get('failed', []) + observed.get('skipped', [])))
    potential = dependencies.get('potential_downstream_of_first_component', [])
    if action in ('monitor', 'investigate'):
        level = 'low'
        risks = ['Continuing without resolution may delay recovery if a failure persists.'] if diagnosis['decision'] == 'real_incident' else ['Unnecessary intervention may disrupt healthy operation.']
    else:
        level = 'high' if diagnosis.get('severity') == 'high' or potential else 'medium'
        risks = ['Recovery or reprocessing may interrupt downstream work or produce duplicate/inconsistent output.',
                 'The proposed change requires resource-owner review and independent validation before any external action.']
        if not proposal['target'].get('path'):
            risks.append('The exact file or setting is unknown; the engineer must confirm the target and rollback procedure.')
    domain=diagnosis['diagnosis'].get('domain','')
    specific={
        'Schema or data-contract change': 'Check compatibility at both producer and consumer boundaries before reprocessing.',
        'SQL or transformation error': 'Reconcile joins, row counts and aggregates on downstream consumers before accepting changed output.',
        'Data quality or unexpected source data': 'Verify quarantine, correction and replay boundaries to avoid duplicating or silently dropping records.',
        'Authentication, permission or connectivity': 'Confirm scoped authorization with the resource owner and avoid expanding access beyond the evidenced requirement.',
        'Cloud service degradation or misconfiguration': 'Confirm service recovery and applicable capacity or service constraints before resuming work.',
        'API, rate limit or dependency failure': 'Confirm dependency health and retry limits to avoid increasing pressure on an unhealthy service.',
        'Infrastructure or configuration change': 'Check resource capacity, configuration compatibility and cost implications with the owner.',
        'Data pipeline failure': 'Verify prerequisite completion and idempotent retry boundaries before reprocessing.',
        'Framework or application-code defect': 'Confirm dependency and revision compatibility, regression checks and reversibility.'
    }
    if action not in ('monitor','investigate') and domain in specific:
        risks.append(specific[domain])
    sla=next((r['data'].get('sla') for r in diagnosis['evidence'] if r['source']=='platform.json' and r['data'].get('sla')),None)
    observations=[]
    for signal in diagnosis['incident'].get('signals',[]):
        observations.append({'component':signal.get('component'),'metric':signal.get('metric'),'observed':signal.get('observed'),'expected':signal.get('expected')})
    measured=verification.get('counterfactual') if verification else None
    if measured and measured['status']=='passed':
        risks.append(f"Isolated acceptance tests passed {measured['candidate_passed']}/{measured['total']}; production compatibility, permissions and recovery duration require engineer confirmation.")
    risk_factors={'incident_severity': diagnosis.get('severity'), 'observed_failed_count':len(observed.get('failed',[])),
                  'observed_skipped_count':len(observed.get('skipped',[])), 'potential_downstream_count':len(set(potential)),
                  'signal_discrepancies':observations, 'recorded_sla':sla, 'downtime_estimate':None,'business_cost_estimate':None,
                  'behavioral_validation':measured['status'] if measured else 'not_run'}
    return dict(factors=risk_factors,level=level, risks=risks, observed_components=affected,
                potential_downstream=potential, evidence_ids=list(dict.fromkeys(observed.get('evidence_ids', []) + dependencies.get('evidence_ids', []) + proposal['evidence_ids'])),
                basis='Qualitative assessment of advised action, incident severity and recorded dependency scope; business cost is unknown unless evidenced.')
