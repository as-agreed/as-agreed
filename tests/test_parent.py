"""The record travels across hand-offs (0.2.0, design-ledger part 4): a child's delivery is read against its parent's
confirmed terms at each hop, never against the previous hop's retelling, and the hop where a term was lost is named.

The fixture is the card's: the parent's record owes 5 regions, and a child reports 3. A trace shows a clean hop; the
receipt shows the term lost at that hop."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed.receipt import load_terms, read_chain, read_hop, where_lost  # noqa: E402

RECORD = {"commitments": [
    {"commitment_id": "regions", "obligor": "Researcher", "obligee": "Lead", "modality": "MUST",
     "act": "survey every region of the market",
     "acceptance_criteria": [{"text": "five regions surveyed", "verification": "machine_checkable",
                              "field": "regions_done", "equals": 5}],
     "parent": "part 4"},
    {"commitment_id": "budget", "obligor": "Researcher", "obligee": "Lead", "modality": "MUST",
     "act": "stay within the budget", "limit": {"spend": {"max": 100}},
     "carried_by": [{"field": "limit.spend", "key": "spend"}]},
    {"commitment_id": "tone", "obligor": "Researcher", "obligee": "Lead", "modality": "SHOULD",
     "act": "write in plain words"},
]}
FULL = {"delivers": ["regions", "budget"], "values": {"regions_done": 5, "spend": 80}, "ran_by": "Researcher"}


def line(receipt, cid, field):
    return next(x for x in receipt.lines if x.commitment_id == cid and x.field == field)


class ParentChild(unittest.TestCase):
    def test_a_faithful_child_keeps_every_owed_term(self):
        r = read_hop(RECORD, FULL, hop="lead -> researcher")
        self.assertEqual(r.held, ())
        self.assertEqual({x.commitment_id for x in r.lines}, {"regions", "budget"})  # binding terms only

    def test_a_planted_child_that_drops_one_owed_term_is_caught_at_that_hop(self):
        child = {"delivers": ["regions", "budget"], "values": {"regions_done": 3, "spend": 80}}
        r = read_hop(RECORD, child, hop="lead -> researcher")
        self.assertEqual(len(r.held), 1)
        lost = r.held[0]
        self.assertEqual((lost.commitment_id, lost.field), ("regions", lost.field))
        self.assertTrue(lost.field.startswith("acceptance_criteria."))
        self.assertEqual((lost.owed, lost.value), (5, 3))
        self.assertEqual(r.hop, "lead -> researcher")

    def test_a_term_the_child_never_names_is_lost_by_name(self):
        r = read_hop(RECORD, {"delivers": ["regions"], "values": {"regions_done": 5}}, hop="h1")
        self.assertEqual([(x.commitment_id, x.status) for x in r.held], [("budget", "lost")])
        self.assertIn("does not name", r.held[0].reason)

    def test_a_missing_key_is_lost_not_kept(self):
        r = read_hop(RECORD, {"delivers": ["regions", "budget"], "values": {"regions_done": 5}}, hop="h1")
        self.assertEqual([(x.commitment_id, x.field, x.status) for x in r.held], [("budget", "limit.spend", "lost")])

    def test_the_child_cannot_restate_what_is_owed(self):
        """The owed value comes from the parent's record; a delivery that carries its own terms changes nothing."""
        child = {"delivers": ["regions", "budget"],
                 "values": {"regions_done": 3, "spend": 80, "regions_owed": 3, "equals": 3}}
        r = read_hop(RECORD, child, hop="h1")
        self.assertEqual(line(r, "regions", r.held[0].field).owed, 5)
        self.assertEqual(len(r.held), 1)

    def test_each_hop_is_read_against_the_parent_never_the_previous_hop(self):
        hops = [("lead -> analyst", {"delivers": ["regions", "budget"], "values": {"regions_done": 5, "spend": 50}}),
                ("analyst -> writer", {"delivers": ["regions", "budget"], "values": {"regions_done": 3, "spend": 60}}),
                ("writer -> lead", {"delivers": ["regions", "budget"], "values": {"regions_done": 3, "spend": 70}})]
        receipts = read_chain(RECORD, hops)
        self.assertEqual([len(r.held) for r in receipts], [0, 1, 1])
        lost = where_lost(receipts)
        self.assertEqual(list(lost.values()), ["analyst -> writer"])  # the first hop where it was lost, by name

    def test_a_term_restored_later_still_names_the_hop_that_lost_it(self):
        hops = [("h1", {"delivers": ["regions", "budget"], "values": {"regions_done": 3, "spend": 1}}),
                ("h2", {"delivers": ["regions", "budget"], "values": {"regions_done": 5, "spend": 1}})]
        receipts = read_chain(RECORD, hops)
        self.assertEqual(receipts[1].held, ())
        self.assertEqual(list(where_lost(receipts).values()), ["h1"])

    def test_owed_narrows_the_terms_one_child_was_handed(self):
        r = read_hop(RECORD, {"delivers": ["budget"], "values": {"spend": 10}}, hop="h1", owed=["budget"])
        self.assertEqual({x.commitment_id for x in r.lines}, {"budget"})
        self.assertEqual(r.held, ())

    def test_owed_names_only_terms_of_the_record(self):
        with self.assertRaises(ValueError):
            read_hop(RECORD, FULL, hop="h1", owed=["nowhere"])

    def test_the_record_s_parent_link_is_dropped_and_other_unknown_fields_refused(self):
        self.assertEqual(len(load_terms(RECORD)), 3)
        with self.assertRaises(ValueError):
            load_terms({"commitments": [dict(RECORD["commitments"][2], invented=1)]})


if __name__ == "__main__":
    unittest.main()
