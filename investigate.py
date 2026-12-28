"""Level 01 CLI: investigate a completed bundle or the local live monitor."""
import argparse
from agent.evidence import EvidenceStore, latest_bundle, directory
import time
from pathlib import Path

from agent.cli import add_model_flags, run_investigation
from agent.report import save

ROOT=Path(__file__).resolve().parent


def poll(args, seen, failures):
    root = directory(args.runtime)
    for run in sorted(root.glob("*/*")):
        if not run.is_dir():
            continue
        try:
            stamp = (run / "alerts.json").lstat()
        except OSError:
            continue
        version = (run, stamp.st_mtime_ns, stamp.st_size, stamp.st_ino)
        if version in seen:
            continue
        try:
            store = EvidenceStore(run)
            if store.read("alerts"):
                process(run, args)
        except (OSError, ValueError, RuntimeError) as exc:
            failures[run] = failures.get(run, 0) + 1
            attempt = failures[run]
            print(f"Invalid or unavailable batch ({type(exc).__name__}), attempt {attempt}/3",
                  flush=True)
            if attempt < 3:
                continue
            print("Retry limit reached. Inspect input and replay with --bundle.", flush=True)
        seen.add(version)
        failures.pop(run, None)


def process(bundle,args):
    package=run_investigation(bundle,args,args.alert_id,args.max_calls,args.seconds)
    path=save(package,args.output,bundle)
    print(f"{package['decision']} | severity={package['severity']} | confidence={package['diagnosis']['confidence']}",flush=True)
    print("Investigation mode:",package["usage"]["mode"],flush=True)
    if "confidence_score" in package["diagnosis"]:
        print("Evidence confidence score:",package["diagnosis"]["confidence_score"],"/ 100",flush=True)
    print("Diagnosis:",package["diagnosis"]["what_went_wrong"],flush=True)
    for conflict in package.get("conflicts", []):
        print("Conflict:", conflict["claim"], "| Check:", conflict["verify"], flush=True)
    print("Review:",path/"review.html",flush=True)
    return package


def main():
    p=argparse.ArgumentParser(description=__doc__)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument("--stream",action="store_true",help="Read one monitoring snapshot per line from stdin")
    group.add_argument("--bundle",type=Path,help="Directory containing normalized incident evidence")
    group.add_argument("--latest",action="store_true",help="Investigate latest completed demo batch")
    group.add_argument("--watch",action="store_true",help="Poll for newly completed batches; stop with Ctrl+C")
    p.add_argument("--runtime",type=Path,default=ROOT/"runtime")
    p.add_argument("--output",type=Path,default=ROOT/"reports")
    p.add_argument("--alert-id",help="Select a signal and its related alerts within the batch")
    add_model_flags(p)
    p.add_argument("--max-calls",type=int,default=16)
    args=p.parse_args()
    if not 5<=args.max_calls<=50:
        p.error("max-calls must be 5 to 50")
    if args.stream:
        import sys
        from agent.stream import consume
        if args.alert_id:
            p.error("Stream snapshots contain one signal each")
        if consume(sys.stdin.buffer, lambda bundle: process(bundle, args)):
            raise SystemExit(1)
        return
    if args.watch:
        seen=set()
        failures={}
        print("Watching local monitor for abnormal signals. Ctrl+C stops.",flush=True)
        try:
            while True:
                poll(args, seen, failures)
                time.sleep(2)
        except KeyboardInterrupt:
            return
    else:
        bundle=args.bundle if args.bundle else latest_bundle(args.runtime)
        process(bundle,args)


if __name__=="__main__":
    main()
