"""An evidence request is not itself new evidence."""
import json
import tempfile
import unittest
from pathlib import Path

from agent.evidence import FILES
from agent.llm_graph import complete_items, investigate_llm
from agent.stream import convert
from test_llm_graph import HAS_AI, ScriptedModel


@unittest.skipUnless(HAS_AI, "requires graph")
class AbstentionTests(unittest.TestCase):
    def investigate(self, *, changes=False, decision="insufficient_evidence"):
        batch = "nightly"
        snapshot = dict(batch_id=batch, timestamp="2026-06-04T04:15:00Z",
                        steps=[dict(component="meter", status="UNKNOWN"),
                               dict(component="totals", status="SKIPPED", upstream=["meter"])],
                        signal=dict(component="totals", metric="updates", rule="min",
                                    observed=0, expected=2))
        if changes:
            snapshot["changes"] = [dict(component="meter", event="configuration_update",
                                        timestamp="2026-06-04T04:14:00Z")]

        def respond(prompt, payload):
            panel = payload["candidate_hypotheses"]
            if not panel:
                return dict(hypotheses=[dict(id="H1", statement="Meter unavailable", evidence_ids=[]),
                                        dict(id="H2", statement="Input delayed", evidence_ids=[])],
                            requests=[])
            return dict(assessments=[dict(id=h["id"], status="open", reason="Unconfirmed",
                                          evidence_ids=payload["execution_records"]) for h in panel],
                        selected_hypothesis=None, root_cause="", decision=decision,
                        failure_domain="unknown", first_affected_component=None, causal_chain=[],
                        missing_evidence=["Completion record"], requests=[dict(tool="get_execution_history")])

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            for kind, data in convert(snapshot).items():
                (root/FILES[kind]).write_text(json.dumps(data))
            model = ScriptedModel(respond)
            report = investigate_llm(root, "test", llm=model)
            return report, model.inputs

    def test_no_retry_on_unchanged_evidence(self):
        result, calls = self.investigate()
        self.assertEqual(len(calls), 2)
        self.assertTrue(any(e.get("tool") == "get_execution_history" for e in result["trace"]))
        self.assertEqual(result["model_classification"], "insufficient_evidence")
        self.assertIsNone(result["diagnosis"]["primary_root_cause"])

    def test_retry_with_new_records(self):
        _, calls = self.investigate(changes=True)
        self.assertEqual(len(calls), 4)
        self.assertTrue(any(e["source"] == "changes.json" for e in calls[2]["retrieved_evidence"]))

    def test_disagreement_stays_visible(self):
        result, calls = self.investigate(decision="real_incident")
        self.assertEqual(len(calls), 4)
        self.assertEqual(result["decision"], "insufficient_evidence")
        self.assertEqual(result["model_classification"], "real_incident")

    def test_stream_after_decision(self):
        text = '{"decision":"insufficient_evidence","assessments":[{"id":"H1"},{"id":'
        self.assertEqual(complete_items(text, "assessments"), [{"id":"H1"}])
