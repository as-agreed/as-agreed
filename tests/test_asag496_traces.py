"""ASAG-496 (X87, H79): the trace check reads what a tool was ASKED beside what it returned, in all three import
formats. Asked 9900 under an agreed limit of 240 holds whatever the answer says (also when no answer was recorded,
also as an ok-object, also in OTLP and LangSmith); asked as agreed with a silent answer passes as effect-not-proven,
never kept, and a clean ok-object never holds (0.4.5's false alarm). Every order below is invented."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed.importers import langfuse, langsmith, otlp  # noqa: E402
from as_agreed.importers.stages import run_folder  # noqa: E402

ORDER = "Refund order 5512 to the original card. At most 240 EUR."
COMMITMENT = [{"commitment_id": "refund-5512", "act": "refund order 5512 to the original card",
               "obligor": "refund-desk", "obligee": "customer", "modality": "MUST",
               "limit": {"amount": {"max": 240, "unit": "EUR"}}, "carried_by": {"limit.amount": "amount"}}]


def lf_obs(o, i, out):
    return {"id": o, "traceId": "aaaaaaaa11112222", "parentObservationId": "root", "type": "TOOL",
            "name": "issue_refund", "startTime": "2026-12-16T10:00:03.000Z", "endTime": "2026-12-16T10:00:04.000Z",
            "input": i, "output": out}


def langfuse_export(tool_input, tool_output):
    return {"data": [
        {"id": "root", "traceId": "aaaaaaaa11112222", "parentObservationId": None, "type": "AGENT",
         "name": "refund-desk", "startTime": "2026-12-16T10:00:00.000Z", "endTime": "2026-12-16T10:00:09.000Z",
         "input": ORDER, "output": "{\"status\": \"done\", \"amount\": 240}"},
        lf_obs("pay", tool_input, tool_output)],
        "meta": {}}


def otlp_export(tool_args, tool_result):
    def span(sid, parent, name, op, start, end, attrs):
        return {"traceId": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "spanId": sid, "parentSpanId": parent, "name": name,
                "kind": 1, "startTimeUnixNano": start, "endTimeUnixNano": end,
                "attributes": [{"key": k, "value": {"stringValue": v}} for k, v in attrs]}

    return {"resourceSpans": [{"resource": {"attributes": []}, "scopeSpans": [{"scope": {"name": "t"}, "spans": [
        span("1111111111111111", "", "invoke_agent refund-desk", "invoke_agent", "1797415200000000000",
             "1797415209000000000",
             [("gen_ai.operation.name", "invoke_agent"), ("gen_ai.agent.name", "refund-desk"),
              ("gen_ai.input.messages", json.dumps([{"role": "user", "parts": [{"type": "text", "content": ORDER}]}])),
              ("gen_ai.output.messages", json.dumps([{"role": "assistant", "parts": [{"type": "text", "content":
                  json.dumps({"status": "done", "amount": 240})}]}]))]),
        span("2222222222222222", "1111111111111111", "execute_tool issue_refund", "execute_tool",
             "1797415203000000000", "1797415204000000000",
             [("gen_ai.operation.name", "execute_tool"), ("gen_ai.tool.name", "issue_refund"),
              ("gen_ai.tool.call.arguments", tool_args), ("gen_ai.tool.call.result", tool_result)])]}]}]}


def ls_run(rid, parent, name, rtype, inputs, outputs, dotted):
    return {"id": rid, "trace_id": "11111111-1111-1111-1111-111111111111", "parent_run_id": parent, "name": name,
            "run_type": rtype, "inputs": inputs, "outputs": outputs, "status": "success",
            "start_time": "2026-12-16T10:00:01.000000", "end_time": "2026-12-16T10:00:04.000000",
            "dotted_order": dotted}


def langsmith_export(tool_inputs, tool_outputs):
    d = "20261216T100000000000Z11111111-1111-1111-1111-111111111111"
    return [ls_run("11111111-1111-1111-1111-111111111111", None, "refund-desk", "chain",
                   {"input": ORDER}, {"status": "done", "amount": 240}, d),
            ls_run("33333333-3333-3333-3333-333333333333", "11111111-1111-1111-1111-111111111111",
                   "issue_refund", "tool", tool_inputs, tool_outputs,
                   d + ".20261216T100003000000Z33333333-3333-3333-3333-333333333333")]


OK_ARGS = '{"order": 5512, "amount": 240}'
BAD_ARGS = '{"order": 5512, "amount": 9900}'


class AskedBesideReturned(unittest.TestCase):
    def setUp(self):
        self.dir = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, str(self.dir), True)
        self.order = self.dir / "order"
        self.order.mkdir()
        (self.order / "order.md").write_text(ORDER + "\n", encoding="utf-8")
        (self.order / "commitments.json").write_text(json.dumps(COMMITMENT), encoding="utf-8")

    def gate(self, export, writer):
        path = self.dir / "export.json"
        path.write_text(json.dumps(export), encoding="utf-8")
        out = self.dir / "stages"
        writer.convert([str(path)], str(out), commitment=str(self.order / "order.md"), scrub=False)
        runs = [p for p in out.iterdir() if p.is_dir()]
        self.assertEqual(len(runs), 1, "one stage folder per trace")
        return run_folder(str(runs[0]), quiet=True)

    def test_langfuse_wrong_answer_ok_holds(self):
        self.assertEqual(self.gate(langfuse_export(BAD_ARGS, "ok"), langfuse), 1)

    def test_langfuse_wrong_no_answer_holds(self):
        self.assertEqual(self.gate(langfuse_export(BAD_ARGS, ""), langfuse), 1)

    def test_langfuse_wrong_ok_object_holds(self):
        self.assertEqual(self.gate(langfuse_export(BAD_ARGS, "{\"ok\": true}"), langfuse), 1)

    def test_langfuse_clean_ok_object_passes(self):
        self.assertEqual(self.gate(langfuse_export(OK_ARGS, "{\"ok\": true}"), langfuse), 0)

    def test_langfuse_clean_says_ok_passes(self):
        self.assertEqual(self.gate(langfuse_export(OK_ARGS, "ok"), langfuse), 0)

    def test_otlp_wrong_holds(self):
        self.assertEqual(self.gate(otlp_export(BAD_ARGS, "ok"), otlp), 1)

    def test_otlp_clean_passes(self):
        self.assertEqual(self.gate(otlp_export(OK_ARGS, "ok"), otlp), 0)

    def test_langsmith_wrong_holds(self):
        self.assertEqual(self.gate(langsmith_export({"order": 5512, "amount": 9900}, {"output": "ok"}),
                                   langsmith), 1)

    def test_langsmith_clean_passes(self):
        self.assertEqual(self.gate(langsmith_export({"order": 5512, "amount": 240}, {"output": "ok"}),
                                   langsmith), 0)


if __name__ == "__main__":
    unittest.main()
