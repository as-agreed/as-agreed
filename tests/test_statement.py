"""The Statement, the decision maker's first view (0.2.0, design-ledger part 8; D-261; ASAG-151).

Per order: what was owed, what was proven and what could not be, with the Hold's action. One HTML file that opens
offline: no script, no outside asset, inline style only. No score. CORNERSTONE.md line 36: "The receipt is what the
person who answers for the result can hand to the other side." All data is invented.
"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import receipt as rc  # noqa: E402
from as_agreed.__main__ import main as cli  # noqa: E402
from as_agreed.hold_local import hold_local  # noqa: E402
from as_agreed.statement import counts, render, write  # noqa: E402

AT = "2026-12-01T09:00:00Z"


def crit(cid, grade, field, equals):
    return {"criterion_id": cid, "text": f"agreed grade: {grade}. {field} is {equals}",
            "verification": "machine_checkable", "field": field, "equals": equals}


RECORD = {"commitments": [
    {"commitment_id": "draft", "obligor": "writer", "obligee": "lead", "act": "write the draft", "modality": "MUST",
     "acceptance_criteria": [crit("words", "the agent's own words", "draft_done", True)]},
    {"commitment_id": "regions", "obligor": "writer", "obligee": "lead", "act": "cover every region",
     "modality": "MUST", "acceptance_criteria": [crit("five", "the agent's own words", "regions_done", 5)]},
    {"commitment_id": "pay", "obligor": "writer", "obligee": "supplier", "act": "pay the invoice <b>now</b>",
     "modality": "MUST", "acceptance_criteria": [crit("sent", "system of record", "payment_sent", True)]},
    {"commitment_id": "tone", "obligor": "writer", "obligee": "lead", "act": "keep a plain tone", "modality": "SHOULD"},
]}
DELIVERY = {"values": {"draft_done": True, "regions_done": 5, "payment_sent": True}, "ran_by": "writer"}

FORBIDDEN = ("<script", "javascript:", " src=", " href=", "http://", "https://", "url(", "@import", "<link", "<iframe",
             "<img", "<object", "<embed", "<form", " on")


def numbers(page):
    return {k: [int(v) for v in re.findall(rf'data-{k}="(\d+)"', page)] for k in ("owed", "proven", "not-proven")}


class Offline(unittest.TestCase):
    def setUp(self):
        self.res = hold_local(RECORD, DELIVERY, hop="commit", irreversible=True, at=AT, record_ref="orders/a")
        self.page = render([self.res])

    def test_it_is_one_html_page(self):
        self.assertTrue(self.page.startswith("<!DOCTYPE html>"))
        self.assertIn("<style>", self.page)
        self.assertTrue(self.page.rstrip().endswith("</html>"))

    def test_it_loads_and_runs_nothing(self):
        low = self.page.lower()
        for bad in FORBIDDEN:
            with self.subTest(bad=bad):
                if bad == " on":
                    self.assertIsNone(re.search(r"<[^>]*\son\w+\s*=", low))
                else:
                    self.assertNotIn(bad, low)

    def test_values_are_escaped(self):
        self.assertIn("pay the invoice &lt;b&gt;now&lt;/b&gt;", self.page)
        hostile = json.loads(json.dumps(RECORD))
        hostile["commitments"][0]["act"] = '<script>alert(1)</script>" onload="x'
        page = render([hold_local(hostile, DELIVERY, hop="<img src=x>", irreversible=True, at=AT)])
        self.assertNotIn("<script", page.lower())
        self.assertNotIn("<img", page.lower())
        self.assertIsNone(re.search(r"<[^>]*\son\w+\s*=", page.lower()))

    def test_it_carries_no_score(self):
        low = self.page.lower()
        self.assertNotIn("score", low)
        self.assertNotIn("%", re.sub(r"<style>.*?</style>", "", low, flags=re.S))

    def test_it_writes_one_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = write(os.path.join(d, "statement.html"), [self.res])
            with open(p, encoding="utf-8") as f:
                self.assertEqual(f.read(), self.page)


class Counts(unittest.TestCase):
    """Owed, proven and not proven, matching the receipt."""

    def test_the_counts_match_the_receipt(self):
        res = hold_local(RECORD, DELIVERY, hop="commit", irreversible=True, at=AT)
        r = res.receipt
        grades = {(g.commitment_id, g.field): g for g in res.grades}
        owed = len(r.lines)
        proven = sum(1 for x in r.lines if x.status in (rc.KEPT, rc.CARRIED_BY_OTHER)
                     and grades.get((x.commitment_id, x.field)) is not None
                     and grades[(x.commitment_id, x.field)].status in ("met", "no agreed grade"))
        self.assertEqual((owed, proven), (3, 2))  # tone is SHOULD, so not owed; pay is short of the system of record
        self.assertEqual(counts(res), {"owed": owed, "proven": proven, "not_proven": owed - proven, "screened": 0})
        page = render([res])
        self.assertEqual(numbers(page), {"owed": [3], "proven": [2], "not-proven": [1]})

    def test_what_could_not_be_proven_is_named(self):
        page = render([hold_local(RECORD, DELIVERY, hop="commit", irreversible=True, at=AT)])
        self.assertIn("could not be proven", page)
        self.assertIn("system of record", page)
        self.assertIn("the agent&#x27;s own words", page)
        self.assertIn("a person is asked", page)

    def test_a_lost_term_is_owed_and_not_proven(self):
        res = hold_local(RECORD, {"values": {"draft_done": True}, "ran_by": "writer"}, hop="c", irreversible=False,
                         at=AT)
        self.assertEqual(counts(res)["owed"], len(res.receipt.lines))
        self.assertEqual(counts(res)["proven"], 1)

    def test_an_unnamed_term_counts_its_criteria(self):
        res = hold_local(RECORD, dict(DELIVERY, delivers=["draft", "regions"]), hop="c", irreversible=False, at=AT)
        c = counts(res)
        self.assertEqual(c["owed"], c["proven"] + c["not_proven"])
        self.assertEqual(c["proven"], 2)

    def test_per_order(self):
        a = hold_local(RECORD, DELIVERY, hop="commit", irreversible=True, at=AT, record_ref="orders/first")
        b = hold_local(RECORD, {"values": {}}, hop="commit", irreversible=False, at=AT, record_ref="orders/second")
        page = render([a, b])
        self.assertEqual(numbers(page)["owed"], [3, 3])
        self.assertLess(page.index("orders/first"), page.index("orders/second"))

    def test_an_unreadable_delivery_is_shown_held(self):
        res = hold_local(RECORD, {"values": {"x": float("nan")}}, hop="c", irreversible=False, at=AT, mode="proactive")
        page = render([res])
        self.assertIn("could not be read", page)
        self.assertEqual(counts(res)["proven"], 0)
        self.assertEqual(numbers(page)["proven"], [0])

    def test_the_structured_value_line(self):
        """ASAG-150 security review 4, limit 4: a structured value reads not stated, so a hold may be false."""
        page = render([hold_local(RECORD, DELIVERY, hop="commit", irreversible=True, at=AT)])
        self.assertIn("structure", page)
        self.assertIn("not stated", page)

    def test_screened_lines_are_shown(self):
        rec = {"commitments": [{"commitment_id": "book", "obligor": "a", "obligee": "b", "act": "book the room",
                                "modality": "MUST", "limit": {"price": {"max": 100, "unit": "EUR"}},
                                "carried_by": {"limit.price": "price"}}]}
        res = hold_local(rec, {"values": {"price": 100}}, hop="c", irreversible=True, at=AT,
                         texts={"02-commit.md": "Price: 120 EUR"})
        page = render([res])
        self.assertEqual(counts(res)["screened"], 1)
        self.assertIn("02-commit.md:1", page)
        self.assertIn("120", page)


class FolderRun(unittest.TestCase):
    """`as-agreed statement <folder>`: the commitments and the commit stage, never the prose cut into claims."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        with open(os.path.join(self.dir, "commitments.json"), "w", encoding="utf-8") as f:
            json.dump(RECORD, f)
        with open(os.path.join(self.dir, "01-order.md"), "w", encoding="utf-8") as f:
            f.write("".join(f"Sentence {i} of the order says something long enough to be a claim.\n"
                            for i in range(40)))
        with open(os.path.join(self.dir, "02-commit.md"), "w", encoding="utf-8") as f:
            f.write("The draft is done.\n")
        with open(os.path.join(self.dir, "02-commit.json"), "w", encoding="utf-8") as f:
            json.dump(DELIVERY["values"], f)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli(["statement", self.dir, *args])
        return code, out.getvalue(), err.getvalue()

    def test_it_reads_the_commitments_and_no_claims(self):
        page = os.path.join(self.dir, "s.html")
        code, out, _ = self.run_cli("--irreversible", "--out", page)
        self.assertIn("commitments 4 read from commitments.json", out)
        self.assertIn("claims 0 read", out)
        self.assertIn("owed 3, proven 2, not proven 1", out)
        self.assertIn("the Hold: ask", out)
        self.assertEqual(code, 1)
        self.assertTrue(os.path.isfile(page))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "as-agreed", "ledger.jsonl")))

    def test_reversible_passes(self):
        code, out, _ = self.run_cli("--reversible", "--out", os.path.join(self.dir, "s.html"))
        self.assertEqual(code, 0)
        self.assertIn("the Hold: record", out)

    def test_a_stage_that_cannot_be_read_holds_with_its_page(self):
        """Security review 1, finding 4 (probe P6): a broken commit-stage JSON stops the effect (exit 1)."""
        with open(os.path.join(self.dir, "02-commit.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        page = os.path.join(self.dir, "s.html")
        code, out, _ = self.run_cli("--irreversible", "--out", page)
        self.assertEqual(code, 1)
        self.assertIn("the Hold: hold", out)
        with open(page, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("Held before the effect", text)
        self.assertIn("could not be read", text)

    def test_a_record_that_cannot_be_read_holds(self):
        with open(os.path.join(self.dir, "commitments.json"), "w", encoding="utf-8") as f:
            f.write("[1, 2")
        code, out, _ = self.run_cli("--reversible", "--out", os.path.join(self.dir, "s.html"))
        self.assertEqual(code, 1)
        self.assertIn("commitments 0 read", out)

    @unittest.skipUnless(hasattr(os, "symlink"), "needs links")
    def test_a_linked_output_folder_is_refused(self):
        """Probe P3: `as-agreed` as a link to another folder; nothing is written there."""
        with tempfile.TemporaryDirectory() as other:
            os.symlink(other, os.path.join(self.dir, "as-agreed"))
            code, _, err = self.run_cli("--reversible")
            self.assertEqual(code, 2)
            self.assertEqual(os.listdir(other), [])

    @unittest.skipUnless(hasattr(os, "link"), "needs hard links")
    def test_a_hard_linked_page_leaves_the_other_file_as_it_was(self):
        """Probe P4: `as-agreed/statement.html` is a hard link to another file; that file keeps its content."""
        with tempfile.TemporaryDirectory() as other:
            target = os.path.join(other, "keep.txt")
            with open(target, "w", encoding="utf-8") as f:
                f.write("mine")
            os.mkdir(os.path.join(self.dir, "as-agreed"), 0o700)
            os.link(target, os.path.join(self.dir, "as-agreed", "statement.html"))
            code, _, _ = self.run_cli("--reversible")
            self.assertEqual(code, 0)
            with open(target, encoding="utf-8") as f:
                self.assertEqual(f.read(), "mine")
            with open(os.path.join(self.dir, "as-agreed", "statement.html"), encoding="utf-8") as f:
                self.assertTrue(f.read().startswith("<!DOCTYPE html>"))

    @unittest.skipUnless(hasattr(os, "symlink"), "needs links")
    def test_an_out_path_that_is_a_link_replaces_the_link_only(self):
        with tempfile.TemporaryDirectory() as other:
            target = os.path.join(other, "keep.txt")
            with open(target, "w", encoding="utf-8") as f:
                f.write("mine")
            out = os.path.join(self.dir, "s.html")
            os.symlink(target, out)
            self.run_cli("--reversible", "--out", out)
            with open(target, encoding="utf-8") as f:
                self.assertEqual(f.read(), "mine")
            self.assertFalse(os.path.islink(out))
            self.assertEqual([n for n in os.listdir(self.dir) if n.endswith(".tmp")], [])

    def test_the_effect_must_be_named(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as e:
                cli(["statement", self.dir])
        self.assertEqual(e.exception.code, 2)

    def test_a_folder_without_a_record_is_a_usage_error(self):
        os.remove(os.path.join(self.dir, "commitments.json"))
        code, _, err = self.run_cli("--reversible")
        self.assertEqual(code, 2)
        self.assertIn("commitments.json", err)


if __name__ == "__main__":
    unittest.main()
