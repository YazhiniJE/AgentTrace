"""Local dashboard API checks. No model server required for automated tests."""
import json
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import dashboard


class DashboardOllama(unittest.TestCase):
    def setUp(self):
        server = dashboard.ThreadingHTTPServer(("127.0.0.1", 0), dashboard.Handler)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_port}"

    def post(self, case, origin=None):
        headers = {"Origin": origin or self.base, "X-Demo-Run": "ollama"}
        with urlopen(Request(self.base+"/ollama/"+case, headers=headers, method="POST"), timeout=5) as r:
            return json.load(r)

    def test_case_and_origin_boundaries(self):
        with patch("dashboard.run_demo") as run:
            for case, origin, code in (("live", None, 404), ("../private", None, 404),
                                       ("memory", "https://example.org", 403)):
                with self.assertRaises(HTTPError) as error:
                    self.post(case, origin)
                self.assertEqual(error.exception.code, code)
            with dashboard.model_busy, self.assertRaises(HTTPError) as error:
                self.post("demand")
            self.assertEqual(error.exception.code, 409)
            run.assert_not_called()

    def test_progress_arrives_before_completion(self):
        release = threading.Event()
        data = dashboard.run_demo("memory")
        data["investigation"]["usage"].update(mode="langgraph_llm", model_calls=2)

        def delayed(case, *, ollama, progress):
            progress({"stage": "investigator", "round": 1})
            if not release.wait(timeout=5):
                raise RuntimeError("Client did not receive the streamed event")
            return data

        headers = {"Origin": self.base, "Accept": "application/x-ndjson", "X-Demo-Run": "ollama"}
        req = Request(self.base + "/ollama/memory", headers=headers, method="POST")
        with patch("dashboard.run_demo", side_effect=delayed), urlopen(req, timeout=6) as response:
            try:
                self.assertEqual(json.loads(response.readline())["stage"], "starting")
                self.assertEqual(json.loads(response.readline())["stage"], "investigator")
                self.assertTrue(dashboard.model_busy.locked())
            finally:
                release.set()
            self.assertEqual(json.loads(response.readline())["stage"], "complete")

        with patch("dashboard.run_demo", side_effect=ValueError("private output")), urlopen(req) as response:
            events = [json.loads(line) for line in response]
            self.assertEqual([event["stage"] for event in events], ["starting", "failed"])
            self.assertNotIn("private output", str(events))

    def test_model_result_and_no_silent_fallback(self):
        package = dashboard.run_demo("memory")["investigation"]
        usage = package["usage"]
        usage.update(mode="langgraph_llm", model_calls=2, model_requested=dashboard.OLLAMA_MODEL)
        with patch("agent.llm_graph.investigate_llm", return_value=package) as model:
            response = self.post("memory")
            self.assertEqual(response["calls"], 2)
            self.assertIn("sample-06", response["html"])
            self.assertIn("A task ran out of memory", response["html"])
            self.assertEqual(model.call_args.args[1], dashboard.OLLAMA_MODEL)
            self.assertEqual(model.call_args.kwargs["provider"], "local")
            self.assertFalse(model.call_args.kwargs["allow_fallback"])
            self.assertFalse(model.call_args.args[0].exists())
            usage["mode"] = "deterministic_fallback"
            with self.assertRaises(HTTPError) as error:
                self.post("memory")
            self.assertEqual(error.exception.code, 503)
            model.side_effect = RuntimeError("private model output")
            with self.assertRaises(HTTPError) as error:
                self.post("memory")
            self.assertNotIn(b"private model output", error.exception.read())
