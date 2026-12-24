import io
import json
import tempfile
import unittest
from pathlib import Path
from contextlib import redirect_stdout

from agent.report import render
from agent.stream import consume
from agent.workflow import investigate
from main import run_batch, start_session
from simulator.replay import snapshot, replay


def report(data):
    results = []
    with redirect_stdout(io.StringIO()):
        consume(io.BytesIO(json.dumps(data).encode()), lambda p: results.append(investigate(p)))
    return results[0]


class ReplayTests(unittest.TestCase):
    def test_interventions(self):
        for release, pool, status, wanted in [(2,8,429,["gateway"]), (2,0,429,["pool","gateway"]),
                                               (3,8,200,["release"]), (3,0,503,["release","pool","gateway"])]:
            package = report(snapshot(dict(release=release, pool=pool, gateway=status)))
            before = json.dumps(package)
            result = replay(package)
            self.assertEqual(json.dumps(package), before)
            self.assertEqual(result["minimal_restoring_sets"], [wanted])
            self.assertFalse(result["trials"][0]["restored"])
            self.assertTrue(result["trials"][-1]["restored"])
            self.assertIn("Isolated counterfactual", render(dict(package, replay=result)))
            package["incident"]["signals"][0]["observed"] = 1
            with self.assertRaises(ValueError):
                replay(package)

    def test_counts(self):
        example = Path(__file__).resolve().parents[1] / "examples/conflict.jsonl"
        result = report(json.loads(example.read_text()))
        self.assertEqual(result["decision"], "real_incident")
        self.assertEqual({c["kind"] for c in result["conflicts"]}, {"freshness","count"})
        self.assertIn("10000 required", render(result))
        self.assertIsNone(result["diagnosis"]["first_affected_component"])

    def test_conflicting_readings(self):
        data = snapshot(dict(release=1,pool=4,gateway=429))
        data["observations"].append(dict(data["observations"][-1], reading={"http_status":200}))
        result = report(data)
        self.assertEqual(result["conflicts"][0]["kind"], "measurement")
        self.assertIsNone(result["diagnosis"]["first_affected_component"])
        with self.assertRaises(ValueError):
            replay(result)

    def test_schema_conflicts(self):
        with tempfile.TemporaryDirectory() as temp:
            session = start_session(temp)
            run_batch(session, 1, "normal")
            bundle = Path(run_batch(session, 2, "schema")["run"])
            changes = bundle/"changes.json"
            event = json.loads(changes.read_text())[0]
            changes.write_text(json.dumps([dict(event, timestamp="1990-01-01")]))
            self.assertEqual(investigate(bundle)["diagnosis"]["confidence"], "medium")
            with (bundle/"logs.jsonl").open("a") as file:
                file.write(json.dumps(dict(component="orders_source",event="delivery_status",file_present=False))+"\n")
            result = investigate(bundle)
            self.assertEqual(result["diagnosis"]["confidence"], "low")
            self.assertEqual(result["conflicts"][0]["kind"], "delivery")
            self.assertTrue(result["conflicts"][0]["evidence_ids"])
