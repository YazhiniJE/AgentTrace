"""Offline checks. No real inference or network access."""
import json
import unittest
from copy import deepcopy
from benchmarks.stage4.contract import validate
from benchmarks.stage4.run import ROOT, parse, trajectory
from .method import independent, reconcile
from .run import branch, read


def fixture(n):
    return {"retrieved_evidence": [{"id": "E-1"}, {"id": "E-2"}],
            "selected_signals": ["E-1"], "allowed_tools": [],
            "candidate_hypotheses": [
                dict(id=f"H{i}", hypothesis=f"prior {i}", status="open", evidence_ids=[])
                for i in range(1, n+1)],
            "previous_assessments": [
                dict(id=f"H{i}", status="open", evidence_ids=[]) for i in range(1, n+1)]}


def proposal(statement="Observed: independent mechanism", refs=("E-2",)):
    return dict(id="H1", statement=statement, evidence_ids=list(refs))


class ReplacementTests(unittest.TestCase):
    def test_hide_prior_without_losing_evidence(self):
        payload = fixture(4)
        snapshot = deepcopy(payload)
        out = independent(payload)
        self.assertEqual(out["retrieved_evidence"], payload["retrieved_evidence"])
        self.assertFalse(out["candidate_hypotheses"] or out["previous_assessments"])
        self.assertEqual(payload, snapshot)

    def test_preserve_supported_and_open(self):
        payload = fixture(3)
        payload["previous_assessments"][0].update(status="supported", evidence_ids=["E-1"])
        panel, log = reconcile(payload, {"E-1"}, [proposal()])
        self.assertEqual(panel[:3], payload["candidate_hypotheses"])
        self.assertEqual(panel[-1]["id"], "H4")
        self.assertEqual(panel[-1]["status"], "open")
        self.assertEqual(log[0]["proposal"], "H1")

    def test_no_forced_novelty(self):
        p = fixture(2)
        for h in [proposal("Possible: speculation"), proposal(refs=("E-1",)),
                  proposal("Observed: prior 1"), proposal(refs=())]:
            self.assertEqual(reconcile(p, {"E-1"}, [h])[0], p["candidate_hypotheses"])
        p["previous_assessments"][0].update(status="supported", evidence_ids=["E-2"])
        self.assertEqual(reconcile(p, {"E-1"}, [proposal()])[0], p["candidate_hypotheses"])

    def test_full_panel_requires_weakened_with_new_reference(self):
        p = fixture(4)
        a = p["previous_assessments"][1]
        for status, refs in [("open", ["E-2"]), ("weakened", ["E-1"]), ("supported", ["E-2"])]:
            a.update(status=status, evidence_ids=refs)
            self.assertEqual(reconcile(p, {"E-1"}, [proposal()])[0], p["candidate_hypotheses"])
        a.update(status="weakened", evidence_ids=["E-2"])
        panel, log = reconcile(p, {"E-1"}, [proposal()])
        self.assertEqual(len(set(h["id"] for h in panel)), 4)
        self.assertEqual(log[0]["displaced"], p["candidate_hypotheses"][1])
        self.assertEqual(panel[-1]["id"], "H2")

    def test_two_calls_only_and_reject_fabrication(self):
        # Build the same four-step interface from synthetic observations.
        # Only the shared prefix is consumed by the experimental branch.
        def scripted(model, task, version, pairs):
            obj = read(ROOT.parent / "fixtures/stage4-prefix.json")[task[1]]
            return dict(model=model, case=task[0], phase=task[1], version=version,
                        raw=json.dumps(obj), error=None, redacted=False)

        batches = read(ROOT / "cases.json")["P"]
        base = list(trajectory("P", batches, "original", scripted))
        self.assertEqual(len(base), 4)
        snapshot = deepcopy(base)
        for refs, expected in [(["E-5"], 2), (["E-999"], 1)]:
            calls = []

            def fake(model, task, version, pairs):
                calls.append(task)
                if task[1] == "revision":
                    return dict(raw="{}", error=None)
                items = [proposal(refs=refs), dict(proposal("Possible: other", ()), id="H2")]
                return dict(raw=json.dumps(dict(hypotheses=items, requests=[])), error=None)

            rows = list(branch(base, fake))
            self.assertEqual(len(rows), expected)
            self.assertEqual(len(calls), expected)
            self.assertEqual(calls[0][2]["candidate_hypotheses"], [])
            self.assertEqual(calls[0][2]["previous_assessments"], [])
            if expected == 2:
                panel = calls[1][2]["candidate_hypotheses"]
                self.assertEqual(panel[-1]["evidence_ids"], refs)
                self.assertEqual(panel[-1]["id"], "H4")
            self.assertEqual(parse(rows[0]["raw"])["hypotheses"][0]["evidence_ids"], refs)
            self.assertEqual(validate(rows[0]["raw"], "initial", calls[0][2])["accepted"], expected == 2)
            self.assertEqual(base, snapshot)
