"""Level 01 CLI: investigate a completed bundle or the local live monitor."""
from fixrank.predict_fix import rank_fixes
from fixrank.crt import test_candidate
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


def get_fixrank_recommendations(package):

    diagnosis = package.get("diagnosis", {})

    # Only recommend fixes for confirmed real incidents
    if package.get("decision") != "real_incident":
        return []

    if not diagnosis.get("primary_root_cause"):
        return []

    if diagnosis.get("confidence") == "low":
        return []

    # Find the uniquely supported hypothesis
    supported = [
        h for h in package.get("hypotheses", [])
        if h.get("status") == "supported"
    ]

    if len(supported) != 1 or package.get("conflicts"):
        return []

    domain = supported[0].get("domain")

    # Map AgentTrace domains to FixRank categories and fixes
    fix_map = {
        "schema": (
            "schema_mismatch",
            ["update_schema"]
        ),
        "pipeline": (
            "pipeline_failure",
            ["check_pipeline_logs", "retry_pipeline"]
        ),
        "sql": (
            "runtime_error",
            ["fix_code"]
        ),
        "code": (
            "runtime_error",
            ["fix_code"]
        ),
        "cloud": (
            "cloud_degradation",
            ["check_service_status", "review_configuration"]
        ),
        "access": (
            "expired_token",
            ["refresh_token"]
        ),
        "infra": (
            "configuration_error",
            ["review_configuration", "rollback_configuration"]
        ),
        "dependency": (
            "api_rate_limit",
            ["add_retry", "increase_timeout"]
        ),
        "quality": (
            "missing_data",
            ["restore_data"]
        )
    }

    if domain not in fix_map:
        return []

    failure_type, candidate_fixes = fix_map[domain]

    # Require complete evidence before ranking
    missing = diagnosis.get("missing_evidence", [])

    if missing:
        return []

    return rank_fixes(
        failure_type,
        1,
        candidate_fixes
    )



def process(bundle, args):
    package = run_investigation(
        bundle, args, args.alert_id, args.max_calls, args.seconds
    )

    package["remediation_recommendations"] = (
        get_fixrank_recommendations(package)
    )

    # CRT: Test schema remediation in isolation
   
    # CRT: Compare remediation candidates
    package["crt_results"] = []

    recommendations = package["remediation_recommendations"]

    if any(item["fix"] == "update_schema" for item in recommendations):

        source_file = Path(bundle) / "source.csv"

        for fix in [
            "rename_field",
            "add_empty_field",
            "keep_original"
        ]:
            result = test_candidate(source_file, fix)
            package["crt_results"].append(result)

            # CRT risk assessment
    passed_fixes = [
        result for result in package["crt_results"]
        if result["status"] == "PASS"
    ]

    if passed_fixes:
        package["crt_risk_assessment"] = {
            "selected_fix": passed_fixes[0]["fix"],
            "risk_level": "MEDIUM",
            "reason": (
                "The fix passed isolated schema and data-quality "
                "checks, but production compatibility has not been verified."
            ),
            "human_approval_required": True,
            "production_execution": "NOT_AUTHORIZED"
        }
    else:
        package["crt_risk_assessment"] = {
            "selected_fix": "None",
            "risk_level": "HIGH",
            "reason": "No candidate remediation passed CRT validation.",
            "human_approval_required": True,
            "production_execution": "NOT_AUTHORIZED"
        }


    path = save(package, args.output, bundle)

    print(
        f"{package['decision']} | severity={package['severity']} "
        f"| confidence={package['diagnosis']['confidence']}",
        flush=True
    )

    print("Investigation mode:", package["usage"]["mode"], flush=True)

    if "confidence_score" in package["diagnosis"]:
        print(
            "Evidence confidence score:",
            package["diagnosis"]["confidence_score"],
            "/ 100",
            flush=True
        )

    print(
        "Diagnosis:",
        package["diagnosis"]["what_went_wrong"],
        flush=True
    )

    print("\nFIXRANK RECOMMENDATIONS:", flush=True)

    if recommendations:
        for index, item in enumerate(recommendations, 1):
            print(
                f"{index}. {item['fix']} "
                f"-> Model score: {item['success_probability']}%",
                flush=True
            )
    else:
        print("No recommendations available.", flush=True)

    print("\nCRT CANDIDATE COMPARISON:", flush=True)

    for result in package["crt_results"]:
     print(result, flush=True)

    for conflict in package.get("conflicts", []):
        print(
            "Conflict:",
            conflict["claim"],
            "| Check:",
            conflict["verify"],
            flush=True
        )

    print("Review:", path / "review.html", flush=True)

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
