"""ASAG-310 milestone 2: a result written as a JSON list of rows is read row by row, and under Watch a result the hook
cannot read does not stop the call. Every order here is invented.

1. A bound result whose JSON is a list of rows: each row's carried keys are checked; the first breaking row is named.
2. Under Watch, a result with no JSON, a scalar, or a list of non-mappings passes: its owed terms are written unchecked
   on the receipt, with a one-line repair hint. Ask me and Proactive still refuse it.
"""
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

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import band  # noqa: E402
from as_agreed.drift import PRESERVED, WIDENED  # noqa: E402
from as_agreed.hook import main  # noqa: E402

RECORD = {"order": "invented: list grants in CA or OR, each at least 5,000 USD, closing by 2027-03-01",
          "commitments": [{"commitment_id": "grants", "act": "list grants", "obligor": "researcher",
                           "obligee": "lab", "modality": "MUST",
                           "limit": {"region": {"in": ["CA", "OR"]}, "amount": {"min": 5000, "unit": "USD"},
                                     "close": {"until": "2027-03-01"}},
                           "carried_by": {"limit.region": "region", "limit.amount": "amount",
                                          "limit.close": "close"}}],
          "confirmed_by": "the person", "confirmed_at": "2026-12-03"}
BINDING = {"steps": [{"tool": "Write", "path": "*/results/grants.json", "json": "content",
                      "binding": {"serves": ["grants"], "kind": "takes_effect", "author": "researcher"}}],
           "baseline_minutes": None}
GOOD = [{"name": "g1", "region": "CA", "amount": 6000, "close": "2027-01-10"},
        {"name": "g2", "region": "OR", "amount": 5000, "close": "2027-02-01"},
        {"name": "g3", "region": "CA", "amount": 9000, "close": "2027-03-01"}]
UNREADABLE = {"no JSON": "g1 in CA, 6000 USD; g2 in OR", "a scalar": "42", "a list of non-mappings": '["CA", "OR"]'}


class _Project(unittest.TestCase):
    mode = "watch"

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        a = os.path.join(self.dir, ".as-agreed")
        os.makedirs(a)
        for name, body in (("record.json", RECORD), ("binding.json", BINDING), ("mode.json", {"mode": self.mode})):
            with open(os.path.join(a, name), "w") as f:
                json.dump(body, f)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def write(self, content):
        ev = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Write",
              "tool_input": {"file_path": os.path.join(self.dir, "results", "grants.json"), "content": content}}
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = main(json.dumps(ev))
        try:
            answer = json.loads(out.getvalue())["hookSpecificOutput"]
        except (ValueError, KeyError):
            answer = {}
        decision = "deny" if code == 2 else answer.get("permissionDecision") or "allow"
        return decision, (answer.get("permissionDecisionReason") or "") + err.getvalue() + out.getvalue()

    def rows(self):
        return band.run_rows(self.dir, "s")

    def receipts(self):
        p = os.path.join(self.dir, ".as-agreed", "runs", "s", "receipts.jsonl")
        if not os.path.exists(p):
            return []
        with open(p) as f:
            return [json.loads(r) for r in f if r.strip()]


class AListOfRowsIsRead(_Project):
    mode = "proactive"

    def test_a_list_result_with_every_row_good_reads_kept(self):
        decision, why = self.write(json.dumps(GOOD))
        self.assertEqual(decision, "allow", why)
        s = band.state(self.rows())
        # ASAG-427: the rows are the agent's own write and nothing measured them, so none counts as kept in the
        # band; the step's own receipt lines still read the step-level verdict kept
        self.assertEqual((s["kept"], s["terms"]), (0, 3))
        lines = self.receipts()[-1]["receipt"]["lines"]
        self.assertEqual({t["status"] for t in lines if t["field"].startswith("limit.")}, {"kept"})

    def test_a_list_result_with_one_bad_row_reads_changed_and_names_the_row(self):
        decision, why = self.write(json.dumps([GOOD[0], GOOD[1], dict(GOOD[2], amount=4000)]))
        self.assertEqual(decision, "deny", why)
        v = [r for r in self.rows() if r.get("kind") == "verdict" and r.get("field") == "limit.amount"]
        self.assertEqual([r["drift_class"] for r in v], [WIDENED])
        self.assertIn("row 3 of 3", v[0]["reason"])
        others = {r["drift_class"] for r in self.rows() if r.get("kind") == "verdict"
                  and r.get("field") in ("limit.region", "limit.close")}
        self.assertEqual(others, {PRESERVED})
        line = [t for t in self.receipts()[-1]["receipt"]["lines"] if t["field"] == "limit.amount"][0]
        self.assertEqual(line["status"], "changed")
        self.assertIn("row 3 of 3", line["reason"])

    def test_an_empty_list_is_not_kept(self):
        self.write("[]")
        s = band.state(self.rows())
        self.assertEqual(s["kept"], 0)


class WatchDoesNotStopAnUnreadableResult(_Project):
    mode = "watch"

    def test_an_unreadable_result_passes_with_its_terms_unchecked_and_a_hint(self):
        for name, content in UNREADABLE.items():
            with self.subTest(name):
                before = len(self.receipts())
                decision, why = self.write(content)
                self.assertEqual(decision, "allow", why)
                self.assertIn("unchecked", why)
                self.assertIn("JSON object", why)
                new = self.receipts()[before:]
                self.assertEqual(len(new), 1)
                self.assertEqual({t.get("status") for t in new[0]["receipt"].get("lines") or []}, {"unchecked"})


class AskAndProactiveStillRefuseIt(_Project):
    def test_ask_me_and_proactive_refuse_an_unreadable_result(self):
        for mode in ("ask", "proactive"):
            with open(os.path.join(self.dir, ".as-agreed", "mode.json"), "w") as f:
                json.dump({"mode": mode}, f)
            for name, content in UNREADABLE.items():
                with self.subTest(mode=mode, result=name):
                    self.assertEqual(self.write(content)[0], "deny")


if __name__ == "__main__":
    unittest.main()
