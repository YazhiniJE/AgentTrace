"""One-command synthetic demo. The simulator is separate from the agent."""
import argparse
from pathlib import Path

from main import run_batch, start_session
from simulator.incidents import DOMAINS, PROBES, simulate
from simulator.scenarios import SCENARIOS
from agent.cli import add_model_flags, run_investigation
from agent.report import save

ROOT=Path(__file__).resolve().parent

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--scenario",choices=(*SCENARIOS, *PROBES),default="schema")
    add_model_flags(p)
    p.add_argument("--domain", choices=DOMAINS)
    args = p.parse_args()
    if args.scenario in PROBES:
        args.domain = args.domain or "ecommerce"
    elif args.domain and args.scenario != "normal":
        p.error("Legacy CSV scenarios use the original pipeline. Omit --domain.")
    session=start_session(ROOT/"runtime")
    run_batch(session,1,"normal",args.domain)
    observed=run_batch(session,2,args.scenario,args.domain)
    # Only the path, not the selected simulator scenario, reaches the investigator.
    package=run_investigation(observed["run"],args)
    path=save(package,ROOT/"reports",observed["run"])
    print(package["decision"],"|",package["severity"],"|",package["diagnosis"]["confidence"])
    print("Investigation mode:",package["usage"]["mode"])
    if "confidence_score" in package["diagnosis"]:
        print("Evidence confidence score:",package["diagnosis"]["confidence_score"],"/ 100")
    print(package["diagnosis"]["what_went_wrong"])
    print("JSON:",path/"diagnosis.json")
    print("Review:",path/"review.html")
    print("Trace:",path/"trace.json")
