"""Export the same versioned package as JSON and a human-readable review."""
import json
from html import escape
from pathlib import Path
from agent.report import render as diagnosis_html
from agent.plain import recommended_fix, schema_checked, source_name, verification_label


def render(package):
    quote = lambda value: escape(str(value if value is not None else 'Unknown'))
    proposal = package['recommendation']; verified = package['verification']; risk = package['risk']; approval = package['approval']
    def entries(items):
        return '<ul>' + ''.join('<li>'+quote(item)+'</li>' for item in items) + '</ul>'
    records = {r['id']: r for r in package['evidence']}
    def refs(ids):
        return ' '.join(f'<a class="evidence-tag" href="#{quote(i)}">{quote(source_name(records[i]["source"]))}</a>'
                        for i in ids if i in records)
    target = proposal['target']
    followup = package.get('followup')
    comparison = ''
    if followup:
        checks = ''.join('<li>'+quote(c['text'])+' '+refs(c['evidence_ids'])+'</li>' for c in followup['checks'])
        comparison = (f'<section><h2>Follow-up to revision {quote(followup["previous_revision"])}</h2>'
                      f'<p>{quote(followup["comment"])}</p><p>{quote(followup["summary"])}</p>'
                      f'<p>{quote(followup["sources"])}</p><ul>{checks}</ul>'
                      f'<h3>Outstanding evidence</h3>{entries(followup["missing_evidence"])}</section>')
    outcome = f'''<section><h2>Level 2 recommendation</h2><p><strong>{quote(recommended_fix(package))}</strong></p>
    <p>Proposed only. No changes applied.</p><p>Rationale {quote(proposal.get('rationale',package['investigation']['diagnosis']['what_went_wrong']))}</p><p>Target component {quote(target['component'])}, repository {quote(target['repository'])}, file {quote(target['path'])}, revision {quote(target['revision'])}</p>
    <p>{quote(verification_label(verified, schema_checked=schema_checked(package)))} · Risk {quote(risk['level'])} · Review {quote(approval['status'].replace('_',' '))} · Revision {quote(approval['revision'])}</p><p>{refs(proposal['evidence_ids'])}</p>
    <details><summary>Proposed diff and technical verification</summary><pre>{quote(proposal['proposed_diff'] or 'No exact patch available')}</pre>{entries([c['check']+': '+c['detail'] for c in verified['checks']])}</details>
    <details><summary>Risks and impacted components</summary>{entries(risk['risks'])}{entries(risk['observed_components']+risk['potential_downstream'])}<p>{refs(risk['evidence_ids'])}</p></details>
    <details><summary>Validation and rollback</summary>{entries(verified['validation_plan'])}<p>{quote(verified['rollback'])}</p>{entries(proposal.get('preconditions',[]))}</details>
    <details><summary>Alternatives and selection</summary><p>{quote(package['selection_reason'])}</p>{entries([c['description']+' — '+verification_label(c['verification']) for c in package['alternatives']])}</details>
    <details><summary>Approval history and usage</summary><pre>{quote(json.dumps({'approval':approval,'usage':package['usage']},indent=2))}</pre></details><details><summary>Complete activity trace</summary><pre>{quote(json.dumps(package['trace'],indent=2))}</pre></details></section>'''
    if verified.get('counterfactual'):
        experiment=verified['counterfactual']
        outcome += f'<section><h2>Isolated counterfactual validation</h2><p>Current behavior: {quote(experiment["baseline_passed"])} of {quote(experiment["total"])} acceptance cases. Proposed behavior: {quote(experiment["candidate_passed"])} of {quote(experiment["total"])}. {quote(experiment["limitation"])}</p><details><summary>Measured outputs</summary><pre>{quote(json.dumps(experiment,indent=2))}</pre></details></section>'
    if package.get("fixrank"):
        ranked = package["fixrank"]
        items = [f'{row["fix"].replace("_", " ")} — model score {row["model_score"]}/100' for row in ranked["rankings"]]
        outcome += f'<details><summary>FixRank candidate ranking</summary><p>{quote(ranked["limitation"])}</p>{entries(items or [ranked.get("reason", "No ranking")])}<p>{refs(ranked.get("evidence_ids", []))}</p></details>'
    if package.get("crt"):
        crt = package["crt"]
        items = [f'{row.get("description", row["fix"].replace("_", " "))} — {row["status"]}' for row in crt.get("trials", [])]
        heading = "CRT patch candidate tests" if crt.get("scope") == "patch" else "CRT schema repair tests"
        outcome += f'<details><summary>{heading}</summary><p>{quote(crt.get("limitation", crt.get("reason")))}</p>{entries(items)}<p>{refs(crt.get("evidence_ids", []))}</p><pre>{quote(json.dumps(crt.get("trials", []),indent=2))}</pre></details>'
    if package.get('counterfactual'):
        experiment = package['counterfactual']
        outcome += '<section><h2>Isolated counterfactual experiment</h2><p>'+quote(experiment['limitation'])+'</p><p>Minimal restoring sets</p>'+entries(experiment['minimal_restoring_sets'])+'<pre>'+quote(json.dumps(experiment['trials'],indent=2))+'</pre></section>'
    snapshot = ''.join(f'<article id="{quote(r["id"])}"><h3>{quote(r["id"])} · {quote(r["source"])}</h3><p>SHA-256 {quote(r["sha256"])}</p><pre>{quote(json.dumps(r["data"],indent=2))}</pre></article>' for r in package['evidence'] if r['id'].startswith(('E-remediation-','E-validation-')))
    return diagnosis_html(package['investigation'], approval=package).replace('<main>', '<main>'+comparison+outcome+snapshot, 1).replace('LEVEL 01 · DIAGNOSIS','LEVEL 02 · APPROVAL PACKAGE',1)


def export(package, output):
    a = package['approval']; destination = Path(output) / f"approval-{a['id']}-r{a['revision']}"
    destination.mkdir(parents=True, exist_ok=True)
    for filename, content in [('approval.json',json.dumps(package,indent=2,ensure_ascii=False)), ('review.html',render(package)), ('trace.json',json.dumps(package['trace'],indent=2)), ('usage.json',json.dumps(package['usage'],indent=2))]:
        (destination/filename).write_text(content+'\n',encoding='utf-8')
    return destination
