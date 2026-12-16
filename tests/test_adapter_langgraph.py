"""The conformance suite of SPEC §10 against the LangGraph adapter (§5.2), under the socket guard; A5 and A8 run a
compiled graph on an in-memory checkpointer. Skipped where langgraph is not installed; the import test always runs."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_conformance import no_sockets  # noqa: E402

try:
    import langgraph  # noqa: F401
    HAVE_LANGGRAPH = True
except ImportError:
    HAVE_LANGGRAPH = False

EXPECTED_SKIPS = {"A6"}

ADAPTERS_REQUIRED = os.environ.get("AS_AGREED_ADAPTERS_REQUIRED") == "1"


class LangGraphPresence(unittest.TestCase):
    """ASAG-480: when the adapter check runs (bin/check-adapters, the tests workflow), a missing langgraph
    fails the suite instead of skipping it. The silent skip is why A5 and A8 lived hidden since 0.2.0: no
    automatic check ever installed langgraph, so `OK (skipped=7)` read as green."""

    def test_langgraph_is_installed_when_the_adapter_check_runs(self):
        if not ADAPTERS_REQUIRED:
            self.skipTest("set AS_AGREED_ADAPTERS_REQUIRED=1 (bin/check-adapters) to require langgraph")
        self.assertTrue(HAVE_LANGGRAPH,
                        "AS_AGREED_ADAPTERS_REQUIRED=1 but langgraph is not installed: pip install langgraph")


class LangGraphImport(unittest.TestCase):
    def test_the_module_imports_without_langgraph(self):
        from as_agreed.adapters import langgraph as lgmod
        self.assertEqual(lgmod.merge({"records": [1], "held": True}, {"records": [2], "held": False}),
                         {"records": [1, 2], "held": False})
        if not HAVE_LANGGRAPH:
            with self.assertRaises(ImportError) as cm:
                lgmod.LangGraphAdapter()
            self.assertIn("pip install langgraph", str(cm.exception))

    def test_an_intermediate_node_reads_a_missing_key_as_not_addressed(self):
        """A node returns a partial update: a carried key it leaves out is not addressed, not dropped (A5, A8). The
        commit node keeps the default, since its payload is what takes effect; an explicit choice wins."""
        from unittest import mock
        from as_agreed import sdk
        from as_agreed.adapters.langgraph import LangGraphAdapter
        ad = object.__new__(LangGraphAdapter)  # the defaults need no graph, so this runs without langgraph
        seen = []

        def fake_step(name, agreed=None, **kw):
            seen.append((name, kw.get("on_missing_key")))
            return lambda fn: fn
        with mock.patch.object(sdk, "step", fake_step):
            ad.step("research")(lambda state: {})
            ad.step("commit", commit=lambda outputs, idempotency_key: None)(lambda state: {})
            ad.step("check", on_missing_key="dropped")(lambda state: {})
        self.assertEqual(seen, [("research", "undeclared"), ("commit", None), ("check", "dropped")])

    def test_a_partial_update_upstream_does_not_hold_a_good_commit(self):
        """The same reading on the plain adapter: a mapping that leaves the carried keys out, then a commit that
        delivers them as agreed. Read as dropped, the commit holds; read as not addressed, it commits."""
        import tempfile
        from as_agreed import conformance as C, sdk
        from as_agreed.adapters.plain import PlainAdapter
        for mode, committed in (("dropped", 0), ("undeclared", 1)):
            ad = PlainAdapter(run_dir=tempfile.mkdtemp())
            agreed = sdk.register(C.ORDER, C.commitments(), adapter=ad, source="order")

            @sdk.step("research", agreed, on_missing_key=mode)
            def research(inputs, reason=None):
                return {"note": C.RESEARCH}
            research(C.ORDER)
            _, sub, _ = C.commit(agreed, dict(C.COMMIT_GOOD))
            self.assertEqual(len(sub.calls), committed, mode)
            _, bad, _ = C.commit(agreed, dict(C.COMMIT_BAD))
            self.assertEqual(bad.calls, [], f"{mode}: a changed amount committed")


@unittest.skipUnless(HAVE_LANGGRAPH, "langgraph is not installed: pip install langgraph")
class LangGraphConformance(unittest.TestCase):
    def test_every_shared_sentence_and_the_langgraph_sentences_pass(self):
        from as_agreed.adapters.langgraph import langgraph_adapter
        from as_agreed.conformance import SENTENCES, run_suite
        results = run_suite(langgraph_adapter, guard=no_sockets())
        failed = [r for r in results if r.status == "fail"]
        self.assertEqual(failed, [], "\n" + "\n".join(f"{r.id}: {r.message}" for r in failed))
        self.assertEqual({r.id for r in results if r.status == "skip"}, EXPECTED_SKIPS)
        self.assertEqual(sum(1 for r in results if r.status == "pass"), len(SENTENCES) - len(EXPECTED_SKIPS))
        by_id = {r.id: r for r in results}
        self.assertIn("socket guard", by_id["K13"].message)
        self.assertIn("Command", by_id["T5"].message)

    def test_the_command_line_finds_the_adapter_by_name(self):
        from as_agreed.conformance import load_factory
        ad = load_factory("langgraph")()
        self.assertEqual(ad.binding.name, "LangGraph")

    def test_a_reopened_checkpoint_sink_reads_the_checkpointer(self):
        from as_agreed.adapters.langgraph import CheckpointSink
        sink = CheckpointSink()
        sink.append({"kind": "link", "id": "a#1@1", "run_id": "r"})
        sink.append({"kind": "link", "id": "b#1@1", "run_id": "r"})
        again = sink.reopen()
        self.assertIsNot(again, sink)
        self.assertEqual([r["id"] for r in again.read()], ["a#1@1", "b#1@1"])


if __name__ == "__main__":
    unittest.main()
