import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import redirect_stdout, redirect_stderr

from agent.stream import consume
from agent.workflow import investigate
from main import run_batch, start_session
from simulator.incidents import PROBES

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "telemetry.jsonl"


class StreamTests(unittest.TestCase):
    def replay(self, raw, rejected=0):
        reports = []
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            count = consume(io.BytesIO(raw), lambda path: reports.append(investigate(path)))
        self.assertEqual(count, rejected)
        return reports

    def test_mixed_stream(self):
        news, sport = self.replay(b"{}\n" + EXAMPLE.read_bytes(), 1)
        self.assertEqual(news["diagnosis"]["first_affected_component"], "wire")
        self.assertEqual(sport["diagnosis"]["first_affected_component"], "scoring")
        self.assertNotIn("homepage", json.dumps(sport))

    def test_threshold_and_missing_proof(self):
        item = json.loads(EXAMPLE.read_bytes().splitlines()[0])
        item["logs"] = []
        report, = self.replay(json.dumps(item).encode())
        self.assertIsNone(report["diagnosis"]["first_affected_component"])
        item["signal"]["observed"] = 60
        self.assertFalse(self.replay(json.dumps(item).encode()))
        item["observations"][0]["batch_id"] = "other"
        self.replay(json.dumps(item).encode(), 1)

    def test_relabelled_probes(self):
        with TemporaryDirectory() as temp:
            session = start_session(temp)
            for i, probe in enumerate(PROBES, 1):
                with self.subTest(probe=probe):
                    path = Path(run_batch(session, i, probe)["run"])
                    original = investigate(path)["diagnosis"]
                    run = json.loads((path/"run.json").read_text())
                    names = {s["component"]: f"node_{i}_{j}" for j,s in enumerate(run["steps"])}
                    steps = run["steps"]
                    for j, step in enumerate(steps):
                        step["component"] = names[step["component"]]
                        if j:
                            step["upstream"] = [steps[j-1]["component"]]
                    obs = json.loads((path/"observations.json").read_text())
                    logs = [json.loads(line) for line in (path/"logs.jsonl").read_text().splitlines()]
                    for row in obs + logs:
                        row["component"] = names[row["component"]]
                    item = dict(batch_id=run["batch_id"], timestamp=run["ended_at"], steps=steps,
                                signal=dict(component=steps[-1]["component"], metric=f"custom_{i}",
                                            rule="equals", expected=1, observed=0),
                                observations=obs, logs=logs)
                    result, = self.replay(json.dumps(item).encode())
                    self.assertEqual(result["diagnosis"]["domain"], original["domain"])
                    self.assertEqual(result["diagnosis"]["first_affected_component"],
                                     names[original["first_affected_component"]])
