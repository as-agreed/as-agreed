"""ASAG-318, item 2: a term reads kept only when a result of a step that owes it was checked. Invented orders only.

Round 2b of the lab (L1, session s2-candidate-ask 052117): 3 terms were passed on in a brief and no result step ran,
yet the receipts of the brief read "kept" and the Statement read "kept as agreed" for all 3 (the band was right). The
receipt did not know the step was a brief, and the Statement took a brief's kept line as the result."""
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from as_agreed import band, outcome  # noqa: E402
from test_kept_means_result import BINDING, GOOD, RECORD, _Project  # noqa: E402


class KeptOnlyWithACheckedResult(_Project):
    def receipts(self):
        path = os.path.join(self.dir, ".as-agreed", "runs", "s", "receipts.jsonl")
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def statement(self):
        return outcome.classify(RECORD, self.receipts(), root=self.dir, binding=BINDING)

    def test_a_brief_only_term_never_reads_kept_on_its_receipt(self):
        self.brief()
        lines = [x for r in self.receipts() for x in r["receipt"]["lines"]]
        self.assertTrue(lines)
        self.assertEqual([x["field"] for x in lines if x["status"] in ("kept", "carried_by_other")], [])
        self.assertTrue(all("passed on in a brief" in x["reason"] for x in lines), lines)
        self.assertEqual({r.get("kind") for r in self.receipts()}, {"sets_terms"})

    def test_a_brief_only_term_never_reads_kept_on_the_statement(self):
        self.brief()
        rows = self.statement()
        self.assertEqual([r["commitment_id"] for r in rows if r["status"] == outcome.KEPT], [])
        self.assertTrue(all("passed on in a brief" in r["reason"] for r in rows), rows)
        self.assertEqual(band.state(self.rows())["kept"], 0)  # the band agrees, as before

    def test_the_result_makes_it_kept_after_the_brief(self):
        self.brief()
        self.result("found.json", GOOD)
        rows = self.statement()
        # ASAG-439: the result's value is the agent's own words (the record names no check), so it reads not
        # proven; what this test guards still holds: the brief is no longer the reason, the result was read
        self.assertEqual([r["status"] for r in rows], [outcome.NOT_PROVEN])
        self.assertEqual(rows[0]["reason"], outcome.SELF_ONLY)
        self.assertNotIn("brief", rows[0]["reason"])

    def test_a_break_in_a_brief_is_still_a_break(self):
        self.call("Agent", {"description": "find", "subagent_type": "general-purpose",
                            "prompt": "```json\n" + json.dumps({"grants": {"region": {"in": ["CA", "OR", "WA"]},
                                                                          "amount": {"min": 5000, "unit": "USD"},
                                                                          "close": {"until": "2027-03-01"}}}) + "\n```"})
        statuses = {x["status"] for r in self.receipts() for x in r["receipt"]["lines"]}
        self.assertIn("changed", statuses)


if __name__ == "__main__":
    unittest.main()
