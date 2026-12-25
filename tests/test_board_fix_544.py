"""ASAG-544: the Board stops contradicting itself on one screen (the design: orders/ASAG-540/design.md).

T1 (C1): a term whose every comparison read inside what was agreed, proved only by the agent's own words,
never reads "Code could not decide" or "no check measured" — the demo's amount and deadline. A term code
genuinely could not decide (a value in words) keeps today's words.
T2 (C2): one count per page: with no close rows, "What arrived" counts the page's term list, so its
denominator is the lead's; the claim-gate line sits below the drawing; the side text says what the node
numbers count.
T3 (C3): a hold that was sent back and retried is in the seals ("held now 0 · sent back and retried 1"); a
ledger with no hold keeps "held 0".

The fixture is the demo's own ledger (the run `as-agreed demo` writes, 0.4.6): the page in Yuri's
screenshots, the mid-run render with no `end`.
"""
import html
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import band  # noqa: E402

DEMO = ROOT / "tests" / "fixtures" / "demo544.ledger.jsonl"  # named per MANIFEST.in: no file named ledger.jsonl
BAND = ROOT / "tests" / "fixtures" / "band"


def demo_rows():
    return band.read_rows(str(DEMO))


def plain(page):
    """The page as one line of words: tags, styles and the pointing script gone."""
    page = re.sub(r"<style.*?</style>", "", page, flags=re.S)
    page = re.sub(r"<script.*?</script>", "", page, flags=re.S)
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page)))


class C1GradeShownWhereProofIsBelowIt(unittest.TestCase):
    """The page no longer denies what its own drawing shows: compared at every hand-off is said in words."""

    def test_self_reported_terms_read_the_proof_words_never_could_not_decide(self):
        words = plain(band.board_html(demo_rows()))
        self.assertIn("the agent's own words", words)  # the proof words name the proof
        self.assertNotIn("could not decide", words)
        self.assertNotIn("no check measured", words)
        self.assertNotIn("could not compare", words)

    def test_the_drawings_end_word_for_a_compared_term_is_not_proven(self):
        page = band.board_html(demo_rows())
        self.assertIn("Not proven — your read", page)
        self.assertNotIn("Unchecked: your read", page)

    def test_a_term_code_genuinely_could_not_decide_keeps_todays_words(self):
        page = band.board_html(band.read_rows(str(BAND / "unchecked.ledger.jsonl")))
        self.assertIn("Code could not decide; it waits for your read.", page)


class C2OneCountPerPage(unittest.TestCase):
    """Every number with its denominator, and one count of agreed terms on the page."""

    def test_the_outcome_part_counts_the_page_term_list_like_the_lead(self):
        words = plain(band.board_html(demo_rows()))
        counts = re.findall(r"(\d+) of (\d+) agreed terms?", words)
        self.assertEqual(len(counts), 1, counts)     # exactly one "X of N agreed terms" on the page
        self.assertEqual(counts[0], ("0", "2"))      # the page's term list: amount and deadline
        lead = re.search(r"(\d+) of (\d+) terms wait", words)
        self.assertIsNotNone(lead)
        self.assertEqual(lead.group(2), counts[0][1])  # the lead counts the same list

    def test_the_claim_gate_line_sits_below_the_drawing_with_its_noun(self):
        page = band.board_html(demo_rows())
        self.assertGreater(page.index("Claim gate:"), page.index("</svg>"))
        self.assertIn("claim checks", plain(page))

    def test_the_side_text_names_what_the_node_numbers_count(self):
        page = band.board_html(demo_rows())
        self.assertIn("Each number on a node counts agreements", page)


class C3TheHoldThePageNarratesIsInTheCount(unittest.TestCase):
    """"held 0" beside the page's own hold story becomes "held now 0 · sent back and retried N"."""

    def test_a_sent_back_hold_is_in_the_seals(self):
        s = band.state(demo_rows())
        self.assertIn("held now 0 · sent back and retried 1", s["labels"])
        page = band.board_html(demo_rows())
        self.assertIn("held now 0 · sent back and retried 1", page)

    def test_a_ledger_with_no_hold_keeps_held_zero(self):
        s = band.state(band.read_rows(str(BAND / "kept.ledger.jsonl")))
        self.assertIn("held 0", s["labels"])
        self.assertFalse([x for x in s["labels"] if "sent back" in x])


if __name__ == "__main__":
    unittest.main()
