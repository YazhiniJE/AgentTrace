"""Public synthetic Level 2 practice case with captured configuration revisions."""
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from showcase import make_case


def make_schema_case(bundle):
    """Capture the existing commerce schema incident as a reproducible practice case."""
    from main import run_batch

    session = bundle.parent / "schema-practice"
    session.mkdir()
    run_batch(session, 1, "normal")
    capture = run_batch(session, 2, "schema")
    shutil.copytree(Path(capture["run"]), bundle)

    # Use stable synthetic timestamps so follow-up revisions preserve the same
    # incident identity and evidence rather than inheriting the wall clock.
    documents = {}
    timestamps = set()
    def visit(value, replace=None):
        if isinstance(value, dict):
            return {key: visit(item, replace) for key, item in value.items()}
        if isinstance(value, list):
            return [visit(item, replace) for item in value]
        if isinstance(value, str):
            try:
                stamp = datetime.fromisoformat(value)
            except ValueError:
                return value
            if stamp.tzinfo is not None:
                timestamps.add(value)
                return replace[value] if replace is not None else value
        return value
    for path in sorted(bundle.iterdir()):
        if path.suffix == ".json":
            documents[path] = json.loads(path.read_text())
        elif path.suffix == ".jsonl":
            documents[path] = [json.loads(line) for line in path.read_text().splitlines()]
    for value in documents.values():
        visit(value)
    start = datetime(2026, 11, 8, 3, 14, tzinfo=timezone.utc)
    normalized = {stamp: (start + timedelta(seconds=i)).isoformat() for i, stamp in enumerate(sorted(timestamps))}
    for path, value in documents.items():
        value = visit(value, normalized)
        if path.name == "metrics.json":
            value["duration_seconds"] = 0
        path.write_text("".join(json.dumps(row) + "\n" for row in value) if path.suffix == ".jsonl" else json.dumps(value))


def make_patch_case(bundle):
    make_case(bundle, 'library')
    batch = bundle.name
    (bundle/'changes.json').write_text(json.dumps([{
        'component':'renderer','batch_id':batch,'timestamp':'2026-11-08T03:14:15Z',
        'event':'configuration_updated','previous_version':'r6','current_version':'r7'}]))
    (bundle/'remediation_targets.json').write_text(json.dumps([{
        'component':'renderer','batch_id':batch,'repository':'synthetic/observatory',
        'path':'renderer/settings.json','language':'json','current_revision':'r7','previous_revision':'r6',
        'current':'{\n  "library_major": 7\n}\n','previous':'{\n  "library_major": 6\n}\n'}]))


def make_validation_case(bundle, *, followup=False):
    """A novel filter regression with a separately supplied acceptance contract."""
    from agent.stream import convert
    from agent.evidence import FILES
    bundle.mkdir()
    batch=bundle.name
    stamp='2026-11-09T03:15:'
    telemetry=dict(batch_id=batch,timestamp=stamp+'45Z',steps=[dict(component='inventory_feed',status='SUCCESS'),dict(component='stock_query',status='FAILED',upstream=['inventory_feed']),dict(component='availability_report',status='SKIPPED',upstream=['stock_query'])],
                   signal=dict(component='availability_report',metric='published_rows',observed=0,expected=3,rule='equals'),
                   observations=[dict(component='stock_query',source_kind='query_engine',timestamp=stamp+'17Z',baseline={'filtered_rows':3},reading={'filtered_rows':1})],
                   logs=[dict(component='stock_query',event='failed',timestamp=stamp+'20Z',error_type='FILTER_CARDINALITY_REJECTED',measured=1,limit_value=3)],
                   metrics=dict(fresh=False,report_rows=0,expected_rows=3))
    for kind,value in convert(telemetry).items():
        (bundle/FILES[kind]).write_text(''.join(json.dumps(r)+'\n' for r in value) if kind=='logs' else json.dumps(value))
    (bundle/'report.json').write_text(json.dumps({'batch_id':batch,'row_count':0}))
    target=dict(component='stock_query',batch_id=batch,repository='synthetic/stockflow',path='queries/availability.sql',language='sql',current_revision='rev9',current='SELECT sku FROM inventory WHERE quantity > 4 ORDER BY sku\n')
    (bundle/'remediation_targets.json').write_text(json.dumps([target]))
    tests=[]
    for rows in [[[1,3],[2,4],[3,4],[4,9]], [[10,0],[11,4],[12,8]], [[21,2],[22,7],[23,9]]]:
        tests.append({'input':{'inventory':{'columns':['sku','quantity'],'rows':rows}},'expected':[[r[0]] for r in rows if r[1]>=4]})
    if followup:
        # Separately authored synthetic acceptance examples, withheld from
        # the initial review and from both candidate generators.
        for rows, expected in [
            ([[30, 4], [31, 4]], [[30], [31]]),
            ([[42, 3], [41, 1]], []),
            ([[53, 8], [52, 4], [51, 2]], [[52], [53]]),
        ]:
            tests.append({'input':{'inventory':{'columns':['sku','quantity'],'rows':rows}},'expected':expected})
    contract={k:target[k] for k in ('component','batch_id','repository','path','current_revision')};contract.update(kind='sql',spec={},cases=tests)
    (bundle/'remediation_validation.json').write_text(json.dumps([contract]))
