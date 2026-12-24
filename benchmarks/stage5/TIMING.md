# Timing-sensitive deadline diagnostic

The unchanged Stage 4 regression suite initially failed
test_active_window_and_deadline at the second call assertion. It expected
deadline but received timeout. Its rerun passed. The first Stage 5 suite
run passed all 53 tests in 28.423 seconds. No tests were skipped, loosened
or edited for this investigation.

## Reproduction

Run python -m benchmarks.stage5.timing_probe --count 20 from the project
root. This isolates the slow call with a warmed real event loop and mocked
model I/O. It is not a repeat of the whole test. The 20 historical observations
used Windows Python 3.12.10. All slow calls raised ModelFailure. Twelve
reported deadline and eight reported timeout. All eight timeout samples
still showed 3 ms remaining on the monotonic clock, even though the separate
performance counter measured 52.423 to 56.876 ms elapsed.

## Mechanism

The test sets the remaining overall budget to 50 ms for a two-second
mocked request. ModelClient.call selects the smaller of per-request and
remaining budgets. The asyncio.timeout scope therefore uses the overall
budget. But failure_reason chooses the diagnostic by re-reading remaining
time at exception handling, without consulting which limit was active.

Here time.get_clock_info("monotonic") reports GetTickCount64 with 15.625 ms
resolution. The installed asyncio BaseEventLoop.time uses time.monotonic.
Its _run_once promotes callbacks whose scheduled time is less than the
current loop time plus one clock resolution. Thus a timer can be handled
while the coarse deadline check still sees positive time. The second
assertion in the test also assumes the next call cannot start immediately.
The observed variation is a real classification race. It is independent
of model speed and is not resolved by a green test run.

## Proposed separate reliability fix

Record which budget limits the call. On expiration of the outer deadline
scope, latch investigation exhaustion when that budget was binding. Keep a
distinct diagnostic for earlier provider or shorter per-request timeouts.
Check that subsequent calls cannot start after the latched deadline.
Cover both boundaries with controlled clocks and cancellation in tests.
Retain a real-loop smoke test for cancellation. Do not simply accept either
label or rerun until green. This Stage 5 experiment leaves the shared
client, clock and original assertions untouched.
