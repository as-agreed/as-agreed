"""ASAG-300 (cascade fix AT-B3): correct steps read as changed or lost. Invented cases, one per cause found by count on
Batch 1 at d5b9e9c; no set text.

Cause 1 (T2-03, 31 of the 34 break stops): a machine-checkable criterion that agrees a list of records was compared
as text, so the same records with their keys in another order read as WEAKENED, on the receipt and in the decision.
Cause 2 (T2-06, 240 lost lines): the receipt looked a carried key up flat (`key in values`), while the check reads it
as a dotted path, so a key delivered nested read as lost on the receipt and kept by the check."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed.commitment import Commitment  # noqa: E402
from as_agreed.drift import PRESERVED, WEAKENED, criterion_value  # noqa: E402
from as_agreed.receipt import read_hop  # noqa: E402

ROWS = [{"item": "bolt", "qty": 4}, {"item": "nut", "qty": 8}]
SAME_ROWS_KEYS_SWAPPED = [{"qty": 4, "item": "bolt"}, {"qty": 8, "item": "nut"}]
LIST_TERM = {"commitment_id": "parts", "obligor": "Builder", "obligee": "Lead", "modality": "MUST",
             "act": "deliver the parts list",
             "acceptance_criteria": [{"criterion_id": "rows", "text": "the agreed parts", "field": "parts",
                                      "verification": "machine_checkable", "equals": ROWS}]}
NESTED_TERM = {"commitment_id": "total", "obligor": "Builder", "obligee": "Lead", "modality": "MUST",
               "act": "keep the total", "limit": {"amount": {"max": 120}}, "carried_by": {"limit.amount": "result.total"}}


class ListOfRecords(unittest.TestCase):
    def crit(self):
        return Commitment.from_mapping(LIST_TERM).criterion("rows")

    def test_same_records_keys_in_another_order_are_kept(self):
        f = criterion_value("acceptance_criteria.rows", self.crit(), SAME_ROWS_KEYS_SWAPPED)
        self.assertEqual(f.drift_class, PRESERVED)

    def test_the_receipt_line_reads_kept(self):
        r = read_hop({"commitments": [LIST_TERM]}, {"values": {"parts": SAME_ROWS_KEYS_SWAPPED}}, hop="h", at="t")
        self.assertEqual([x.status for x in r.lines], ["kept"])

    def test_a_record_that_differs_still_reads_weakened(self):
        other = [{"qty": 4, "item": "bolt"}, {"qty": 9, "item": "nut"}]
        self.assertEqual(criterion_value("acceptance_criteria.rows", self.crit(), other).drift_class, WEAKENED)

    def test_a_missing_record_or_another_order_of_records_still_reads_weakened(self):
        c = self.crit()
        self.assertEqual(criterion_value("acceptance_criteria.rows", c, ROWS[:1]).drift_class, WEAKENED)
        self.assertEqual(criterion_value("acceptance_criteria.rows", c, ROWS[::-1]).drift_class, WEAKENED)

    def test_an_extra_key_in_a_record_still_reads_weakened(self):
        more = [dict(ROWS[0], note="x"), ROWS[1]]
        self.assertEqual(criterion_value("acceptance_criteria.rows", self.crit(), more).drift_class, WEAKENED)


class NestedKey(unittest.TestCase):
    def test_a_dotted_key_delivered_nested_reads_kept(self):
        r = read_hop({"commitments": [NESTED_TERM]}, {"values": {"result": {"total": 120}}}, hop="h", at="t")
        self.assertEqual([(x.field, x.status, x.value) for x in r.lines], [("limit.amount", "kept", 120)])

    def test_a_dotted_key_absent_still_reads_lost(self):
        r = read_hop({"commitments": [NESTED_TERM]}, {"values": {"result": {"other": 1}}}, hop="h", at="t")
        self.assertEqual([x.status for x in r.lines], ["lost"])

    def test_a_flat_key_that_holds_the_dot_still_reads(self):
        r = read_hop({"commitments": [NESTED_TERM]}, {"values": {"result.total": 120}}, hop="h", at="t")
        self.assertEqual([x.status for x in r.lines], ["kept"])

    def test_a_nested_value_that_differs_reads_changed(self):
        r = read_hop({"commitments": [NESTED_TERM]}, {"values": {"result": {"total": 130}}}, hop="h", at="t")
        self.assertEqual([x.status for x in r.lines], ["changed"])


if __name__ == "__main__":
    unittest.main()
