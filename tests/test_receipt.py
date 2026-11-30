"""The receipt per hand-off (0.2.0, design-ledger part 5): each owed term's value, its evidence pointer and its evidence
grade, and the commitment it delivers (S2d findings 3 and 4). The parties, the act and the modality are read from the
record, never asked again of the hop, so they are never UNDECLARED on a receipt."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed.receipt import GRADES, Evidence, Receipt, read_hop  # noqa: E402

AT = "2026-11-30T16:00:00Z"
RECORD = {"commitments": [
    {"commitment_id": "regions", "obligor": "Researcher", "obligee": "Lead", "modality": "MUST",
     "act": "survey every region",
     "acceptance_criteria": [{"criterion_id": "five", "text": "five regions surveyed",
                              "verification": "machine_checkable", "field": "regions_done", "equals": 5},
                             {"criterion_id": "read", "text": "agreed grade: a person's judgment. the lead read it",
                              "verification": "human_judged"}]},
    {"commitment_id": "scope", "obligor": "Researcher", "obligee": "Lead", "modality": "MUST",
     "act": "keep to the scope", "limit": {"region_list": "Europe only"}},
]}
EVIDENCE = {"regions_done": {"grade": "tool result", "pointer": "out/regions.json:1", "judged_by": "Researcher",
                             "at": AT},
            "read": {"grade": "a person's judgment", "pointer": "comment 01a2", "judged_by": "Lead", "at": AT}}
DELIVERY = {"delivers": ["regions", "scope"], "values": {"regions_done": 5}, "evidence": EVIDENCE,
            "ran_by": "Researcher"}


class ReceiptLines(unittest.TestCase):
    def setUp(self):
        self.r = read_hop(RECORD, DELIVERY, hop="lead -> researcher", record_ref="orders/x/commitments.json@abc",
                          at=AT)

    def line(self, cid, field):
        return next(x for x in self.r.lines if x.commitment_id == cid and x.field == field)

    def test_each_line_names_the_commitment_it_delivers(self):
        self.assertEqual(sorted({x.commitment_id for x in self.r.lines}), ["regions", "scope"])
        self.assertEqual(self.r.delivers, ("regions", "scope"))

    def test_a_keyed_line_carries_value_evidence_pointer_and_grade(self):
        x = self.line("regions", "acceptance_criteria.five")
        self.assertEqual((x.owed, x.value, x.status), (5, 5, "kept"))
        self.assertEqual(x.evidence, Evidence("tool result", "out/regions.json:1", "Researcher", AT))

    def test_a_person_s_judgment_has_an_evidence_form(self):
        """S2d finding 4: who judged, where it is recorded, when."""
        x = self.line("regions", "acceptance_criteria.read")
        self.assertEqual(x.status, "kept")
        self.assertEqual((x.evidence.grade, x.evidence.judged_by, x.evidence.pointer),
                         ("a person's judgment", "Lead", "comment 01a2"))

    def test_a_judgment_with_no_evidence_is_unchecked_not_kept(self):
        r = read_hop(RECORD, dict(DELIVERY, evidence={}), hop="h", at=AT)
        x = next(x for x in r.lines if x.field == "acceptance_criteria.read")
        self.assertEqual((x.status, x.evidence), ("unchecked", None))

    def test_a_field_no_key_carries_is_unchecked_and_says_so(self):
        x = self.line("scope", "limit.region_list")
        self.assertEqual(x.status, "unchecked")
        self.assertIn("no key", x.reason)

    def test_parties_act_and_modality_come_from_the_record(self):
        counts = self.r.counts()
        self.assertEqual(counts["from_record"], 8)  # 2 terms x obligor, obligee, act, modality
        self.assertEqual(counts["undeclared"], 1)   # the untyped limit only
        self.assertEqual(counts["fields"], 11)
        self.assertEqual(self.r.obligors, {"regions": "Researcher", "scope": "Researcher"})

    def test_the_receipt_names_its_hop_and_record(self):
        self.assertEqual((self.r.hop, self.r.record_ref, self.r.at), ("lead -> researcher",
                                                                       "orders/x/commitments.json@abc", AT))

    def test_an_unknown_grade_is_refused(self):
        bad = dict(DELIVERY, evidence={"regions_done": dict(EVIDENCE["regions_done"], grade="vibes")})
        with self.assertRaises(ValueError):
            read_hop(RECORD, bad, hop="h", at=AT)
        self.assertEqual(GRADES[0], "system of record")

    def test_the_receipt_round_trips_and_its_id_is_its_content(self):
        d = self.r.to_dict()
        self.assertEqual(Receipt.from_dict(json.loads(json.dumps(d))), self.r)
        self.assertRegex(self.r.receipt_id, r"^[0-9a-f]{16}$")
        other = read_hop(RECORD, dict(DELIVERY, values={"regions_done": 4}), hop="lead -> researcher",
                         record_ref="orders/x/commitments.json@abc", at=AT)
        self.assertNotEqual(other.receipt_id, self.r.receipt_id)

    def test_write_puts_the_receipt_beside_the_record(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.r.write(d)
            self.assertEqual(Path(path).name, f"{self.r.receipt_id}.json")
            self.assertEqual(Path(path).parent.name, "receipts")
            self.assertEqual(Receipt.from_dict(json.loads(Path(path).read_text(encoding="utf-8"))), self.r)

    def test_an_unknown_delivery_key_is_refused(self):
        with self.assertRaises(ValueError):
            read_hop(RECORD, dict(DELIVERY, delivered=["regions"]), hop="h", at=AT)


if __name__ == "__main__":
    unittest.main()
