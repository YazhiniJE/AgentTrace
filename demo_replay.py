"""Run an isolated counterfactual experiment after a read-only investigation."""
import argparse
import io
import json
from pathlib import Path

from agent.report import save
from agent.stream import consume
from agent.workflow import investigate
from simulator.replay import replay, snapshot


def demo(settings, output):
    def review(bundle):
        package = investigate(bundle)
        result = package["replay"] = replay(package)
        for trial in result["trials"]:
            print(", ".join(trial["reset"]) or "Observed", "=>", trial["outcome"], trial["rows"])
        print("Minimal restoring sets", result["minimal_restoring_sets"])
        print(result["limitation"])
        print(save(package, output, bundle) / "review.html")

    raw = json.dumps(snapshot(settings)).encode()
    if consume(io.BytesIO(raw), review):
        raise ValueError("Invalid simulated snapshot")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=int, default=2, choices=[1, 2, 3])
    parser.add_argument("--pool", type=int, default=8, choices=[0, 4, 8])
    parser.add_argument("--gateway", type=int, default=429, choices=[200, 429, 503])
    demo(vars(parser.parse_args()), Path(__file__).parent / "reports")
