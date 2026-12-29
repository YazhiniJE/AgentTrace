"""Generate a Level 2 approval package for an authorized incident bundle or practice case."""
import argparse
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from agent.workflow import investigate
from agent.llm_graph import investigate_llm
from approval.storage import ApprovalStore
from approval.package import export
from approval.followup import ReviewInputError, compare_revision, extend_practice
from remediation.graph import recommend
from showcase import CASES, make_case

ROOT = Path(__file__).resolve().parent
LEVEL2_CASES = (*CASES, "patch", "validation")


def make_level2_case(bundle, case, *, followup=False):
    if case == "catalog":
        from remediation.examples import make_schema_case
        make_schema_case(bundle)
    elif case == "patch":
        from remediation.examples import make_patch_case
        make_patch_case(bundle)
    elif case == "validation":
        from remediation.examples import make_validation_case
        make_validation_case(bundle, followup=followup)
    else:
        make_case(bundle, case)


def run_bundle(bundle, *, model=None, feedback='', progress=None, previous=None):
    if model:
        kwargs = {'review_feedback':feedback} if feedback else {}
        diagnosis = investigate_llm(bundle, model, provider='local', seconds=120, allow_fallback=False, progress=progress, **kwargs)
    else:
        diagnosis = investigate(bundle, followup=bool(previous))
    package = recommend(diagnosis, bundle=bundle, model=model, feedback=feedback, progress=progress)
    if previous:
        compare_revision(previous, package, feedback)
    return diagnosis, package


def run_case(case, *, model=None, feedback='', progress=None, previous=None, supplied=None):
    with TemporaryDirectory() as temp:
        bundle = Path(temp).resolve()/f'sample-{LEVEL2_CASES.index(case)+1:02d}'
        make_level2_case(bundle, case, followup=bool(previous))
        try:
            inputs = extend_practice(bundle, previous, supplied) if previous else {}
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError) as exc:
            raise ReviewInputError("Check the JSON, batch, component, time window and test format. Use distinct, sanitized records.") from exc
        diagnosis, package = run_bundle(bundle, model=model, feedback=feedback, progress=progress, previous=previous)
        if inputs:
            package["review_inputs"] = inputs
        return diagnosis, package


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--bundle', type=Path)
    group.add_argument('--case', choices=LEVEL2_CASES)
    group.add_argument('--all', action='store_true')
    group.add_argument('--replay', action='store_true', help='Run the isolated publication simulator and counterfactual trials')
    group.add_argument('--review', help='Review a stored package ID')
    p.add_argument('--model', help='Local Ollama model; default is deterministic')
    p.add_argument('--output', type=Path, default=ROOT/'reports')
    p.add_argument('--decision', choices=('approve','reject','investigate'))
    p.add_argument('--reviewer')
    p.add_argument('--comment', default='')
    p.add_argument('--parent', help='Package ID awaiting further investigation, used with --bundle or --case')
    args = p.parse_args()
    if args.bundle:
        bundle, output = args.bundle.resolve(), args.output.resolve()
        if output == bundle or output.is_relative_to(bundle) or ((bundle.parent/'warehouse.sqlite3').exists() and output.is_relative_to(bundle.parent)):
            p.error('Output must be outside the investigated evidence bundle/session')
    store = ApprovalStore(args.output/'approvals.sqlite3')
    if args.review:
        current = store.get(args.review)
        if args.decision:
            a = current['approval']
            if not args.reviewer:
                p.error('--reviewer is required for a decision')
            current = store.decide(a['id'],a['revision'],a['digest'],args.decision,args.reviewer,args.comment)
        print(export(current,args.output))
        return
    previous = store.get(args.parent) if args.parent else None
    if previous and (previous['approval']['status'] != 'investigation_requested' or not (args.bundle or args.case)):
        p.error('Parent must await further investigation and a bundle or practice case must be supplied')
    feedback = previous['approval']['history'][-1]['comment'] if previous else ''
    def save_result(package, source):
        if previous:
            old = previous['investigation']['incident']['signals']
            new = package['investigation']['incident']['signals']
            keys = lambda rows: {(r.get('alert_id'),r.get('batch_id')) for r in rows}
            if source != store.source(args.parent) or keys(old) != keys(new):
                p.error('Further investigation must concern the same incident and source')
        return store.create(package,source,parent=previous['approval'] if previous else None)
    if args.replay:
        from simulator.replay import snapshot
        from agent.stream import consume
        from remediation.replay import evaluate
        def replay_bundle(bundle):
            _, package = run_bundle(bundle,model=args.model)
            print(export(save_result(evaluate(package),'isolated-replay'),args.output))
        if consume(io.BytesIO(json.dumps(snapshot({'release':2,'pool':0,'gateway':503})).encode()),replay_bundle):
            raise SystemExit(1)
    elif args.bundle:
        _, package = run_bundle(args.bundle.absolute(),model=args.model,feedback=feedback,previous=previous)
        print(export(save_result(package,'bundle'),args.output))
    else:
        for case in LEVEL2_CASES if args.all else [args.case]:
            _, package = run_case(case,model=args.model,feedback=feedback,previous=previous)
            saved=save_result(package,'practice:'+case)
            print(case, saved['recommendation']['action_type'], saved['verification']['status'], export(saved,args.output), flush=True)

if __name__ == '__main__':
    main()
