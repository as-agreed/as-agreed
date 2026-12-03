"""ASAG-326 item 7 (example rewritten by ASAG-344: rows of the delivered file, not JSON Lines): the skill's example of a count term on a result file is what the code accepts and checks.

The example is read from `skills/as-agreed/SKILL.md` itself, so the page cannot drift from the code: its record
passes the confirm's check (`secure.unsecured`), and at the end a result file below the minimum breaks the term while
one at the minimum keeps it. Before ASAG-326 a count check was compared with `equals` (true by default), so 50 rows
against "at least 50" read lost.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import outcome, secure  # noqa: E402
from as_agreed.outcome import KEPT, LOST  # noqa: E402

SKILL = ROOT / "skills" / "as-agreed" / "SKILL.md"


def example():
    """The record in the fenced json block under the skill's heading "A count term on a result file"."""
    text = SKILL.read_text(encoding="utf-8")
    head = "### A count term on a result file"
    if head not in text:
        raise AssertionError(f"SKILL.md has no section {head!r}")
    block = re.search(r"```json\n(.*?)\n```", text.split(head, 1)[1], re.S)
    if block is None:
        raise AssertionError("the count-term section has no json block")
    return json.loads(block.group(1))


class TheSkillsCountExample(unittest.TestCase):
    """ASAG-344: the example counts the rows of the delivered files (a CSV and a markdown table) with row_count."""

    def setUp(self):
        self.rec = example()
        self.terms = {c["commitment_id"]: c for c in self.rec["commitments"]}
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "results"))

    def tearDown(self):
        shutil.rmtree(self.dir)

    def rows(self, path, n):
        full = os.path.join(self.dir, path)
        if path.endswith(".csv"):
            text = "title,url\n" + "".join(f"t{i},https://e{i}.example.org\n" for i in range(n))
        else:
            text = "| title | url |\n|---|---|\n" + "".join(f"| t{i} | https://e{i}.example.org |\n" for i in range(n))
        with open(full, "w", encoding="utf-8") as f:
            f.write(text)

    def test_the_example_counts_rows_on_each_delivered_file(self):
        kinds = sorted(a["check"]["kind"] for c in self.terms.values() for a in c["acceptance_criteria"])
        self.assertEqual(kinds, ["row_count", "row_count"])
        for c in self.terms.values():
            bound = next(iter(c["limit"].values()))
            self.assertIn("min", bound)
            self.assertEqual(bound["unit"], "rows")

    def test_the_confirm_accepts_the_example(self):
        self.assertEqual(secure.unsecured(self.rec, {"steps": []}), [])
        for c in self.terms.values():
            self.assertEqual(secure.plain_route(c).split(" of ")[0], "code counts the rows")

    def test_a_result_below_the_minimum_breaks_and_one_at_it_keeps(self):
        for c in self.terms.values():
            n = c["limit"][next(iter(c["limit"]))]["min"]
            path = c["acceptance_criteria"][0]["check"]["path"]
            self.rows(path, n - 1)
            self.assertEqual(outcome._end_check(c, self.dir)["status"], LOST, path)
            self.rows(path, n)
            self.assertEqual(outcome._end_check(c, self.dir)["status"], KEPT, path)


class ACheckAgainstItsBound(unittest.TestCase):
    """The end check reads the term's bound for the criterion's field; `equals` still wins where it is given."""

    def term(self, bound, **crit):
        a = dict({"text": "the list", "verification": "machine_checkable", "field": "rows",
                  "check": {"kind": "line_count", "path": "list.jsonl"}}, **crit)
        return {"commitment_id": "t", "limit": {"rows": bound}, "acceptance_criteria": [a]}

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        Path(self.dir, "list.jsonl").write_text("1\n2\n3\n")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_max_and_min(self):
        self.assertEqual(outcome._end_check(self.term({"max": 3}), self.dir)["status"], KEPT)
        self.assertEqual(outcome._end_check(self.term({"max": 2}), self.dir)["status"], LOST)
        self.assertEqual(outcome._end_check(self.term({"min": 4}), self.dir)["status"], LOST)

    def test_equals_given_is_compared_as_before(self):
        self.assertEqual(outcome._end_check(self.term({"min": 1}, equals=3), self.dir)["status"], KEPT)
        self.assertEqual(outcome._end_check(self.term({"min": 1}, equals=4), self.dir)["status"], LOST)

    def test_a_check_with_no_bound_on_its_field_is_compared_with_true_as_before(self):
        t = self.term({"min": 1})
        t["limit"] = {}
        t["acceptance_criteria"][0]["check"] = {"kind": "pattern_in_file", "path": "list.jsonl", "pattern": "2"}
        self.assertEqual(outcome._end_check(t, self.dir)["status"], KEPT)


if __name__ == "__main__":
    unittest.main()
