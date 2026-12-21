"""ASAG-509: the Temporal adapter must never report a payment that did not happen.

The four modes of the receipt case orders/ASAG-387/bizdev-2026-12-16/receipt-cases/
temporal-commit-lost.py, as tests on a real worker process against the bundled dev server:

    ok         the commit returns normally
    raise      the commit callable raises on attempt 1 (nothing was paid)
    die        the worker process dies inside the commit callable before paying
    die-after  the worker process dies inside the commit callable after paying

Each mode must end with exactly 1 payment, and the workflow must never report
`passed=True` with 0 payments (the 0.4.5 fault: the `committed: True` heartbeat was
sent before `ctx.commit(...)` ran, and the retry path returned `outputs=None` with an
empty record list). Skipped where temporalio is not installed; the modes need the
dev server binary bundled with the temporalio wheel, and worker subprocesses, so
they run only when the module is executed under unittest with the extra present.
"""
import asyncio
import concurrent.futures
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

try:
    import temporalio  # noqa: F401
    HAVE_TEMPORAL = True
except ImportError:
    HAVE_TEMPORAL = False

MODES = ("ok", "raise", "die", "die-after")


def _read(path):
    with open(path) as f:
        return [line for line in f.read().split("\n") if line]


def _payments(lines):
    return sum(1 for line in lines if line.startswith("PAID"))


