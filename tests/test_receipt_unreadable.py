"""Every bound hand-off writes one receipt line, also when its delivery cannot be read (ASAG-295, cascade fix 7;
CORNERSTONE.md Mechanism line 3). Invented data only. The hook's answer is unchanged, except that since ASAG-310 a step
output that cannot be read passes under Watch: in Ask me and Proactive it is refused (exit 2); a delivery `read_hop` cannot read passes on `sets_terms` and asks on `takes_effect`; the line
names every owed term `unchecked`, with a reason in the hook's words and never the delivery's text."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from as_agreed.hook import main  # noqa: E402
from as_agreed.receipt import Receipt  # noqa: E402

SECRET = "PAY-SECRET-987"
RECORD = {"order": "invented", "commitments": [
    {"commitment_id": "pay", "act": "send the payment", "obligor": "payer", "obligee": "buyer", "modality": "MUST",
     "carried_by": {"acceptance_criteria.c1": "payment_ref"},
     "acceptance_criteria": [{"criterion_id": "c1", "text": "agreed grade: tool result. The payment reference is stated",
                              "verification": "machine_checkable", "field": "payment_ref", "equals": "PAY-123"}]}],
    "confirmed_by": "the person", "confirmed_at": "2026-12-01"}
READABLE = json.dumps({"payment_ref": "PAY-123"})


# ASAG-341: a result Write under the project root can be undone, so a short proof there is recorded, not asked. These
# tests pin the ask at a step that cannot be undone, so the bound Write goes to a file outside the project root.
OUTSIDE = os.path.join(os.path.realpath(tempfile.gettempdir()), "as-agreed-outside-the-project", "outbox",
                       "handoff.json")

def run(kind, content, serves=("pay",), path=None, mode="watch"):
    binding = {"steps": [{"tool": "Write", "path": "*/outbox/handoff.json", "json": "content",
                          "binding": {"serves": list(serves), "kind": kind, "author": "payer"}}],
               "baseline_minutes": None}
    d = tempfile.mkdtemp()
    try:
        a = os.path.join(d, ".as-agreed")
        os.makedirs(a)
        for name, body in (("record.json", RECORD), ("binding.json", binding), ("mode.json", {"mode": mode})):
            with open(os.path.join(a, name), "w") as f:
                json.dump(body, f)
        ev = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Write",
              "tool_input": {"file_path": path or OUTSIDE, "content": content}}
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": d}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            code = main(json.dumps(ev))
        try:
            answer = json.loads(out.getvalue())["hookSpecificOutput"]["permissionDecision"]
        except (ValueError, KeyError):
            answer = "deny" if code == 2 else "allow"
        p = os.path.join(a, "runs", "s", "receipts.jsonl")
        with open(p) if os.path.exists(p) else io.StringIO() as f:
            rows = [json.loads(r) for r in f]
        return code, answer, rows
    finally:
        shutil.rmtree(d)


def pairs(row):
    return sorted((x["commitment_id"], x["field"]) for x in row["receipt"]["lines"])


class UnreadableDeliveryWritesOneLine(unittest.TestCase):
    def check(self, kind, content, code, answer, decision, mode="watch"):
        _, _, readable = run(kind, READABLE, mode=mode)
        got_code, got_answer, rows = run(kind, content, mode=mode)
        self.assertEqual((got_code, got_answer), (code, answer), "the hook's answer is unchanged")
        self.assertEqual(len(rows), 1, "one line per bound hand-off")
        row = rows[0]
        self.assertIn(row["decision"], decision, "the line's decision is the one the hook gave")
        self.assertEqual({"ts", "call", "step", "kind", "decision", "verdict_ms", "since_confirm_s", "receipt"}, set(row))
        self.assertEqual(pairs(row), pairs(readable[0]), "every owed term, as a readable delivery names them")
        r = Receipt.from_dict(row["receipt"])  # a real receipt: it round-trips
        self.assertEqual(r.to_dict(), row["receipt"])
        self.assertEqual(r.grades, (), "no grade is invented")
        for x in r.lines:
            self.assertEqual(x.status, "unchecked")
            self.assertIn("could not be read", x.reason)
            self.assertNotIn(SECRET, x.reason, "the delivery's text never goes on the line")
        self.assertNotIn(SECRET, json.dumps(row))

    def test_e1_not_json_is_refused_and_written(self):
        for mode in ("ask", "proactive"):
            self.check("sets_terms", f"not json {SECRET}", 2, "deny", ("refused",), mode=mode)

    def test_e2_values_not_a_mapping_is_refused_and_written(self):
        for mode in ("ask", "proactive"):
            self.check("sets_terms", json.dumps({"values": SECRET}), 2, "deny", ("refused",), mode=mode)

    def test_e1_e2_under_watch_pass_and_are_written_unchecked(self):  # ASAG-310: Watch stops no step it cannot read
        for content in (f"not json {SECRET}", json.dumps({"values": SECRET})):
            self.check("sets_terms", content, 0, "allow", ("pass", "watch"))

    def test_e3_evidence_unreadable_on_sets_terms_passes_and_is_written(self):
        self.check("sets_terms", json.dumps({"values": {"payment_ref": "PAY-123"}, "evidence": SECRET}), 0, "allow",
                   ("pass", "watch"))

    def test_e4_evidence_unreadable_on_takes_effect_asks_and_is_written(self):
        self.check("takes_effect", json.dumps({"values": {"payment_ref": "PAY-123"}, "evidence": SECRET}), 0, "ask",
                   ("ask",))

    def test_no_step_matched_writes_no_line(self):
        _, _, rows = run("sets_terms", "not json", path="project/elsewhere/file.json")
        self.assertEqual(rows, [], "no owed terms are known: no line, as before")


if __name__ == "__main__":
    unittest.main()
