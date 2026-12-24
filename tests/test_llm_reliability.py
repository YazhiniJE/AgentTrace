"""Offline LLM boundary tests. All inference is simulated."""
import argparse
import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock, patch

from test_llm_graph import HAS_AI
from agent.llm_graph import DIAGNOSIS_PROMPT, ModelClient, ModelFailure, context


@unittest.skipUnless(HAS_AI, "Install requirements-ai.txt")
class ReliabilityTests(unittest.TestCase):
    def test_sanitized_diagnostics(self):
        import httpx
        import openai
        secret = "PRIVATE_EVIDENCE"
        request = httpx.Request("POST", "http://localhost")
        for error, category in [
            (openai.APITimeoutError(request=request), "timeout"),
            (openai.APIConnectionError(request=request, message=secret), "connection"),
            (openai.APIStatusError(secret, response=httpx.Response(503, request=request),
                                   body=None), "api_error: HTTP 503"),
            (openai.BadRequestError(secret, response=httpx.Response(400, request=request),
                                    body={"code": "context_length_exceeded"}), "context_limit"),
            (SimpleNamespace(content=secret), "invalid_json"),
            (SimpleNamespace(content=json.dumps([secret])), "invalid_response"),
            (SimpleNamespace(content="{}"), "invalid_response"),
            (SimpleNamespace(content="", response_metadata={"finish_reason": "length"}), "token_limit"),
        ]:
            with self.subTest(category=category):
                model = Mock()
                if isinstance(error, Exception):
                    model.invoke.side_effect = error
                else:
                    model.invoke.return_value = error
                client = ModelClient("local", "test", llm=model)
                with self.assertRaisesRegex(ModelFailure, category) as caught:
                    client.call(DIAGNOSIS_PROMPT, {"private": secret})
                self.assertNotIn(secret, str(caught.exception) + json.dumps(client.usage()))
                self.assertEqual(client.calls, 1)

    def test_never_drop_evidence_at_character_cap(self):
        store = Mock()
        store.all.return_value = [{"id": "x", "source": "logs.jsonl", "record": 1,
                                   "data": "a" * 45001}]
        with self.assertRaisesRegex(ModelFailure, "context_limit"):
            context(store, [])

    def test_active_window_and_deadline(self):
        import httpx
        client = ModelClient("local", "test", seconds=60, request_timeout=120)
        self.addCleanup(client.close)
        client.llm = AsyncMock()
        client.llm.ainvoke.return_value = SimpleNamespace(
            content='{"hypotheses":[]}', usage_metadata={"input_tokens": 4000, "output_tokens": 96})
        client.http_async.get = AsyncMock(return_value=httpx.Response(
            200, request=httpx.Request("GET", "http://localhost"),
            json={"models": [{"name": "test", "context_length": 4096}]}))
        with self.assertRaisesRegex(ModelFailure, "context_limit"):
            client.call(DIAGNOSIS_PROMPT, {})
        timeout = client.llm.ainvoke.call_args.kwargs["timeout"]
        self.assertGreater(timeout, 30)
        self.assertLessEqual(timeout, 60)

        self._expire_scope(client, seconds=60, request_timeout=120, expected="deadline")
        self.assertEqual(client.calls, 2)

    def _expire_scope(self, client, seconds, request_timeout, expected):
        # Exercise real task cancellation on the next event-loop iteration.
        # Freeze only the client clock so it still shows unspent time.
        async def slow(*args, **kwargs):
            await asyncio.sleep(2)

        client.llm.ainvoke.side_effect = slow
        client.request_timeout = request_timeout
        client.deadline = 100 + seconds
        real_timeout = asyncio.timeout
        with patch("agent.llm_graph.time") as clock, patch(
                "agent.llm_graph.asyncio.timeout", side_effect=lambda delay: real_timeout(0)) as timer:
            clock.monotonic.return_value = 100
            with self.assertRaisesRegex(ModelFailure, expected + ":"):
                client.call(DIAGNOSIS_PROMPT, {})
            timer.assert_called_once_with(min(seconds, request_timeout))
            self.assertEqual(client.errors[-1], expected)
            if expected == "deadline":
                self.assertLessEqual(client.remaining(), 0)
                calls = client.calls
                with self.assertRaisesRegex(ModelFailure, "deadline"):
                    client.call(DIAGNOSIS_PROMPT, {})
                self.assertEqual(client.calls, calls)
            else:
                self.assertEqual(client.remaining(), seconds)

    def test_request_timer_preserves_investigation(self):
        client = ModelClient("local", "test")
        self.addCleanup(client.close)
        client.llm = AsyncMock()
        self._expire_scope(client, seconds=60, request_timeout=10, expected="timeout")

    def test_equal_budgets_latch_deadline(self):
        client = ModelClient("local", "test")
        self.addCleanup(client.close)
        client.llm = AsyncMock()
        self._expire_scope(client, seconds=10, request_timeout=10, expected="deadline")

    def test_provider_timeout_does_not_latch_deadline(self):
        client = ModelClient("local", "test", seconds=60, request_timeout=120)
        self.addCleanup(client.close)
        client.llm = AsyncMock()
        client.llm.ainvoke.side_effect = TimeoutError("private detail")
        end = client.deadline
        with self.assertRaisesRegex(ModelFailure, "timeout:"):
            client.call(DIAGNOSIS_PROMPT, {})
        self.assertEqual(client.deadline, end)
        self.assertEqual(client.errors, ["timeout"])

    def test_expired_during_setup_never_sends_request(self):
        client = ModelClient("local", "test")
        self.addCleanup(client.close)
        client.llm = AsyncMock()
        client.deadline = 101
        with patch("agent.llm_graph.time") as clock:
            clock.monotonic.side_effect = [100, 100, 101, 101, 101, 101]
            with self.assertRaisesRegex(ModelFailure, "deadline:"):
                client.call(DIAGNOSIS_PROMPT, {})
        client.llm.ainvoke.assert_not_awaited()

    def test_cli_budgets(self):
        from agent.cli import add_model_flags, run_investigation
        parser = argparse.ArgumentParser(exit_on_error=False)
        add_model_flags(parser)
        for flag in ("--seconds", "--request-timeout"):
            with self.assertRaises(argparse.ArgumentError):
                parser.parse_args([flag, "nan"])
        with patch("agent.llm_graph.investigate_llm") as graph:
            args = parser.parse_args(["--agent", "langgraph", "--model", "test",
                                      "--seconds", "75", "--request-timeout", "45"])
            run_investigation(None, args)
            self.assertEqual(graph.call_args.kwargs["seconds"], 75)
            self.assertEqual(graph.call_args.kwargs["request_timeout"], 45)
            self.assertFalse(graph.call_args.kwargs["allow_fallback"])
        with patch("agent.cli.investigate") as baseline:
            run_investigation(None, parser.parse_args([]))
            self.assertEqual(baseline.call_args.args[-1], 60)

    def test_finite_budgets(self):
        for value in (0, -1, 901, float("nan"), float("inf")):
            for key in ("seconds", "request_timeout"):
                with self.assertRaises(ModelFailure):
                    ModelClient("local", "test", llm=Mock(), **{key: value})