if HAVE_TEMPORAL:
    from temporalio import activity, workflow
    from temporalio.client import Client
    from temporalio.common import RetryPolicy
    from temporalio.testing import WorkflowEnvironment
    from temporalio.worker import UnsandboxedWorkflowRunner, Worker

    from as_agreed.adapters.base import Outcome
    from as_agreed.adapters.temporal import TemporalAdapter, raise_if_held

    TERM = dict(commitment_id="pay", act="pay the invoice", obligor="agent", obligee="owner", modality="MUST",
                limit={"amount": {"max": 240, "unit": "EUR"}}, carried_by={"limit.amount": "amount"})
    TA = TemporalAdapter()

    def note(line):
        with open(os.environ["PAID_LOG"], "a") as f:
            f.write(line + "\n")

    def pay(outputs, *, idempotency_key):
        n = activity.info().attempt
        note(f"commit called, attempt {n}")
        if n == 1 and os.environ.get("MODE") == "raise":
            raise ConnectionError("the bank did not answer; nothing was paid")
        if n == 1 and os.environ.get("MODE") == "die":
            os._exit(9)
        key = idempotency_key[:12]
        if f"PAID {outputs['amount']} key {key}" in open(os.environ["PAID_LOG"]).read():
            note(f"same key {key}, the bank pays nothing new")
            return
        note(f"PAID {outputs['amount']} key {key}")
        if n == 1 and os.environ.get("MODE") == "die-after":
            os._exit(9)

    @activity.defn
    def register_order(order: str) -> dict:
        return TA.register(order, [TERM], run=[])

    @activity.defn(name="pay")
    @TA.step("commit", commit=pay, schema={"amount": float})
    def pay_body(text: str) -> dict:
        note(f"body, attempt {activity.info().attempt}")
        return {"amount": 240.0}

    @workflow.defn(sandboxed=False)
    class Pay:
        @workflow.run
        async def run(self, order: str) -> dict:
            rec = (await workflow.execute_activity(register_order, order,
                                                   start_to_close_timeout=timedelta(seconds=20)))["records"]
            out = await workflow.execute_activity("pay", args=["pay it", rec], result_type=Outcome,
                                                  start_to_close_timeout=timedelta(seconds=20),
                                                  heartbeat_timeout=timedelta(seconds=3),
                                                  retry_policy=RetryPolicy(initial_interval=timedelta(milliseconds=200),
                                                                           maximum_attempts=3))
            raise_if_held(out)
            return {"passed": out.passed, "outputs": out.outputs, "records": len(out.records)}

    async def _serve(addr):
        client = await Client.connect(addr)
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            async with Worker(client, task_queue="q", workflows=[Pay], activities=[register_order, pay_body],
                              activity_executor=pool, workflow_runner=UnsandboxedWorkflowRunner()):
                print("ready", flush=True)
                await asyncio.Event().wait()

    async def _run_mode(env, mode):
        """One mode: a worker subprocess that can die, a fresh log, the workflow's result and the log lines."""
        log = os.path.join(tempfile.mkdtemp(), "paid.log")
        e = dict(os.environ, MODE=mode, PAID_LOG=log)
        addr = env.client.service_client.config.target_host

        def spawn():
            w = subprocess.Popen([sys.executable, __file__, addr], env=e,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            w.stdout.readline()  # "ready"
            return w

        w = await asyncio.to_thread(spawn)
        handle = await env.client.start_workflow("Pay", "Pay the invoice, at most 240 EUR.",
                                                 id=f"pay509-{mode}-{os.getpid()}", task_queue="q")
        res = asyncio.ensure_future(handle.result())
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 90
        while not res.done():
            await asyncio.wait([res], timeout=0.2)
            if w.poll() is not None and not res.done():
                w = await asyncio.to_thread(spawn)  # the mode killed it: a new worker takes the next attempt
            if loop.time() > deadline:
                w.kill()
                raise AssertionError(f"mode {mode}: the workflow did not finish in 90s")
        try:
            r = res.result()
        except Exception as x:  # the workflow failed instead of reporting a pass
            r = {"passed": "error", "error": f"{type(x).__name__}: {x.__cause__ or x}"}
        w.kill()
        w.wait()
        return r, _read(log)

    async def _main():
        async with await WorkflowEnvironment.start_local() as env:
            return {mode: await _run_mode(env, mode) for mode in MODES}


@unittest.skipUnless(HAVE_TEMPORAL, "temporalio is not installed: pip install temporalio")
class TemporalCommitLost(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.modes = asyncio.run(_main())

    def _mode(self, mode):
        return self.modes[mode]

    def test_ok_mode_one_payment(self):
        result, lines = self._mode("ok")
        self.assertEqual(_payments(lines), 1, f"log: {lines}")
        self.assertEqual(result["passed"], True, f"result: {result}")
        self.assertEqual(result["outputs"], {"amount": 240.0}, f"result: {result}")
        self.assertGreaterEqual(result["records"], 1, f"result: {result}")

    def test_raise_mode_the_retry_pays_once(self):
        result, lines = self._mode("raise")
        self.assertEqual(result["passed"], True, f"result: {result}")
        self.assertEqual(result["outputs"], {"amount": 240.0}, f"result: {result}")
        self.assertGreaterEqual(result["records"], 1, f"result: {result}")
        self.assertEqual(_payments(lines), 1, f"log: {lines}")

    def test_die_mode_the_retry_pays_once(self):
        result, lines = self._mode("die")
        self.assertEqual(result["passed"], True, f"result: {result}")
        self.assertEqual(result["outputs"], {"amount": 240.0}, f"result: {result}")
        self.assertGreaterEqual(result["records"], 1, f"result: {result}")
        self.assertEqual(_payments(lines), 1, f"log: {lines}")

    def test_die_after_mode_idempotency_pays_once(self):
        result, lines = self._mode("die-after")
        self.assertEqual(result["passed"], True, f"result: {result}")
        self.assertEqual(result["outputs"], {"amount": 240.0}, f"result: {result}")
        self.assertGreaterEqual(result["records"], 1, f"result: {result}")
        self.assertEqual(_payments(lines), 1, f"log: {lines}")
        self.assertIn("body, attempt 2", lines, f"log: {lines}")  # the heartbeat no longer stands in for the commit

    def test_never_a_pass_with_zero_payments(self):
        for mode in MODES:
            result, lines = self._mode(mode)
            self.assertFalse(result.get("passed") is True and _payments(lines) == 0,
                             f"mode {mode} reported passed=True with 0 payments; log: {lines}")


@unittest.skipUnless(HAVE_TEMPORAL, "temporalio is not installed: pip install temporalio")
class RestoredOutcome(unittest.TestCase):
    """ASAG-509 fix 2: a retry after a recorded commit returns the real outputs and records, never a bare pass."""

    def test_a_full_heartbeat_restores_outputs_and_records(self):
        from as_agreed.adapters.temporal import _replayed_outcome
        out = _replayed_outcome({"committed": True, "key": "k", "link": "L", "attempt": 2,
                                 "outputs": {"amount": 240.0}, "records": [{"run_id": "r", "step": "commit"}]})
        self.assertIsNotNone(out)
        self.assertTrue(out.passed)
        self.assertEqual(out.outputs, {"amount": 240.0})
        self.assertEqual(out.records, [{"run_id": "r", "step": "commit"}])
        self.assertEqual(out.attempts, 2)
        self.assertEqual(out.idempotency_key, "k")
        self.assertEqual(out.link, "L")

    def test_a_045_format_heartbeat_is_not_restored(self):
        from as_agreed.adapters.temporal import _replayed_outcome
        self.assertIsNone(_replayed_outcome({"committed": True, "key": "k", "attempt": 1,
                                             "outputs_digest": "ab12"}))

    def test_outputs_without_records_is_not_restored(self):
        from as_agreed.adapters.temporal import _replayed_outcome
        self.assertIsNone(_replayed_outcome({"committed": True, "key": "k", "outputs": {"amount": 1.0}}))


if __name__ == "__main__" and len(sys.argv) > 1:
    asyncio.run(_serve(sys.argv[1]))
else:
    if __name__ == "__main__":
        unittest.main()
