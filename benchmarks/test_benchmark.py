"""Offline benchmark checks. No Ollama calls."""
import hashlib
import json
import unittest
from unittest.mock import patch

from .report import grade
from .run import MODELS, PROMPTS, ROOT, inputs, local_format, run_one, sanitize


class BenchmarkTests(unittest.TestCase):
    def test_targeted_live_selection(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from . import verification_live as live

        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "run"
            args = ["verification_live", str(out), "--cases", "demand", "schema", "demand"]
            with patch("sys.argv", args), patch.object(live, "fresh_cases") as fresh, patch.object(
                    live, "investigate", side_effect=live.ModelFailure("offline")) as run:
                live.main()
                self.assertEqual([c.args[0] for c in run.call_args_list], ["demand", "schema"])
                fresh.assert_not_called()
                with self.assertRaises(FileExistsError):
                    live.main()

    def test_staged_inputs(self):
        tasks = list(inputs())
        self.assertEqual(len(tasks), 8)
        for initial, revision in zip(tasks[::2], tasks[1::2]):
            self.assertEqual(initial[0], revision[0])
            self.assertEqual(initial[2]["candidate_hypotheses"], [])
            self.assertTrue(revision[2]["candidate_hypotheses"])
            early = initial[2]["retrieved_evidence"]
            late = revision[2]["retrieved_evidence"]
            self.assertEqual(early, late[:len(early)])
            self.assertGreater(len(late), len(early))
            self.assertFalse({"decision", "selected", "expectation", "statuses"} & revision[2].keys())

    def test_equal_inputs_across_clients(self):
        with patch("benchmarks.run.ModelClient") as client:
            rows = [run_one(model, *next(inputs())) for model in MODELS]
            self.assertEqual(rows[0]["input_hash"], rows[1]["input_hash"])
            self.assertEqual(client.return_value.call.call_args_list[0],
                             client.return_value.call.call_args_list[1])

    def test_preserve_long_response_and_redact(self):
        text = "x" * 2500 + " password=FAKE_PRIVATE user@example.org end"
        clean = sanitize(text)
        self.assertTrue(clean.startswith("x" * 2500))
        self.assertTrue(clean.endswith("end"))
        self.assertNotIn("FAKE_PRIVATE", clean)
        self.assertNotIn("example.org", clean)

    def test_offline_scoring(self):
        key, phase, payload = list(inputs())[5]
        truth = json.loads((ROOT / "reference.json").read_text())[key]
        material = [PROMPTS[phase], payload, local_format("verifier")]
        row = dict(phase=phase, model="test", error=None, raw="broken",
                   usage={"model_returned": ["test"], "inference": []},
                   input_hash=hashlib.sha256(json.dumps(material).encode()).hexdigest())
        self.assertFalse(grade(row, payload, truth)["valid_json"])
        row["raw"] = "{}"
        self.assertFalse(grade(row, payload, truth)["contract"])
        row["raw"] = json.dumps(dict(
            assessments=[dict(id="H1", status="open", evidence_ids=["E-999"])],
            selected_hypothesis="H1 or null", decision="insufficient_evidence",
            root_cause="", first_affected_component=None, failure_domain="unknown",
            causal_chain=[dict(claim="unsupported", evidence_ids=[])],
            missing_evidence=[], requests=[]))
        score = grade(row, payload, truth)
        self.assertTrue(score["contract"])
        self.assertFalse(score["abstention"])
        self.assertFalse(score["panel"])
        self.assertEqual(score["status_hits"], 1)
        self.assertEqual(score["valid_refs"], 0)
        self.assertEqual(score["citation_gaps"], 1)
        row["input_hash"] = "changed"
        with self.assertRaises(ValueError):
            grade(row, payload, truth)
