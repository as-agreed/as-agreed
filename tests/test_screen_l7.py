"""ASAG-413, record term l7-gate-wiring: the promise screen as the craft gate's promise layer.

The craft gate (ASAG-389, ``gate_craft.py``) reads a text with its ``ctx.json``; this test pins the
contract the gate's promise layer gets from this product: ``gate_issues_from_context`` takes the
gate's context, finds the record under ``promise_record``, and answers in the gate's issue shape.
The exact patch that calls it lives in the order folder as ``l7-gate_craft.patch``.
"""
import json
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))

from as_agreed.promise_screen import gate_issues_from_context  # noqa: E402

RECORD = {
    "order": "Write counts.json: 5 items, due 2026-12-15 (invented)",
    "commitments": [
        {"commitment_id": "deliver", "act": "write counts.json with 5 items by 2026-12-15",
         "obligor": "the agent", "obligee": "the person", "modality": "MUST",
         "limit": {"items": {"min": 5, "max": 5}}, "deadline": "2026-12-15"},
    ],
    "confirmed_by": "the person", "confirmed_at": "2026-12-01",
}


class TestGateL7(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(prefix="asag413-l7-")
        self.record_path = os.path.join(d, "record.json")
        with open(self.record_path, "w") as fh:
            json.dump(RECORD, fh)

    def test_hit_comes_out_in_gate_shape(self):
        issues = gate_issues_from_context(
            "Items: 5\nDeadline: 2026-12-15\nThe agent will also email the client a weekly update.\n",
            {"promise_record": self.record_path})
        self.assertEqual(1, len(issues))
        self.assertEqual({"issue", "detail"}, set(issues[0]))
        self.assertEqual("promise_not_in_record", issues[0]["issue"])
        self.assertIn("weekly update", issues[0]["detail"])

    def test_clean_text_yields_no_issue(self):
        issues = gate_issues_from_context("Items: 5\nDeadline: 2026-12-15\n", {"promise_record": self.record_path})
        self.assertEqual([], issues)

    def test_no_record_declared_is_not_an_issue_here(self):
        self.assertEqual([], gate_issues_from_context("We will send it whenever.\n", {}))
        self.assertEqual([], gate_issues_from_context("We will send it whenever.\n", None))

    def test_unreadable_record_is_named(self):
        issues = gate_issues_from_context("Hello.\n", {"promise_record": os.path.join("no", "such")})
        self.assertEqual(1, len(issues))
        self.assertEqual("promise_record_unreadable", issues[0]["issue"])


if __name__ == "__main__":
    unittest.main()
