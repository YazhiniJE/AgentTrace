"""Render recorded evaluation outcomes without launching or changing investigations."""
import json
from collections import Counter
from html import escape


def render(directory, css, challenge=None, followup=None):
    def read(folder,group):
        if folder is None or not (folder/'results.json').is_file():return []
        try:return [dict(row,evaluation_group=group) for row in json.loads((folder/'results.json').read_text())]
        except (OSError,ValueError):return []
    primary=read(directory,'primary'); additional=read(challenge,'challenge'); regression=read(followup,'followup')
    rows=primary+additional+regression; expected_total=36+(4 if challenge is not None else 0)+(2 if followup is not None else 0)
    complete=(directory/'summary.json').is_file() and (challenge is None or (challenge/'summary.json').is_file()) and (followup is None or (followup/'summary.json').is_file())
    if not rows:
        return f"""<!doctype html><html lang="en"><meta charset="utf-8">
        <title>AgentTrace evaluation</title><style>{css}</style>
        <main class="wrap evaluation"><a href="/">Return to dashboard</a>
        <h1>No local evaluation runs yet</h1>
        <p>Run the following commands from the project directory with Ollama running. Reload this page to see the results.</p>
        <pre>.venv/bin/python -m benchmarks.level2_unseen reports/level2-final-36 --seed 925137
.venv/bin/python -m benchmarks.level2_unseen reports/level2-challenge-4 --seed 601823 --challenge
.venv/bin/python -m benchmarks.level2_unseen reports/level2-followup-2 --seed 170821 --followup</pre></main></html>"""
    count=len(rows); completed=sum('error' not in row for row in rows)
    correct=sum(row.get('classification_ok',False) for row in rows)
    causes=sum(row.get('component_ok',False) for row in rows)
    recommendations=sum(row.get('recommendation_ok',False) for row in rows)
    patches=[r for r in rows if r.get('task')=='patch']; validated=sum(r.get('behavioral')=='passed' for r in patches); heldout=sum(r.get('holdout_pass') is True for r in patches)
    metrics=[('Completed',f'{completed}/{expected_total if not complete else count}'),('Incident decision',f'{correct}/{count}'),('Affected component / abstention',f'{causes}/{count}'),('Recommendation outcome',f'{recommendations}/{count}'),('Patch acceptance',f'{validated}/{len(patches)}'),('Independent holdout',f'{heldout}/{len(patches)}')]
    html=''.join(f'<div class="validation-metric"><span class="kicker">{escape(label)}</span><strong>{escape(value)}</strong></div>' for label,value in metrics)
    actions=Counter(r.get('action','error') for r in rows)
    action_text=' · '.join(f'{escape(action.replace("_"," "))}: {n}' for action,n in actions.items())
    def result(row,key):
        value=row.get(key)
        if value is None:return '—'
        return f'<span class="badge {"supported" if value else "weakened"}">{"Pass" if value else "Miss"}</span>'
    parts=[]
    for row in rows:
        identifier=row.get('approval_id','')
        route={'challenge':'challenge','followup':'followup'}.get(row['evaluation_group'],'package')
        link=f'<a href="/evaluation/{route}/{escape(identifier)}">Package</a>' if identifier and len(identifier)==32 and all(c in '0123456789abcdef' for c in identifier) else '—'
        parts.append('<tr>'+''.join([f'<td><strong>{escape(str(row["scenario"]).replace("_"," "))}</strong><small>{escape(row["evaluation_group"])} · {escape(row["key"])}</small></td>',f'<td>{escape(row["task"].replace("_"," "))}</td>',f'<td>{result(row,"classification_ok")}</td>',f'<td>{result(row,"component_ok")}</td>',f'<td>{escape(str(row.get("action","error")).replace("_"," "))}</td>',f'<td>{result(row,"recommendation_ok")}</td>',f'<td>{result(row,"holdout_pass")}</td>',f'<td>{link}</td>'])+'</tr>')
    status='Completed evaluation' if complete else 'Evaluation in progress'
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AgentTrace evaluation</title><style>{css}</style></head><body><header><div class="wrap bar"><strong class="brand">AgentTrace</strong><a href="/">Return to dashboard</a></div></header><main class="wrap evaluation"><div class="toolbar"><div><span class="badge pending">{status}</span><h1>{expected_total} new synthetic incident cases</h1><p>Local runs with held-out inputs for patches. Each row reflects the build used for that run. 36 core cases, four stress cases and two fresh follow-up cases after improving multi-edit search. </p></div></div><div class="eval-metrics">{html}</div><div class="eval-note"><b>Observed actions</b><p>{action_text or 'Waiting for first result'}</p><p>Test fixtures use normalized evidence and related repair families. Repair outcome requires the held-out check; advice/control outcome accepts the expected safe action. These measurements do not establish production remediation accuracy.</p></div><div class="eval-table"><table><thead><tr><th>Scenario</th><th>Task</th><th>Decision</th><th>RCA</th><th>Action</th><th>Outcome</th><th>Holdout</th><th>Review</th></tr></thead><tbody>{''.join(parts)}</tbody></table></div></main></body></html>'''
