"""Offline tests only. The scripted model never contacts Ollama."""
import json
import unittest
from copy import deepcopy

from .contract import validate, proposed
from .run import trajectory, schema


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.payload = {"retrieved_evidence": [{"id": "E-1"}],
                        "candidate_hypotheses": [{"id": "H1"}, {"id": "H2"}]}
        self.output = dict(assessments=[
            dict(id="H1", status="supported", evidence_ids=["E-1"]),
            dict(id="H2", status="open", evidence_ids=[])],
            selected_hypothesis="H1", root_cause="Unverified prose",
            decision="real_incident", failure_domain="access", first_affected_component=None,
            causal_chain=[dict(claim="Unverified claim", evidence_ids=["E-1"])],
            missing_evidence=[], requests=[])

    def check(self):
        return validate(json.dumps(self.output), "revision", self.payload)

    def test_shape_is_not_semantic_proof(self):
        self.assertTrue(self.check()["accepted"])
        self.output["causal_chain"][0]["claim"] = "A fabricated observation"
        self.assertTrue(self.check()["accepted"])

    def test_invalid_json_and_duplicate_fields(self):
        for text in ('{', '{"id":1,"id":2}', 'NaN'):
            self.assertFalse(validate(text, "initial", self.payload)["json"])
        self.assertFalse(validate("[]", "initial", self.payload)["shape"])

    def test_stricter_enums(self):
        original = schema("revision")
        for field in ("decision", "failure_domain"):
            before = self.output[field]
            self.output[field] = "fabricated"
            self.assertTrue(self.check()["shape"])
            self.assertFalse(self.check()["enums"])
            self.output[field] = before
        self.output["assessments"][0]["status"] = "real_incident"
        self.assertFalse(self.check()["enums"])
        self.assertEqual(original, schema("revision"))
        self.assertNotEqual(original, proposed("revision", self.payload))

    def test_selection(self):
        for choice in ("H1 or H2", "null", "H3", "E-1", "H2"):
            self.output["selected_hypothesis"] = choice
            self.assertFalse(self.check()["accepted"])
        self.output["selected_hypothesis"] = "H1"
        self.output["assessments"][1].update(status="supported", evidence_ids=["E-1"])
        self.assertIn("selection_not_uniquely_supported", self.check()["issues"])
        self.output["selected_hypothesis"] = None
        self.assertTrue(self.check()["accepted"])

    def test_no_reference_repairs(self):
        for section in ("assessments", "causal_chain"):
            for refs in (["E-1", "E-999"], [], ["E-1", "E-1"]):
                self.output[section][0]["evidence_ids"] = refs
                snapshot = deepcopy(self.output)
                self.assertFalse(self.check()["accepted"])
                self.assertEqual(self.output, snapshot)
            self.output[section][0]["evidence_ids"] = ["E-1"]

    def test_missing_duplicate_and_unknown_ids(self):
        self.output["assessments"].pop()
        self.assertIn("assessment_coverage", self.check()["issues"])
        self.output["assessments"] *= 2
        self.assertIn("duplicate_id", self.check()["issues"])
        self.output["assessments"][0]["id"] = "E-1"
        self.assertFalse(self.check()["bound"])

    def test_initial_hypotheses(self):
        h = dict(id="H1", statement="Possible issue", evidence_ids=[])
        other = dict(h, id="H2")
        for item in (h, dict(other, id="H5"), dict(other, statement=" "),
                     dict(other, evidence_ids=["E-2"])):
            raw = json.dumps(dict(hypotheses=[h, item], requests=[]))
            self.assertFalse(validate(raw, "initial", self.payload)["accepted"])
        raw = json.dumps(dict(hypotheses=[h, other], requests=[]))
        self.assertTrue(validate(raw, "initial", self.payload)["accepted"])

    def test_own_trajectory_and_new_candidate(self):
        batches = [[["alert", "early"]], [["log", "later"]]]
        counter = iter(["first", "changed"])

        def invoke(model, task, version, versions):
            if task[1] == "revision":
                obj = self.output
            else:
                obj = dict(hypotheses=[dict(id="H1", statement=next(counter), evidence_ids=[]),
                                       dict(id="H2", statement="other", evidence_ids=[])],
                           requests=[{"tool": "get_metrics"}])
            return dict(raw=json.dumps(obj), error=None)

        rows = list(trajectory("test", batches, "v2", invoke))
        self.assertEqual(len(rows), 4)
        data = [r["payload"] for r in rows]
        self.assertEqual(data[0]["candidate_hypotheses"], [])
        self.assertNotIn("later", json.dumps(data[0]))
        self.assertIn("later", json.dumps(data[1]))
        self.assertEqual(data[1]["candidate_hypotheses"][0]["hypothesis"], "first")
        self.assertEqual(data[2]["previous_assessments"], self.output["assessments"])
        self.assertEqual(data[3]["candidate_hypotheses"][0]["hypothesis"], "changed")
        self.assertIn("get_metrics", rows[0]["raw"])
