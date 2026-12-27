"""ASAG-496 (X91, H83), closed dead: two named states ("check not done", "no evidence of a check") were read
no better than today's single "not proven" — reader study 2026-12-18, 3 blind readers, 14 fixed questions per
wording: old 35/42 right, new 37/42, paired exact McNemar b=5 c=7 p=0.774 — so by the registered bar the
receipt keeps today's single word, and these tests pin that it does. What the study did change, and what stays
changed: the Board's close headline and mid-run "Your move" no longer say "code could not compare" where code
did compare and only independent evidence is missing — a factual fix registered beside the study, red-first.
Every order and value below is invented."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from as_agreed import band  # noqa: E402
from test_band import rows  # noqa: E402

FORGED = ("the evidence file checks.jsonl was written inside this run by the session whose work it verifies, "
          "so the check is not independent evidence (verification_not_evidenced)")
SELF_MARK = ("the only evidence is the agent's own mark 'qualified' of its own conclusion; nothing has measured it "
             "(filed_without_independent_verification)")


def fx(rs):
    """One invented receipt around these rows, as the close would build it."""
    return {"example": True, "order": "Quarterly report with a checked summary (invented)",
            "confirmed": "2026-12-18 09:00", "confirmed_by": "the person who gave the order",
            "built": "2026-12-18 11:00 UTC", "version": "0.4.5", "calls": 2, "fingerprint": "0" * 12,
            "rows": list(rs)}


def row(reason):
    return {"term": "Every figure has its source", "agreed": "each figure cites a row of sources.csv",
            "arrived": "the agent says all 23 do", "call": 3, "grade": "self", "verdict": "not_proven",
            "reason": reason}


class BoardHeadline(unittest.TestCase):
    """H83's second clause, kept and taken further by ASAG-544 (C1): where code did compare and only independent
    evidence is missing, the page says the proof — the agent's own words — never "code could not compare"."""

    def test_self_worded_waits_name_the_proof(self):
        # "kept": both waits are values the agent reported about itself, compared at every step
        html = band.board_html(rows("kept"))
        self.assertNotIn("code could not compare", html)
        self.assertNotIn("no check measured", html)
        self.assertIn("the agent&#x27;s own words", html)
        # "unchecked": the amount in words code genuinely could not decide keeps today's words
        html = band.board_html(rows("unchecked"))
        self.assertNotIn("code could not compare", html)
        self.assertIn("Code could not decide", html)


class ReceiptKeepsTodaysWord(unittest.TestCase):
    """X91 closed dead: the single "not proven" stays on the receipt surfaces — chip, Result cell, sub-line —
    whatever the reason underneath; the two named states are not shipped."""

    def test_the_chip_and_cell_keep_the_single_word(self):
        page = band.receipt_page(fx([row(FORGED), dict(row(SELF_MARK), term="Summary names its sources")]))
        self.assertIn("Not proven 2", page)
        self.assertIn(">not proven</span>", page)
        self.assertIn("2 not proven", page)
        self.assertNotIn("check not done", page)
        self.assertNotIn("no evidence of a check", page)

    def test_the_share_card_legend_keeps_the_single_word(self):
        card = band.receipt_card(fx([row(SELF_MARK)]))
        self.assertIn("Not proven 1", card)
        self.assertNotIn("check not done", card)
