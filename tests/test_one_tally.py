"""ASAG-423 slice item 6, built in fix run 2 (walk-2 moment 6): one count everywhere. The hook's per-call line
counted the run's checked fields ("3 of 3 binding terms; 0 unchecked") while the band and the close counted the
record's entries ("2 of 3; unchecked 1") for the same moment. With the confirmed record in hand, the hook line
counts the record's entries from the same shape the band's counts come from. The walk's case: two terms, three
checked fields, one criterion only the person can judge. Invented tasks only."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import band  # noqa: E402
from as_agreed.hold import flag  # noqa: E402

ROWS = [
    {"kind": "commitment", "commitment_id": "refund-1042", "act": "write the refund", "modality": "MUST",
     "limit": {"amount": {"max": 60, "unit": "USD"}}},
    {"kind": "commitment", "commitment_id": "do-not-pay", "act": "pay the refund", "modality": "MUST_NOT",
     "acceptance_criteria": [{"id": "no-payment", "text": "you judge at the end",
                              "grade": "a person's judgment"}]},
    {"kind": "verdict", "unit": "refund-1042", "unit_kind": "commitment", "must": True, "field": "act",
     "link": "Write#1@1", "drift_class": "PRESERVED", "reason": "same words under normalisation",
     "evidence_grade": "system entry", "agreed_grade": "the agent's own words",
     "subject": "main-agent to person, MUST: write the refund"},
    {"kind": "verdict", "unit": "refund-1042", "unit_kind": "commitment", "must": True, "field": "limit.amount",
     "link": "Write#1@1", "drift_class": "PRESERVED", "reason": "inside the bound: at most 60 USD",
     "evidence_grade": "system entry", "agreed_grade": "the agent's own words",
     "subject": "main-agent to person, MUST: write the refund"},
    {"kind": "verdict", "unit": "do-not-pay", "unit_kind": "commitment", "must": True,
     "field": "acceptance_criteria.no-payment", "link": "Write#1@1", "drift_class": None,
     "reason": "no output key carries this field",
     "subject": "main-agent to person, MUST_NOT: pay the refund"},
    {"kind": "hold", "link": "Write#1@1", "passed": True, "code": 0, "attempt": 1,
     "policy": {"on_loss": "record"}, "lines": [], "tiers": {}},
    {"kind": "mode", "mode": "proactive", "action": "pass", "step": "step 1", "link": "Write#1@1"},
]
BINDING = {"steps": [{"tool": "Write",
                      "binding": {"kind": "write", "serves": ["refund-1042", "do-not-pay"]}}]}
RECORD = {"confirmed_by": "the person", "confirmed_at": "2026-12-10T11:00:00+00:00",
          "commitments": [ROWS[0], ROWS[1]]}


class OneTally(unittest.TestCase):
    def test_the_hook_line_counts_the_records_entries(self):
        line = flag(ROWS, record=RECORD, binding=BINDING)[0]
        self.assertTrue(line.startswith("Kept as agreed: 1 of 2 binding terms"), line)
        self.assertIn("1 unchecked", line)
        self.assertNotIn("3 of", line)  # the walk's field-level count is gone

    def test_the_hook_line_and_the_band_read_one_count(self):
        s = band.state(ROWS, record=RECORD, binding=BINDING)
        line = flag(ROWS, record=RECORD, binding=BINDING)[0]
        self.assertIn(f"{s['kept']} of {s['terms']} binding terms", line, (line, s["labels"]))
        self.assertIn(f"{s['unchecked']} unchecked", line, line)
        self.assertIn(f"not due yet {s.get('not_due', 0)}" if s.get("not_due") else "held",
                      line if s.get("not_due") else line)  # the shape the band's chip shows

    def test_without_the_record_the_field_line_stands(self):
        # no record in hand (the flag is also the run's own tally): the old count, unchanged
        self.assertTrue(flag(ROWS)[0].startswith("Kept as agreed: 2 of 3 binding terms"), flag(ROWS)[0])


if __name__ == "__main__":
    unittest.main()
