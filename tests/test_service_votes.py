"""Model voting cannot replace corroboration or repair an invalid selection."""
import json
import tempfile
import unittest
from pathlib import Path

import showcase
from agent.llm_graph import investigate_llm
from test_llm_graph import HAS_AI, ScriptedModel


@unittest.skipUnless(HAS_AI, "requires graph")
class ServiceChecks(unittest.TestCase):
    def trial(self, case, mutate=None, votes=("supported", "weakened"), **extra):
        def answer(prompt, payload):
            proposals = [dict(id="H1", test="check_0"), dict(id="H2", test="healthy")]
            if "Generate" in prompt:
                return dict(hypotheses=proposals, requests=[])
            return dict(assessments=[dict(h, vote=v, reason="Check execution")
                                     for h, v in zip(proposals, votes)],
                        platform_state="technical_failure",
                        first_affected_component=showcase.PROBES[case][0],
                        requests=[], missing_evidence=[], **extra)

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp).resolve()/"sample"
            showcase.make_case(path, case)
            if mutate:
                log = path/"logs.jsonl"
                event = json.loads(log.read_text())
                event.update(mutate)
                log.write_text(json.dumps(event)+"\n")
            return investigate_llm(path, "scripted", llm=ScriptedModel(answer))["diagnosis"]

    def test_service_corroboration(self):
        for case in showcase.PROBES:
            with self.subTest(case=case):
                d = self.trial(case)
                self.assertEqual(d["first_affected_component"], showcase.PROBES[case][0])
                self.assertGreaterEqual(d["confidence_score"], 70)
                self.assertEqual(len(d["causal_chain"]), 2)

    def test_reject_unmatched_records(self):
        for changed in (dict(error_type="TIMEOUT"), dict(measured=999), dict(limit_value=9),
                        dict(timestamp="2026-11-08T03:14:15Z"), dict(batch_id="other")):
            with self.subTest(changed=changed):
                self.assertIsNone(self.trial("catalog", changed)["primary_root_cause"])

    def test_no_silent_selection_repair(self):
        for opts in (dict(votes=("supported","supported")), dict(selected_hypothesis="H2"),
                     dict(votes=("open","weakened")), dict(votes=("supported",))):
            self.assertIsNone(self.trial("catalog", **opts)["primary_root_cause"])

    def test_contract_observations(self):
        from agent.comparisons import contract_ballot
        from agent.llm_graph import complete_items
        inputs = dict(execution=dict(status="FAILED"), columns=dict(expected_only=["sensor_id"]))
        raw = dict(execution_status="FAILED", missing_required_field="sensor_id",
                   assessments=[dict(id="H1", vote="supported")])
        self.assertEqual(contract_ballot(raw, inputs)["platform_state"], "technical_failure")
        self.assertEqual(complete_items(json.dumps(raw), "assessments"), raw["assessments"])
        for change in (dict(execution_status="SUCCESS"), dict(missing_required_field="invented"),
                       dict(missing_required_field=None), dict(platform_state="technical_failure")):
            self.assertIsNone(contract_ballot(dict(raw, **change), inputs))

    def test_numeric_countercheck_does_not_invent_support(self):
        from main import run_batch, start_session

        def answer(prompt, payload):
            panel = [dict(id="H1", test="columns"), dict(id="H2", test="source_decline")]
            if "Generate" in prompt:
                return dict(hypotheses=panel, requests=[])
            return dict(assessments=[dict(panel[0], vote="supported", reason="Field absent"),
                                     dict(panel[1], vote="open", reason="Uncertain")],
                        requests=[], missing_evidence=[], execution_status="FAILED",
                        missing_required_field="unit_price", platform_state="technical_failure",
                        first_affected_component="transformation")

        with tempfile.TemporaryDirectory() as tmp:
            session = start_session(Path(tmp).resolve())
            run_batch(session, 1, "normal")
            path = Path(run_batch(session, 2, "schema")["run"])
            for lowered in (False, True):
                if lowered:
                    file = path/"source_manifest.json"
                    values = json.loads(file.read_text())
                    values["source_revenue"] = 1
                    file.write_text(json.dumps(values))
                report = investigate_llm(path, "scripted", llm=ScriptedModel(answer))
                self.assertEqual(bool(report["diagnosis"]["primary_root_cause"]), not lowered)
                self.assertEqual(any(e["event"]=="counterevidence_checked"
                                     for e in report["trace"]), not lowered)
