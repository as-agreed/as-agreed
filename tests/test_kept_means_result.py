"""Kept means the result (ASAG-310). Every order here is invented.

1. A brief (`sets_terms`) that restates the record's values reads "passed on", counted apart; "Kept as agreed" counts
   only a result (a `takes_effect` step, which is how a result file is bound).
2. A list is checked row by row: a term that holds for every row is checked on each row of the result, and a row that
   breaks it is a break at that step, named by its row.
3. A two-step chain where step 2 uses step 1's result is checked at both results.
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

from as_agreed import band, hold, prompt  # noqa: E402
from as_agreed.commitment import Commitment  # noqa: E402
from as_agreed.drift import PRESERVED, WIDENED, Declared, _carried  # noqa: E402
from as_agreed.hook import main  # noqa: E402

TERMS = {"limit.region": {"in": ["CA", "OR"]}, "limit.amount": {"min": 5000, "unit": "USD"},
         "limit.close": {"until": "2027-03-01"}}
RECORD = {"order": "invented: shortlist grants in CA or OR, each at least 5,000 USD, closing by 2027-03-01",
          "commitments": [{"commitment_id": "shortlist", "act": "shortlist grants", "obligor": "researcher",
                           "obligee": "lab", "modality": "MUST",
                           "limit": {"region": TERMS["limit.region"], "amount": TERMS["limit.amount"],
                                     "close": TERMS["limit.close"]},
                           "carried_by": {"limit.region": "grants.region", "limit.amount": "grants.amount",
                                          "limit.close": "grants.close"}}],
          "confirmed_by": "the person", "confirmed_at": "2026-12-03"}
BINDING = {"steps": [
    {"tool": "Agent", "json": "prompt",
     "binding": {"serves": ["shortlist"], "kind": "sets_terms", "author": "main"}},
    {"tool": "Write", "path": "*/results/found.json", "json": "content",
     "binding": {"serves": ["shortlist"], "kind": "takes_effect", "author": "researcher"}},
    {"tool": "Write", "path": "*/results/shortlist.json", "json": "content",
     "binding": {"serves": ["shortlist"], "kind": "takes_effect", "author": "researcher"}}],
    "baseline_minutes": None}
BRIEF = ("Find grants for the lab and write them to results/found.json.\n```json\n"
         + json.dumps({"grants": {"region": TERMS["limit.region"], "amount": TERMS["limit.amount"],
                                  "close": TERMS["limit.close"]}}) + "\n```")
GOOD = [{"name": "g1", "region": "CA", "amount": 6000, "close": "2027-01-10"},
        {"name": "g2", "region": "OR", "amount": 5000, "close": "2027-02-01"},
        {"name": "g3", "region": "CA", "amount": 9000, "close": "2027-03-01"}]


class _Project(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        a = os.path.join(self.dir, ".as-agreed")
        os.makedirs(a)
        for name, body in (("record.json", RECORD), ("binding.json", BINDING), ("mode.json", {"mode": "watch"})):
            with open(os.path.join(a, name), "w") as f:
                json.dump(body, f)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def call(self, tool, tool_input):
        ev = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input}
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            main(json.dumps(ev))

    def brief(self):
        self.call("Agent", {"description": "find", "subagent_type": "general-purpose", "prompt": BRIEF})

    def result(self, name, rows):
        self.call("Write", {"file_path": os.path.join(self.dir, "results", name),
                            "content": json.dumps({"grants": rows})})

    def rows(self):
        return band.run_rows(self.dir, "s")

    def verdicts(self, field):
        return [r for r in self.rows() if r.get("kind") == "verdict" and r.get("field") == field]


class ABriefIsPassedOnNotKept(_Project):
    def test_a_brief_that_copies_the_values_reads_passed_on_not_kept(self):
        self.brief()
        s = band.state(self.rows())
        self.assertEqual((s["terms"], s["kept"], s["passed_on"], s["no_result"]), (3, 0, 3, 3))
        self.assertEqual(s["labels"][0], "Watching 3 agreed terms")  # ASAG-371: never a naked 0 of N; D2 (S4), ASAG-435
        self.assertEqual(s["labels_passed"], ["passed on 3", "no result yet 3"])
        self.assertIn("no result", s["why"])

    def test_the_flag_line_says_passed_on_and_counts_no_kept(self):
        self.brief()
        first = hold.flag(self.rows())[0]
        self.assertTrue(first.startswith("Kept as agreed: 0 of 3 binding terms"), first)
        self.assertIn("3 passed on in a brief, no result yet", first)

    def test_the_result_turns_passed_on_into_kept(self):
        # ASAG-427: the result file's values are only the agent's own words (no record check measures them), so
        # none counts as kept; the result still ends "no result yet" and the terms stay passed on, now unchecked
        self.brief()
        self.result("found.json", GOOD)
        s = band.state(self.rows())
        self.assertEqual((s["kept"], s["passed_on"], s["no_result"]), (0, 3, 0))
        self.assertEqual(s["labels"], ["Watching 3 agreed terms", "held 0", "unchecked 3"])
        self.assertEqual(s["labels_passed"], ["passed on 3"])

    def test_a_brief_that_changes_a_value_still_reads_as_a_break(self):
        self.call("Agent", {"description": "find", "subagent_type": "general-purpose",
                            "prompt": BRIEF.replace('"min": 5000', '"min": 3000')})
        s = band.state(self.rows())
        self.assertEqual(s["kept"], 0)
        self.assertEqual(s["held"] + s["changed_not_held"], 1)
        self.assertEqual(s["passed_on"], 2)

    def test_the_board_page_marks_a_passed_on_term_as_waiting_for_its_result(self):
        self.brief()
        page = band.board_html(self.rows(), now="t")
        self.assertIn("Passed on in a brief; no result yet", page)
        self.assertIn("passed on 3", page)


class AListIsCheckedRowByRow(_Project):
    def test_a_result_with_one_bad_row_reads_changed_on_that_row_at_its_own_step(self):
        self.brief()
        bad = [dict(GOOD[0]), dict(GOOD[1], region="WA"), dict(GOOD[2])]
        self.result("found.json", bad)
        v = [r for r in self.verdicts("limit.region") if r.get("state") == "as_delivered"]
        self.assertEqual(len(v), 1)
        self.assertEqual(v[0]["drift_class"], WIDENED)
        self.assertIn("row 2", v[0]["reason"])
        others = [r for r in self.rows() if r.get("kind") == "verdict" and r.get("state") == "as_delivered"
                  and r.get("field") in ("limit.amount", "limit.close")]
        self.assertEqual({r["drift_class"] for r in others}, {PRESERVED})
        s = band.state(self.rows())
        # ASAG-427: the two agreeing rows are the agent's own words, unchecked; only the widened row is a loss
        self.assertEqual((s["kept"], s["held"] + s["changed_not_held"]), (0, 1))

    def test_each_bound_kind_names_its_row(self):
        c = Commitment.from_mapping({k: v for k, v in RECORD["commitments"][0].items()})
        for field, bad_row, broke in (("limit.amount", dict(GOOD[2], amount=4000), "row 3"),
                                      ("limit.close", dict(GOOD[2], close="2027-04-01"), "row 3")):
            found = {f.field: f for f in _carried(c, Declared({"grants": GOOD[:2] + [bad_row]}, delivered=True))}
            self.assertEqual(found[field].drift_class, WIDENED, field)
            self.assertIn(broke, found[field].reason)
            self.assertEqual(found["limit.region"].drift_class, PRESERVED)

    def test_a_row_without_the_key_is_a_loss_named_by_its_row(self):
        c = Commitment.from_mapping(RECORD["commitments"][0])
        rows = [GOOD[0], {k: v for k, v in GOOD[1].items() if k != "amount"}, GOOD[2]]
        found = {f.field: f for f in _carried(c, Declared({"grants": rows}, delivered=True))}
        self.assertEqual(found["limit.amount"].drift_class, "DROPPED")
        self.assertIn("row 2", found["limit.amount"].reason)

    def test_a_plain_list_of_values_is_checked_value_by_value(self):
        c = Commitment.from_mapping(dict(RECORD["commitments"][0], carried_by={"limit.amount": "amounts"}))
        found = {f.field: f for f in _carried(c, Declared({"amounts": [6000, 4999, 7000]}, delivered=True))}
        self.assertEqual(found["limit.amount"].drift_class, WIDENED)
        self.assertIn("row 2", found["limit.amount"].reason)

    def test_no_rows_is_not_kept(self):
        c = Commitment.from_mapping(RECORD["commitments"][0])
        found = {f.field: f for f in _carried(c, Declared({"grants": []}, delivered=True))}
        self.assertIsNone(found["limit.amount"].drift_class)


class ATwoStepChainIsCheckedAtBothResults(_Project):
    def test_step_two_s_bad_row_is_its_own_break_after_step_one_kept(self):
        self.brief()
        self.result("found.json", GOOD)
        self.result("shortlist.json", [GOOD[0], dict(GOOD[1], amount=1200)])
        links = [(r["link"], r["drift_class"]) for r in self.verdicts("limit.amount") if r.get("state") == "as_delivered"]
        self.assertEqual(len(links), 2, links)
        self.assertEqual([c for _, c in links], [PRESERVED, WIDENED])
        self.assertNotEqual(links[0][0], links[1][0])
        s = band.state(self.rows())
        # ASAG-427: step one's agreeing row is the agent's own words, unchecked; only the widened row is a loss
        self.assertEqual(s["kept"], 0)
        self.assertEqual(s["held"] + s["changed_not_held"], 1)

    def test_step_one_s_bad_row_stands_when_step_two_drops_it(self):
        self.brief()
        self.result("found.json", GOOD + [dict(GOOD[0], name="g4", close="2027-06-01")])
        self.result("shortlist.json", GOOD)
        s = band.state(self.rows())
        self.assertEqual(s["changed_not_held"], 1)  # a loss no hold stopped stands, as before (Watch)
        self.assertIn("Changed, not held: close:", s["why"])  # band-words row 6 (ASAG-304 M2); ASAG-350: no record id


class TheAgentIsToldToBindResults(unittest.TestCase):
    def test_the_skill_says_to_bind_each_result_and_the_final_deliverable(self):
        text = (ROOT / "skills" / "as-agreed" / "SKILL.md").read_text()
        self.assertIn("Bind each result", text)
        self.assertIn("passed on", text)
        self.assertIn("row by row", text)

    def test_the_prompt_line_says_to_bind_the_results(self):
        self.assertIn("bind each step whose result the next step uses", prompt.LINE)


if __name__ == "__main__":
    unittest.main()
