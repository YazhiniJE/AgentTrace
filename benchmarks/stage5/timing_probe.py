"""Observe the Stage 1 deadline race. Model I/O is mocked, clocks are real."""
import argparse
import asyncio
from collections import Counter
import json
import platform
import time
from unittest.mock import AsyncMock

from agent.llm_graph import DIAGNOSIS_PROMPT, ModelClient, ModelFailure


async def slow(*args, **kwargs):
    await asyncio.sleep(2)


def probe(count):
    rows = []
    for _ in range(count):
        client = ModelClient("local", "test", seconds=60, request_timeout=120)
        try:
            client.llm = AsyncMock()
            client.llm.ainvoke.side_effect = slow
            # Use the real production timeout path with a warmed event loop.
            client.runner.run(asyncio.sleep(0))
            start = time.perf_counter()
            client.deadline = time.monotonic() + 0.05
            try:
                client.call(DIAGNOSIS_PROMPT, {})
            except ModelFailure:
                rows.append({"category": client.errors[-1],
                             "remaining_ms": round(client.remaining() * 1000, 3),
                             "elapsed_ms": round((time.perf_counter() - start) * 1000, 3)})
            else:
                raise AssertionError("Slow request succeeded unexpectedly")
        finally:
            client.close()
    clock = time.get_clock_info("monotonic")
    return {"os": platform.system(), "python": platform.python_version(),
            "clock": clock.implementation, "resolution_ms": clock.resolution * 1000,
            "counts": dict(Counter(r["category"] for r in rows)), "observations": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=20)
    args = parser.parse_args()
    print(json.dumps(probe(args.count), indent=2))
