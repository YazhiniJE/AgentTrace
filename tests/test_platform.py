import json
import tempfile
import unittest
from pathlib import Path

from dashboard import latest, render
from main import run_batch, start_session


class PlatformTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.runtime = Path(self.tmp.name)
        self.session = start_session(self.runtime)
        self.base = run_batch(self.session, 1, "normal")

    def test_normal(self):
        self.assertEqual(self.base["status"], "SUCCESS")
        self.assertEqual(self.base["alerts"], [])
        self.assertEqual(self.base["metrics"]["report_rows"], 10)
        self.assertTrue(self.base["metrics"]["fresh"])

    def check_failure(self, scenario, failed_component):
        result = run_batch(self.session, 2, scenario)
        self.assertEqual(result["status"], "FAILED")
        self.assertFalse(result["metrics"]["fresh"])
        self.assertEqual(result["metrics"]["report_batch_id"],
                         self.base["metrics"]["report_batch_id"])
        self.assertIn("report_freshness", [a["metric"] for a in result["alerts"]])
        run = Path(result["run"])
        events = [json.loads(line) for line in (run / "logs.jsonl").read_text().splitlines()]
        self.assertTrue(any(e["component"] == failed_component and e["level"] == "ERROR"
                            for e in events))
        return run

    def test_schema(self):
        run = self.check_failure("schema", "transformation")
        self.assertIn("price_per_unit", (run / "source.csv").read_text().splitlines()[0])
        changes = json.loads((run / "changes.json").read_text())
        self.assertEqual(changes[0]["current_version"], 2)

    def test_duplicate(self):
        self.check_failure("duplicate", "transformation")

    def test_invalid_price(self):
        self.check_failure("invalid_price", "transformation")

    def test_source_unavailable(self):
        run = self.check_failure("source_unavailable", "ingestion")
        self.assertFalse((run / "source.csv").exists())

    def test_missing(self):
        result = run_batch(self.session, 2, "missing")
        self.assertEqual(result["status"], "SUCCESS")
        self.assertTrue(result["metrics"]["fresh"])
        self.assertEqual(result["metrics"]["report_rows"], 2)
        self.assertIn("record_count", [a["metric"] for a in result["alerts"]])

    def test_demand_dip(self):
        result = run_batch(self.session, 2, "demand_dip")
        self.assertEqual(result["status"], "SUCCESS")
        self.assertEqual(result["metrics"]["report_rows"], result["metrics"]["expected_rows"])
        self.assertTrue(result["metrics"]["fresh"])
        self.assertEqual([a["metric"] for a in result["alerts"]], ["revenue_drop"])

    def test_recovery(self):
        self.check_failure("schema", "transformation")
        result = run_batch(self.session, 3, "normal")
        self.assertEqual(result["status"], "SUCCESS")
        self.assertTrue(result["metrics"]["fresh"])
        self.assertEqual(result["alerts"], [])

    def test_dashboard(self):
        data = latest(self.runtime)
        self.assertEqual(data["run"]["status"], "SUCCESS")
        self.assertIn("Commerce pipeline monitor", render(data))
        self.assertIn("No batches yet", render(None))


if __name__ == "__main__":
    unittest.main()
