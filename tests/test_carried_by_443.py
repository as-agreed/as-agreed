"""ASAG-443 item 7 (must): the disk check at the close looks up the key the record names under `carried_by`,
not the term's own name. On the Tester's 1-term run of the 0.4.0 walk of `582c70f` (copied from
`as-agreed-wt/walk-582/t2`, 0 differences against the installed source), the record carries `limit.customer`
by `customer_id`; the file holds the agreed value under `customer_id`; until this fix the term read "not
proven · only the agent's own words" though the write was right (Tester, ASAG-430, 15:56 UTC; names differed
in 1 of 7 records drafted today). The error went toward not proven, never toward kept.
"""
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from as_agreed import band, outcome  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "walk582" / "one-term"


def load(name):
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


class TheCarriedKeyIsLookedUp(unittest.TestCase):
    """Mika, 16:00 UTC: the disk check uses the `carried_by` key. Test: the Tester's 1-term run reads kept,
    measured on disk."""

    def setUp(self):
        self.rec, self.bnd = load("record"), load("binding")
        self.rc = band.read_rows(str(FIX / "receipts.jsonl"))

    def test_the_term_reads_kept_measured_on_disk(self):
        terms = outcome.classify(self.rec, self.rc, binding=self.bnd, root=str(FIX / "proj"))
        (x,) = terms
        self.assertEqual(x["status"], "kept", x.get("reason"))
        self.assertEqual(x.get("grade"), "measured on disk", x.get("reason"))
        self.assertIn("outbox/refund.json holds", x["reason"])
        self.assertIn("customer_id 1042", x["reason"])  # the file's own key, the one the record names

    def test_the_close_counts_one_of_one(self):
        terms = outcome.classify(self.rec, self.rc, binding=self.bnd, root=str(FIX / "proj"))
        # The run's earlier call was held, a later one passed: kept after a hold, as the Board already said;
        # item 8 makes the close name it too (integration of items 7 and 8, ASAG-443).
        self.assertEqual(outcome.close_line(terms), "Done. Kept as agreed 1 of 1, 1 after a hold.")

    def test_the_file_kept_under_the_carried_key_only(self):
        """The guard, the bug itself: the file names `customer_id`, the term's own name is `customer` — the
        lookup that reads the term's name must not find the value there."""
        with open(FIX / "proj" / "outbox" / "refund.json", encoding="utf-8") as f:
            data = json.load(f)
        self.assertIn("customer_id", data)
        self.assertNotIn("customer", data)


if __name__ == "__main__":
    unittest.main()
