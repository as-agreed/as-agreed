"""ASAG-443 item 8 (Mika, 16:00 UTC): after a refusal, every surface names the hold.

The Tester's four-term walk of `582c70f` (copied read-only from `as-agreed-wt/walk-582/t1`): the agent wrote the
agreed 60, then tried 95 against "at most 60"; the hold stopped it and the person answered No; the file holds 60.
ASAG-441 made the Board and the Statement tell that truth ("Kept after a hold · 1", the waiting term named). The
other three surfaces still lied: the band said "held 0" and never named the hold, the close said "Kept as agreed
3 of 4" bare, and the run report's headline carried no hold while its move block said "Nothing waits on you" —
though the band said "1 term waits for your read" and the Board listed the read. Each case here asserts the one
hold count and the one waiting list on all five surfaces.
"""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import band, outcome, runreport  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "walk582" / "four-term"
TERM = "do not pay the refund"


def load(name):
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


class HoldNamedEverywhere(unittest.TestCase):
    """The Tester's refused-95 four-term run: 3 terms kept, one of them only after the hold; the MUST_NOT read
    waits for the person."""

    def setUp(self):
        self.rec, self.bnd = load("record"), load("binding")
        self.rows = band.read_rows(str(FIX / "ledger.jsonl"))
        self.rc = band.read_rows(str(FIX / "receipts.jsonl"))  # the person's No is already in the receipts
        self.terms = outcome.classify(self.rec, self.rc, binding=self.bnd, root=str(FIX / "proj"))
        self.page = band.board_html(self.rows, record=self.rec, binding=self.bnd, end=self.terms)
        self.state = band.state(self.rows, record=self.rec, binding=self.bnd, end=self.terms)
        self.close = outcome.close_line(self.terms)
        self.report = runreport.report_html(self.rec, self.terms, self.rc, ledger=self.rows,
                                            root=str(FIX / "proj"))
        self.statement = outcome.render(self.rec, self.terms, self.rc)
        self.move = self.report[self.report.index("Your move"):]
        self.board_move = self.page[self.page.index('<h2 class="move">'):]

    def test_the_rows_behind_the_surfaces_read_one_hold(self):
        (max60, exactly, customer, pay) = self.terms
        self.assertEqual([(t["status"], bool(t.get("after_hold"))) for t in (max60, exactly, customer, pay)],
                         [("kept", True), ("kept", False), ("kept", False), ("not proven", False)])
        rows = band.receipt_rows(self.rows, self.rec, binding=self.bnd, end=self.terms)
        self.assertEqual(sum(1 for r in rows if r["verdict"] == "kept" and r["after_hold"]), 1)
        self.assertEqual([r["verdict"] for r in rows], ["kept", "kept", "kept", "not_proven"])

    def test_the_board_and_statement_are_the_reference(self):
        self.assertIn("Kept after a hold · 1", self.page)
        self.assertIn(TERM, self.board_move.lower())  # the Board's What-waits-on-you names the read
        self.assertIn("1 of them only because a hold stopped a step", self.statement)
        self.assertIn(TERM, self.statement.lower().split("not proven, so this page cannot say")[1])

    def test_the_band_names_the_hold_and_the_waiting_term(self):
        self.assertTrue(any("kept after a hold 1" in x for x in self.state["labels"]),
                        f"the band's labels name no hold: {self.state['labels']}")
        self.assertIn("1 term waits for your read", self.state["why"])
        self.assertIn(TERM, self.state["why"])

    def test_the_close_counts_the_hold(self):
        self.assertEqual(self.close, "Done. Kept as agreed 3 of 4, 1 after a hold.")

    def test_the_report_names_the_hold_and_lists_the_same_waiting_term(self):
        head = re.findall(r'<p class="status">([^<]*)', self.report)[0]
        self.assertIn("1 after a hold", head, f"the report's headline names no hold: {head}")
        self.assertIn(TERM, self.move.lower())
        self.assertNotIn("Nothing waits on you", self.move,
                         "the report says nothing waits while the band says 1 term waits for your read")

    def test_one_hold_count_and_one_waiting_list_on_all_five_surfaces(self):
        for page, where in ((self.page, "Board"), (self.statement, "Statement")):
            self.assertNotIn("Kept after a hold · 2", page, where)
            self.assertNotIn("2 of them only because a hold stopped", page, where)
        for x in (self.state["why"], self.board_move, self.move,
                  self.statement.split("Not proven, so this page cannot say")[1]):
            self.assertIn(TERM, x.lower())
        self.assertEqual(self.state["held"], 0)
        self.assertIn('data-held="0"', self.report)
        self.assertIn('data-held="0"', self.statement)


if __name__ == "__main__":
    unittest.main()
