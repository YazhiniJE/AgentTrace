"""Offline checks for paired trials and held-out fixtures."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent import llm_graph
from benchmarks import run
from .run import ORIGINAL, VERSIONS, trial
from .report import check_reference, score


class Stage3Tests(unittest.TestCase):
    def test_frozen_baseline(self):
        fixture = run.ROOT / "fixtures/stage2.sha256.json"
        expected = json.loads(fixture.read_text(encoding="utf8"))
        prompts = (ORIGINAL["initial"] + ORIGINAL["revision"]).encode()
        tasks = json.dumps(list(run.inputs()), sort_keys=True).encode()
        self.assertEqual(hashlib.sha256(prompts).hexdigest(), expected["prompt_sha256"])
        self.assertEqual(hashlib.sha256(tasks).hexdigest(), expected["inputs_sha256"])
        self.assertEqual(run.PROMPTS, ORIGINAL)

    def test_prompt_binding_and_restore_even_on_exception(self):
        old = llm_graph.DIAGNOSIS_PROMPT, llm_graph.VERIFIER_PROMPT, run.PROMPTS

        def fake(model, key, phase, payload):
            self.assertEqual(run.PROMPTS, VERSIONS["candidate"])
            self.assertEqual(llm_graph.DIAGNOSIS_PROMPT, run.PROMPTS["initial"])
            self.assertEqual(llm_graph.VERIFIER_PROMPT, run.PROMPTS["revision"])
            raise RuntimeError("offline")

        with patch.object(run, "run_one", fake):
            with self.assertRaisesRegex(RuntimeError, "offline"):
                trial(run.MODELS[0], next(run.inputs()), "candidate")
        self.assertEqual(old, (llm_graph.DIAGNOSIS_PROMPT, llm_graph.VERIFIER_PROMPT, run.PROMPTS))

    def test_independent_fixture_and_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            path = out / "cases.json"
            path.write_text(json.dumps({"blind": {"initial": [["s", "first"]],
                "additional": [["s", "later"]], "panel": ["one", "two"],
                "answer": "FORBIDDEN_LABEL"}}))
            tasks = list(run.inputs(path))
            self.assertNotIn("FORBIDDEN_LABEL", json.dumps(tasks))
            self.assertNotIn("later", json.dumps(tasks[0]))
            self.assertIn("later", json.dumps(tasks[1]))
            key = {"blind": {"statuses": {"H1": "open", "H2": "open"},
                              "selected": None, "anchors": {}, "decision": "insufficient_evidence"}}
            check_reference(tasks, key)
            (out / "inputs.json").write_text(json.dumps(tasks))
            (out / "prompts.json").write_text(json.dumps(VERSIONS))
            (out / "responses.jsonl").write_text("")
            with self.assertRaisesRegex(ValueError, "Missing"):
                score(out, key)
            key["blind"]["selected"] = "H1"
            with self.assertRaisesRegex(ValueError, "uniquely"):
                check_reference(tasks, key)
