import json
import tempfile
import unittest
from pathlib import Path

from agent.workflow import investigate
from agent.llm_graph import assess, investigate_llm
from agent.evidence import EvidenceStore
from main import start_session, run_batch
from test_llm_graph import HAS_AI, ScriptedModel, schema_response


class RepairTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        session = start_session(tmp.name)
        run_batch(session, 1, "normal")
        self.bundle = Path(run_batch(session, 2, "schema")["run"])

    def test_d1(self):
        store = EvidenceStore(self.bundle)
        for key in ("config", "run", "metrics"):
            store.read(key)
        ids = store.refs("config", "run", "metrics")
        candidates = [dict(id=i, hypothesis="Meteor hit") for i in "ab"]
        raw = dict(assessments=[dict(id=i, status=s, evidence_ids=ids)
                                for i,s in zip("ab", ("supported", "weakened"))],
                   selected_hypothesis="a", root_cause="Meteor destroyed London",
                   decision="real_incident", failure_domain="schema",
                   first_affected_component="sales_report",
                   causal_chain=[dict(claim="Meteor hit", evidence_ids=ids)]*2)
        tools = type("Tools", (), {"components":{"sales_report"}})
        self.assertLess(assess(raw, candidates, set(ids), store, tools)["score"], 70)

    def test_d4_duplicate(self):
        source = self.bundle/"source.csv"
        source.write_text(source.read_text().rstrip()+"\n"+source.read_text().splitlines()[1]+"\n")
        report = investigate(self.bundle)
        self.assertEqual(report["diagnosis"]["confidence"], "low")
        self.assertTrue(report["diagnosis"]["missing_evidence"])
        self.assertIsNone(report["diagnosis"]["primary_root_cause"])
        alternatives = report["diagnosis"]["competing_explanations"]
        self.assertEqual(len(alternatives), 2)
        self.assertTrue(all(item["justification"] and item["evidence_ids"] for item in alternatives))

    @unittest.skipUnless(HAS_AI, "requires graph")
    def test_real_ids_do_not_prove_claims(self):
        for attack in ("root", "step", "duplicate", "selection", "coverage", "citation", "candidate"):
            def answer(prompt, payload):
                raw = schema_response(prompt, payload)
                if "assessments" not in raw:
                    if attack == "candidate":
                        raw["hypotheses"][0]["statement"] = "Malware deleted the required field"
                    return raw
                chain = raw["causal_chain"]
                if attack == "root":
                    raw["root_cause"] = "The delivered source contains required unit_price after a contract change."
                if attack == "step":
                    chain[1]["claim"] = "Transformation succeeded and warehouse failed"
                if attack == "duplicate":
                    chain.append(chain[0])
                if attack == "selection":
                    raw["selected_hypothesis"] = "H3"
                if attack == "coverage":
                    raw["assessments"].append(raw["assessments"][0])
                if attack == "citation":
                    chain[0]["evidence_ids"] = chain[-1]["evidence_ids"]
                return raw
            with self.subTest(attack=attack):
                d = investigate_llm(self.bundle, "mock", llm=ScriptedModel(answer))["diagnosis"]
                self.assertLess(d["confidence_score"], 70)
                self.assertIsNone(d["primary_root_cause"])
                self.assertFalse(d["evidence_ids"])

    def test_concurrent_and_cascade(self):
        import showcase
        bundle = self.bundle.parent/"novel"
        showcase.make_case(bundle, "concurrent")
        for path in bundle.iterdir():
            path.write_text(path.read_text().replace("archive", "heliostat_719").replace("stacker", "orbiter_62"))
        report = investigate(bundle)
        d = report["diagnosis"]
        self.assertIsNone(d["primary_root_cause"])
        self.assertEqual({h["component"] for h in d["independent_faults"]}, {"heliostat_719", "orbiter_62"})
        records = {r["id"]:r["data"] for r in report["evidence"]}
        for h in d["independent_faults"]:
            self.assertTrue(any(records[e].get("comparison") and records[e]["component"] == h["component"]
                                for e in h["evidence_ids"]))
        self.assertFalse(d["contributing_factors"])
        cascade = investigate(self.bundle)["diagnosis"]
        self.assertEqual([c["component"] for c in cascade["cascading_failures"]], ["warehouse"])
        self.assertFalse(cascade["independent_faults"])

    def test_independent_false_alarm_and_incomplete(self):
        import showcase
        for case, expected in (("demand", "technical_false_alarm"), ("incomplete", "insufficient_evidence")):
            path = self.bundle.parent/case
            showcase.make_case(path, case)
            report = investigate(path)
            self.assertEqual(report["decision"], expected)
            if case == "incomplete":
                self.assertIsNone(report["diagnosis"]["primary_root_cause"])
            else:
                run = path/"run.json"
                data = json.loads(run.read_text())
                data["steps"][0]["status"] = "SKIPPED"
                run.write_text(json.dumps(data))
                self.assertNotEqual(investigate(path)["decision"], expected)

    def test_schema_conflicting_observation(self):
        path = self.bundle/"metrics.json"
        data = json.loads(path.read_text())
        data["actual_columns"] = ["unrelated"]
        path.write_text(json.dumps(data))
        report = investigate(self.bundle)
        self.assertIsNone(report["diagnosis"]["primary_root_cause"])
        self.assertIn("schema", {x["kind"] for x in report["conflicts"]})

    @unittest.skipUnless(HAS_AI, "requires graph")
    def test_independent_retry_and_rebinding(self):
        def answer(prompt, payload):
            raw = schema_response(prompt, payload)
            if "hypotheses" in raw:
                self.assertFalse(payload["candidate_hypotheses"])
                self.assertFalse(payload["previous_assessments"])
                if not any(r["source"] == "changes.json" for r in payload["retrieved_evidence"]):
                    raw["hypotheses"][0].update(statement="Pipeline lost records", evidence_ids=[])
                    raw["requests"] = []
                return raw
            if len(payload["candidate_hypotheses"]) == 2:
                raw.update(selected_hypothesis=None, requests=[{"tool":"get_recent_changes"}])
                raw["assessments"][0]["status"] = "open"
            else:
                raw["assessments"][0]["id"] = "H3"
                raw["assessments"].append(dict(id="H1", status="open", evidence_ids=[]))
                raw["selected_hypothesis"] = "H3"
            return raw
        result = investigate_llm(self.bundle, "mock", llm=ScriptedModel(answer))
        self.assertEqual(result["usage"]["model_calls"], 4)
        self.assertEqual(result["diagnosis"]["evidence_ids"], result["hypotheses"][2]["evidence_ids"])
        self.assertTrue(result["diagnosis"]["primary_root_cause"])
        self.assertTrue(any(e.get("admitted_as") == "H3" for e in result["trace"]))

    @unittest.skipUnless(HAS_AI, "requires graph")
    def test_typed_observation_is_tentative_across_domains(self):
        import showcase
        bundle = self.bundle.parent/"horizon"
        showcase.make_case(bundle, "region")
        for path in bundle.iterdir():
            path.write_text(path.read_text().replace("sky_tiles", "lattice_988"))
        def answer(prompt, payload):
            records = payload["retrieved_evidence"]
            obs = next(r for r in records if r["source"] == "observations.json")
            comp = obs["data"]["component"]
            c = obs["data"]["comparison"]
            label = f"{comp} {c['attribute']}={c['actual']} expected {c['expected']}"
            ids = [r["id"] for r in records]
            if "Generate" in prompt:
                return dict(hypotheses=[dict(id="H1",statement=label,evidence_ids=[obs["id"]]),
                                        dict(id="H2",statement="Missing source delivery",evidence_ids=[])],requests=[])
            return dict(assessments=[dict(id="H1",status="supported",evidence_ids=ids),
                                     dict(id="H2",status="open",evidence_ids=[])],
                        selected_hypothesis="H1", root_cause=label, first_affected_component=comp,
                        failure_domain="cloud", decision="real_incident", requests=[], missing_evidence=[],
                        causal_chain=[dict(claim=label,evidence_ids=[obs["id"]]),
                                      dict(claim=comp+" failed",evidence_ids=ids)])
        report = investigate_llm(bundle, "mock", llm=ScriptedModel(answer))
        d = report["diagnosis"]
        self.assertEqual(d["confidence"], "low")
        self.assertIn("lattice_988", d["tentative_cause"])
        self.assertIsNone(d["primary_root_cause"])

    @unittest.skipUnless(HAS_AI, "requires graph")
    def test_reordering_does_not_change_selection(self):
        def answer(prompt, payload):
            raw = schema_response(prompt, payload)
            raw.get("hypotheses", []).reverse()
            return raw
        report = investigate_llm(self.bundle, "mock", llm=ScriptedModel(answer))
        self.assertEqual(report["hypotheses"][0]["id"], "H2")
        self.assertEqual(report["diagnosis"]["evidence_ids"], report["hypotheses"][1]["evidence_ids"])
        self.assertEqual(report["diagnosis"]["confidence"], "high")

    @unittest.skipUnless(HAS_AI, "requires graph")
    def test_equivalent_claims_require_matching_component_and_column(self):
        for name, field, expected in (("Transformation","unit_price",True),
                                      ("Ingestion","unit_price",False),
                                      ("Transformation","quantity",False)):
            def answer(prompt, payload):
                raw = schema_response(prompt, payload)
                claim = f"{name} step failed due to missing column '{field}'."
                if "hypotheses" in raw:
                    raw["hypotheses"][0]["statement"] = claim
                else:
                    raw["root_cause"] = f"Required column {field} is absent from the input."
                    raw["causal_chain"][0]["claim"] = f"Input lacks required column {field}"
                    raw["causal_chain"][1]["claim"] = "The transformation step failed."
                return raw
            with self.subTest(name=name, field=field):
                result = investigate_llm(self.bundle, "mock", llm=ScriptedModel(answer))
                self.assertEqual(result["diagnosis"]["confidence_score"] >= 70, expected)

    @unittest.skipUnless(HAS_AI, "requires graph")
    def test_checked_reconciliation_and_wrong_binding(self):
        import showcase
        path = self.bundle.parent/"tally"
        showcase.make_case(path, "demand")
        for test in ("source_decline", "row_loss", "invented", "wrong_state"):
            def answer(prompt, payload):
                if "Generate" in prompt:
                    return dict(hypotheses=[dict(id="H1", test="source_decline"),
                                            dict(id="H2", test="row_loss")], requests=[])
                return dict(assessments=[dict(id="H1",test="source_decline" if test == "wrong_state" else test,status="supported",reason="Matched"),
                                         dict(id="H2",test="row_loss",status="weakened",reason="Equal counts")],
                            selected_hypothesis="H1", platform_state="technical_failure" if test == "wrong_state" else "healthy_and_reconciled",
                            first_affected_component="ledger", requests=[])
            with self.subTest(test=test):
                r = investigate_llm(path, "mock", llm=ScriptedModel(answer))
                d = r["diagnosis"]
                self.assertEqual(bool(d["primary_root_cause"]), test == "source_decline")
                if d["primary_root_cause"]:
                    self.assertGreaterEqual(d["confidence_score"], 70)
                    self.assertEqual(set(d["evidence_ids"]), {"E-manifest-001","E-source-001","E-run-001","E-metrics-001"})
                    self.assertEqual(r["usage"]["model_calls"], 2)

    @unittest.skipUnless(HAS_AI, "requires graph")
    def test_column_comparison_does_not_repair_model_errors(self):
        for attack in ("none", "replace_root", "extra_ids", "component", "decision", "duplicate", "open"):
            def answer(prompt, payload):
                if "Generate" in prompt:
                    return dict(hypotheses=[dict(id="H1",test="columns"),
                                            dict(id="H2",test="input_count")],requests=[])
                raw = dict(assessments=[dict(id="H1",test="columns",status="supported",reason="Field absent"),
                                        dict(id="H2",test="input_count",status="weakened",reason="Equal counts")],
                           selected_hypothesis="H1", decision="real_incident", first_affected_component="transformation",
                           missing_evidence=[], requests=[])
                if attack == "replace_root":
                    raw["root_cause"] = "An attacker destroyed the upstream file"
                if attack == "extra_ids":
                    raw["assessments"][0]["evidence_ids"] = ["E-fake"]
                if attack == "component":
                    raw["first_affected_component"] = "ingestion"
                if attack == "decision":
                    raw["decision"] = "technical_false_alarm"
                if attack == "duplicate":
                    raw["assessments"].append(raw["assessments"][1])
                if attack == "open":
                    raw["assessments"][1]["status"] = "open"
                return raw
            with self.subTest(attack=attack):
                r = investigate_llm(self.bundle, "mock", llm=ScriptedModel(answer))
                d = r["diagnosis"]
                self.assertEqual(bool(d["primary_root_cause"]), attack == "none")
                if attack == "none":
                    self.assertIn("unit_price", d["primary_root_cause"])
                    self.assertIn("E-source-001", d["evidence_ids"])
                    self.assertEqual(d["selected_hypothesis"], "H1")
                else:
                    self.assertLess(d["confidence_score"], 70)

    @unittest.skipUnless(HAS_AI, "requires graph")
    def test_value_comparison_paraphrase_and_counterfactual(self):
        import showcase
        path = self.bundle.parent/"flux"
        showcase.make_case(path, "demand")

        def answer(prompt, payload):
            ids = [r["id"] for r in payload["retrieved_evidence"]]
            if "Generate" in prompt:
                return dict(hypotheses=[
                    dict(id="H1", statement="Revenue fell at the source.", evidence_ids=ids),
                    dict(id="H2", statement="Ledger component failed to process all source records.", evidence_ids=ids)
                ], requests=[])
            return dict(assessments=[dict(id="H1",status="supported",evidence_ids=ids),
                                     dict(id="H2",status="weakened",evidence_ids=ids)],
                        root_cause="The source revenue decreased.", selected_hypothesis="H1",
                        decision="technical_false_alarm", failure_domain="quality", first_affected_component="ledger",
                        causal_chain=[dict(claim="Source revenue fell.",evidence_ids=ids),
                                      dict(claim="The refreshed report matches the source.",evidence_ids=ids)],
                        missing_evidence=[], requests=[])

        for value in (75, 74):
            metrics = path/"metrics.json"
            metrics.write_text(json.dumps(dict(json.loads(metrics.read_text()), report_revenue=value)))
            with self.subTest(output=value):
                result = investigate_llm(path, "mock", llm=ScriptedModel(answer))
                self.assertEqual(bool(result["diagnosis"]["primary_root_cause"]), value == 75)

    @unittest.skipUnless(HAS_AI, "requires graph")
    def test_failed_execution_with_cited_non_decline(self):
        def answer(prompt, payload):
            if "Generate" in prompt:
                return dict(hypotheses=[dict(id="H1", test="columns"),
                                        dict(id="H2", test="source_decline")], requests=[])
            return dict(assessments=[dict(id="H1",test="columns",status="supported",reason="Missing field"),
                                     dict(id="H2",test="source_decline",status="weakened",reason="No decline")],
                        selected_hypothesis="H1", platform_state="technical_failure",
                        first_affected_component="transformation", requests=[])
        r = investigate_llm(self.bundle, "mock", llm=ScriptedModel(answer))
        self.assertEqual(r["hypotheses"][1]["status"], "weakened")
        self.assertIn("unit_price", r["diagnosis"]["primary_root_cause"])
