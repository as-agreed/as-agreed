"""Reviewer's send-back tests for ASAG-327 (invented orders), send-back 1 of 5babe8a, copied from the review comment;
the last class holds the review's note 1."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from as_agreed import approved as a  # noqa: E402
from as_agreed.capture import shows_alone  # noqa: E402


class CoveredMustNotHideAMissingTerm(unittest.TestCase):
    def test_a_payment_limit_is_not_covered_by_a_row_count(self):
        kept = a.items([{"kind": "prompt", "text": "Never pay more than 500 to any supplier.", "time": "1"}])
        rec = {"commitments": [
            {"commitment_id": "rows", "act": "export supplier list", "said": "supplier list", "limit": {"max": 500}},
            {"commitment_id": "x", "act": "pay invoice", "said": "pay"}]}
        missing, covered, gone = a.sort(rec, kept)
        self.assertEqual([i.text for i in missing], ["Never pay more than 500 to any supplier."])


class ReplacedNeedsTheSameNumberChanged(unittest.TestCase):
    def test_an_unrelated_later_number_does_not_replace(self):
        kept = a.items([{"kind": "prompt", "text": "Send 3 reports to the finance team.", "time": "1"},
                        {"kind": "prompt", "text": "The finance export has 12 rows.", "time": "2"}])
        rec = {"commitments": [{"commitment_id": "c1", "act": "write summary", "said": "write a summary"}]}
        missing, covered, gone = a.sort(rec, kept)
        self.assertIn("Send 3 reports to the finance team.", [i.text for i in missing])


class NumberWithItsWords(unittest.TestCase):
    def test_a_year_no_term_counts_stays_missing(self):
        kept = a.items([{"kind": "prompt", "text": "Конференции 2027 года: подача до 2027-02-15.", "time": "1"}])
        rec = {"commitments": [
            {"commitment_id": "count", "act": "at most 10 conferences", "said": {"act": "конференций"},
             "limit": {"count": {"max": 10}}},
            {"commitment_id": "deadline", "act": "submission until 2027-02-15", "said": {"x": "подача"},
             "deadline": "2027-02-15"}]}
        missing, covered, gone = a.sort(rec, kept)
        self.assertEqual(len(missing), 1)

    def test_more_than_reads_by_its_negation(self):
        self.assertEqual(a._directions("Never pay more than 500"), {"max"})
        self.assertEqual(a._directions("Find more than 5 sources"), {"min"})
        self.assertEqual(a._directions("Нельзя тратить больше 500"), {"max"})


class ShowAloneTakesNoSubstitution(unittest.TestCase):
    def test_a_substitution_inside_double_quotes_is_not_alone(self):
        for command in ('as-agreed show "$(touch x)"', 'cd "$(touch x)" && as-agreed show', 'as-agreed show "`touch x`"'):
            self.assertFalse(shows_alone({"command": command}), command)
        self.assertTrue(shows_alone({"command": "cd 'my folder' && as-agreed show"}))


if __name__ == "__main__":
    unittest.main()
