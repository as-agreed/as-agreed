"""ASAG-427 (0.4.2): where the confirmed record names the agent's own words as the agreed grade,
the close honors it, as hold._proven already does, and the row shows that grade. Everything else
stays: an ungraded self-report — the same term without the agreed grade — still reads not proven.

Red first on the released rule (ASAG-439): classify demoted both runs. The deciding line before
the fix: src/as_agreed/outcome.py `_self_graded` → `_route_grade`, which never reads the criterion's
agreed grade (Mika's 08:50 order; the demo run is the 06:25 canon answer's run).
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import band, outcome  # noqa: E402

OWN_WORDS = "the agent's own words"


def record(agreed_grade):
    crit = {"criterion_id": "draft-readable"}
    if agreed_grade:
        crit["grade"] = agreed_grade
        crit["text"] = f"agreed grade: {agreed_grade}. the note reads as a finished draft"
    return {"commitments": [{
        "commitment_id": "draft-note", "act": "draft the note for the supplier",
        "modality": "MUST", "obligor": "main-agent", "obligee": "person",
        "acceptance_criteria": [crit],
    }]}


def receipts():
    return [{"step": "step 1", "decision": "pass", "call": 1, "ts": "2026-12-11T07:00:00Z",
             "receipt": {"lines": [{"commitment_id": "draft-note",
                                    "field": "acceptance_criteria.draft-readable",
                                    "owed": "a finished draft", "value": "the finished draft text",
                                    "status": "kept", "reason": "the delivery carries the draft",
                                    "ran_by": None, "evidence": None}],
                        "grades": [{"commitment_id": "draft-note",
                                    "field": "acceptance_criteria.draft-readable",
                                    "agreed": OWN_WORDS, "found": OWN_WORDS, "status": "met",
                                    "reason": "the record agrees the agent's own words"}]}}]


BINDING = {"steps": [{"binding": {"serves": ["draft-note"]}, "kind": "takes_effect"}]}


class AgreedOwnWordsHonored(unittest.TestCase):

    def test_with_the_agreed_grade_the_close_reads_kept_and_shows_the_grade(self):
        terms = outcome.classify(record(OWN_WORDS), receipts(), binding=BINDING)
        row = terms[0]
        self.assertEqual(row["status"], outcome.KEPT,
                         "the record agrees the agent's own words, so the close honors it")
        self.assertEqual(row.get("grade"), OWN_WORDS, "the row shows the agreed grade")
        self.assertIn("Kept as agreed 1 of 1", outcome.close_line(terms))
        # the receipt page's rows read the same verdict and show the same grade
        rr = band.receipt_rows([], record(OWN_WORDS), end=terms)
        self.assertEqual(rr[0]["verdict"], "kept")
        self.assertEqual(rr[0]["grade"], OWN_WORDS)

    def test_without_the_agreed_grade_the_self_report_still_reads_not_proven(self):
        terms = outcome.classify(record(None), receipts(), binding=BINDING)
        row = terms[0]
        self.assertEqual(row["status"], outcome.NOT_PROVEN)
        self.assertEqual(row.get("reason"), outcome.SELF_ONLY)
        self.assertIn("none finished kept", outcome.close_line(terms))
        rr = band.receipt_rows([], record(None), end=terms)
        self.assertEqual(rr[0]["verdict"], "not_proven")


if __name__ == "__main__":
    unittest.main()
