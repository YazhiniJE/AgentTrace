"""Ground truth is test-only and never enters the evidence directory."""
import json
import tempfile
import unittest
from pathlib import Path

from agent.evidence import EvidenceStore
from agent.llm_tools import InvestigationTools
from agent.workflow import PLAYBOOKS, investigate, select_alerts
from main import run_batch, start_session
from simulator.incidents import DOMAINS, PROBES

EXPECTED = {
    "pipeline": "job_timeout upstream_failure missed_schedule",
    "schema": "column_renamed type_changed field_removed",
    "sql": "sql_syntax_error incorrect_join invalid_aggregation",
    "cloud": "bigquery_outage quota_exceeded regional_degradation",
    "access": "permission_denied expired_token connection_timeout",
    "infra": "disk_full memory_exhaustion incorrect_config",
    "dependency": "api_rate_limit api_error api_timeout",
    "quality": "duplicate_records null_values distribution_shift",
    "code": "python_exception dependency_mismatch logic_error",
}


class WorkloadTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.session = start_session(temp.name)

    def batch(self, n=2, scenario="permission_denied", domain="banking"):
        return Path(run_batch(self.session, n, scenario, domain)["run"])

    def test_matrix(self):
        self.assertEqual(set(PROBES), set(" ".join(EXPECTED.values()).split()))
        n = 0
        for domain, (source, worker, target) in DOMAINS.items():
            for cls, names in EXPECTED.items():
                for scenario in names.split():
                    n += 1
                    with self.subTest(domain=domain, scenario=scenario):
                        root = self.batch(n, scenario, domain)
                        raw = "".join(p.read_text() for p in root.iterdir())
                        self.assertNotIn(scenario, raw)
                        self.assertNotIn('"domain"', raw)
                        result = investigate(root)
                        self.assertEqual(result["decision"], "real_incident")
                        diagnosis = result["diagnosis"]
                        self.assertEqual(diagnosis["domain"], PLAYBOOKS[cls]["domain"])
                        first = source if cls in ("pipeline", "dependency", "cloud") else worker
                        self.assertEqual(diagnosis["first_affected_component"], first)
                        self.assertEqual(diagnosis["confidence"], "low")
                        self.assertEqual(result["observed_impact"]["failed"], [first])
                        self.assertIn(target, result["observed_impact"]["skipped"])
                        self.assertIn(target, result["dependencies"]["potential_downstream_of_first_component"])
                        self.assertTrue(set(diagnosis["evidence_ids"]) <= {e["id"] for e in result["evidence"]})

    def test_recovery(self):
        for n, scenario in enumerate(("normal", "api_timeout", "normal"), 1):
            result = investigate(self.batch(n, scenario))
            self.assertEqual(result["decision"], "real_incident" if n == 2 else "no_signal")

    def test_missing_stale_unrelated_and_conflicting(self):
        root = self.batch()
        path = root/"observations.json"
        obs = json.loads(path.read_text())[0]
        for rows in ([], [dict(obs, batch_id="other")], [dict(obs, component="unrelated")],
                     [dict(obs, timestamp="2000-01-01T00:00:00Z")],
                     [dict(obs, reading={"write_granted":1})],
                     [obs, dict(obs, source_kind="host",
                                baseline={"free_mb":128}, reading={"free_mb":0})]):
            path.write_text(json.dumps(rows))
            result = investigate(root)
            self.assertIsNone(result["diagnosis"]["first_affected_component"])
        path.write_text(json.dumps([obs]))
        (root/"logs.jsonl").write_text("")
        self.assertIsNone(investigate(root)["diagnosis"]["first_affected_component"])

    def test_views(self):
        root = self.batch(scenario="api_rate_limit")
        store = EvidenceStore(root)
        for kind in ("alerts","config","run"):
            store.read(kind)
        tools = InvestigationTools(store, select_alerts(store, None))
        rows = tools.dispatch({"tool":"get_api_history","service":"ledger"})
        self.assertEqual(rows[0]["data"]["comparison"]["actual"], 429)
        self.assertFalse(tools.view("get_api_history","settlement"))
        self.assertFalse(tools.view("get_api_history",end="2000-01-01"))
        self.assertEqual(tools.view("get_config","ledger")[0]["data"]["components"][0]["id"], "ledger")
        edges = tools.view("get_dependencies","ledger")[0]["data"]["dependencies"]
        self.assertEqual(edges, [{"upstream":"ledger","downstream":"reconciler"}])
        self.assertFalse(tools.dispatch({"tool":"get_metrics","service":"unrelated"}))
        self.assertFalse(tools.dispatch({"tool":"get_metrics","start":"invalid"}))

    def test_dashboard_and_prior_run(self):
        import dashboard
        self.batch(1, "normal")
        root = self.batch()
        data = dashboard.latest(self.session.parent)
        page = dashboard.render(data)
        self.assertIn("settlement", page)
        self.assertNotIn("Revenue", page)
        self.assertIn("Workload monitor", page)
        result = investigate(root)
        history = [e["data"] for e in result["evidence"] if e["source"] == "past_incidents.json"]
        self.assertEqual([r["status"] for r in history], ["SUCCESS"] * 3)

    def test_blind_renamed_topology_and_wrong_hint(self):
        root = self.batch()
        for path in root.iterdir():
            raw = path.read_text().replace("ledger", "sensor").replace("reconciler", "calibrator")
            path.write_text(raw.replace("settlement", "forecast"))
        path = root/"observations.json"
        obs = json.loads(path.read_text())[0]
        path.write_text(json.dumps([dict(obs, domain="cloud", private_detail="hidden_value")]))
        result = investigate(root)
        self.assertEqual(result["diagnosis"]["domain"], PLAYBOOKS["access"]["domain"])
        self.assertEqual(result["diagnosis"]["first_affected_component"], "calibrator")
        self.assertNotIn("hidden_value", json.dumps(result))

    def test_improved_response_time_is_not_a_failure_explanation(self):
        root = self.batch(scenario="api_timeout")
        path = root/"observations.json"
        obs = json.loads(path.read_text())[0]
        obs["reading"]["response_ms"] = 10
        path.write_text(json.dumps([obs]))
        self.assertIsNone(investigate(root)["diagnosis"]["first_affected_component"])

    def test_filtered_graph_context_and_safe_trace(self):
        from agent.llm_graph import context
        root = self.batch(scenario="python_exception")
        store = EvidenceStore(root)
        for kind in ("alerts", "config", "run"):
            store.read(kind)
        selected = select_alerts(store, None)
        tools = InvestigationTools(store, selected)
        tools.dispatch({"tool": "get_diagnostics", "service": "settlement"})
        _, ids = context(store, selected, visible_rows=tools.visible.values())
        self.assertFalse(any(i.startswith("E-logs") for i in ids))
        rows = tools.dispatch({"tool": "get_diagnostics", "service": "reconciler"})
        frames = next(r["data"]["frames"] for r in rows if "frames" in r["data"])
        self.assertEqual(set(frames[0]), {"depth", "line"})
        self.assertGreater(frames[0]["line"], 0)

    def test_live_cli(self):
        import io
        import main
        from contextlib import redirect_stdout
        from unittest.mock import patch

        args = ["main.py", "live", "--domain", "healthcare", "--scenario", "column_renamed",
                "--cycles", "3", "--interval", "0.001"]
        out = io.StringIO()
        with patch.object(main, "ROOT", self.session), patch("sys.argv", args), redirect_stdout(out):
            main.main()
        self.assertIn("clinical_summary did not refresh", out.getvalue())
        self.assertIn("Batch 3: SUCCESS | alerts: 0", out.getvalue())
