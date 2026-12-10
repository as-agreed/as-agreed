"""ASAG-427 (0.4.1 item 1): one count on every surface.

For the Tester's two walked runs (fixtures copied from as-agreed-wt/walk-469 per Mika's 14:05 order), the
Board headline, each term's proof label, the drawing, the band, the close line, the run report and the hook
line give the same verdict per term and the same count. The rule that decides is the engine's, not a
surface's: an ungraded self-report is never kept; a file term is checked against the file on disk where the
record names the file. Both walk records name no record check, so the honest count is zero kept — the Board
already read it that way; this file pins the close line, the drawing, the band, the run report and the hook
line to the same number.
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import band, outcome  # noqa: E402
from as_agreed.hold import flag  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "walk469"


def load(run, name):
    return json.loads((FIX / run / f"{name}.json").read_text(encoding="utf-8"))


def rows(run):
    return band.read_rows(str(FIX / run / "ledger.jsonl"))


def receipts(run):
    return band.read_rows(str(FIX / run / "receipts.jsonl"))


class OneCountOnTheTestersRuns(unittest.TestCase):
    """Every surface reads the same kept count for the same run."""

    def test_one_term_run_reads_zero_kept_everywhere(self):
        run = "one-term"
        rec, bnd = load(run, "record"), load(run, "binding")
        r = rows(run)
        terms = outcome.classify(rec, receipts(run), binding=bnd)
        kept = sum(1 for t in terms if t["status"] == outcome.KEPT)
        n = len(terms)
        self.assertEqual((kept, n), (0, 1), "an ungraded self-report never keeps")
        # the close line and the statement's headline read the same count
        self.assertIn("none finished kept", outcome.close_line(terms))
        page = "".join(outcome.body(rec, terms, receipts(run), top="h3"))
        self.assertIn('data-kept="0"', page)
        self.assertIn("0 of 1 term arrived as agreed", page)
        # the receipt page's rows and its headline read the same count
        rr = band.receipt_rows(r, rec, end=terms)
        self.assertEqual(sum(1 for x in rr if x["verdict"] == "kept"), 0)
        # the band's own tally reads the same count
        s = band.state(r, record=rec, binding=bnd, end=terms)
        self.assertEqual(s["kept"], 0)
        # the hook line at the write reads the same count
        self.assertIn("Kept as agreed: 0 of", flag(r)[0])

    def test_five_term_run_reads_zero_kept_everywhere(self):
        run = "five-term"
        rec, bnd = load(run, "record"), load(run, "binding")
        r = rows(run)
        terms = outcome.classify(rec, receipts(run), binding=bnd)
        kept = sum(1 for t in terms if t["status"] == outcome.KEPT)
        n = len(terms)
        self.assertEqual((kept, n), (0, 5), "the three limit fields are self-reports; the two must-nots wait for the person")
        self.assertIn("none finished kept", outcome.close_line(terms))
        page = "".join(outcome.body(rec, terms, receipts(run), top="h3"))
        self.assertIn('data-kept="0"', page)
        self.assertIn("0 of 5 terms arrived as agreed", page)
        self.assertNotIn("3 of 5 terms arrived as agreed", page)
        rr = band.receipt_rows(r, rec, end=terms)
        self.assertEqual(sum(1 for x in rr if x["verdict"] == "kept"), 0)
        s = band.state(r, record=rec, binding=bnd, end=terms)
        self.assertEqual(s["kept"], 0)
        self.assertIn("Kept as agreed: 0 of", flag(r)[0])


class BoardAgainstBand(unittest.TestCase):
    """ASAG-439: the Board's headline, its proof labels and its drawing's end column say what the band, the close
    line and the hook line say, for the same run (the Tester's walk of 469d137, moments 6 and 9)."""

    def check(self, run, n):
        import re
        rec, bnd = load(run, "record"), load(run, "binding")
        r = rows(run)
        terms = outcome.classify(rec, receipts(run), binding=bnd)
        kept = sum(1 for t in terms if t["status"] == outcome.KEPT)
        s = band.state(r, record=rec, binding=bnd, end=terms)
        page = band.board_html(r, record=rec, binding=bnd, end=terms)
        self.assertEqual((s["kept"], s["terms"]), (kept, n))
        self.assertIn(f"<h1>{kept} of {n} agreed terms arrived as agreed.</h1>", page)
        self.assertEqual(page.count('<span class="word kept">'), kept)  # each term's proof label
        big = re.search(r'<p class="big"><span class="ok">(?:All )?(\d+)(?: of (\d+))?</span>', page)
        self.assertEqual(big.group(2) or big.group(1), str(n), "What this means for you counts terms, not fields")
        ends = re.findall(r'class="nl ok"[^>]*>Kept as agreed (\d+)</text>', page)  # the drawing's end column
        self.assertEqual(sum(int(x) for x in ends), kept, ends)
        self.assertIn(f"Kept as agreed: {kept} of {n} binding terms", flag(r, record=rec, binding=bnd)[0])
        line = outcome.close_line(terms)
        self.assertIn(f"Kept as agreed {kept} of {n}" if kept else "none finished kept", line)

    def test_moment_9_the_one_term_run_after_its_one_write(self):
        self.check("one-term-m9", 1)  # the run as the Tester saw it at moment 9: one write, 60 USD, all fields in bound

    def test_the_one_term_run_after_the_refused_change(self):
        self.check("one-term", 1)

    def test_moment_6_the_five_term_run(self):
        self.check("five-term", 5)


if __name__ == "__main__":
    unittest.main()
