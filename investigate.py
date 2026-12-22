"""Level 01 CLI: investigate a completed bundle or the local live monitor."""
import argparse
import json
import time
from pathlib import Path

from agent.cli import add_model_flags, run_investigation
from agent.report import save

ROOT=Path(__file__).resolve().parent


def latest_bundle(runtime):
    root=Path(runtime).resolve()
    pointer=json.loads((root/"latest.json").read_text(encoding="utf-8"))
    run=(root/pointer["session"]/pointer["run"]).resolve()
    if not run.is_relative_to(root) or not run.is_dir():
        raise ValueError("Invalid live monitor pointer")
    return run


def process(bundle,args):
    package=run_investigation(bundle,args,args.alert_id,args.max_calls,args.seconds)
    path=save(package,args.output,bundle)
    print(f"{package['decision']} | severity={package['severity']} | confidence={package['diagnosis']['confidence']}",flush=True)
    print("Investigation mode:",package["usage"]["mode"],flush=True)
    if "confidence_score" in package["diagnosis"]:
        print("Evidence confidence score:",package["diagnosis"]["confidence_score"],"/ 100",flush=True)
    print("Diagnosis:",package["diagnosis"]["what_went_wrong"],flush=True)
    print("Review:",path/"review.html",flush=True)
    return package


def main():
    p=argparse.ArgumentParser(description=__doc__)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument("--bundle",type=Path,help="Directory containing normalized incident evidence")
    group.add_argument("--latest",action="store_true",help="Investigate latest completed demo batch")
    group.add_argument("--watch",action="store_true",help="Poll for newly completed batches; stop with Ctrl+C")
    p.add_argument("--runtime",type=Path,default=ROOT/"runtime")
    p.add_argument("--output",type=Path,default=ROOT/"reports")
    p.add_argument("--alert-id",help="Select a signal and its related alerts within the batch")
    add_model_flags(p)
    p.add_argument("--max-calls",type=int,default=16)
    p.add_argument("--seconds",type=float,default=60)
    args=p.parse_args()
    if not 5<=args.max_calls<=50 or not 1<=args.seconds<=900:
        p.error("max-calls must be 5–50; seconds must be 1–900")
    if args.watch:
        seen=set()
        print("Watching local monitor for abnormal signals. Ctrl+C stops.",flush=True)
        try:
            while True:
                root=args.runtime.resolve()
                for path in sorted(root.glob("*/*/alerts.json")):
                    run=path.parent.resolve()
                    if (run in seen or not run.is_relative_to(root)
                            or path.is_symlink() or path.stat().st_size>1_000_000):
                        continue
                    # alerts.json is published last by the demo platform.
                    try:
                        alerts=json.loads(path.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        continue
                    if alerts:
                        process(run,args)
                    seen.add(run)
                time.sleep(2)
        except KeyboardInterrupt:
            return
    else:
        bundle=args.bundle if args.bundle else latest_bundle(args.runtime)
        process(bundle,args)


if __name__=="__main__":
    main()
