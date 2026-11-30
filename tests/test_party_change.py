"""Party change (D-374): a term whose own check passed, but which an agent other than the obligor of record ran, reads
"carried by another agent", names that agent and never holds. A term whose check failed still holds, whoever ran it.
The cause: the sink's "other role" lines, 110 on 10 of 78 orders on 2026-11-30, each a passed check that held only
because the Reviewer, not the obligor, ran the hop."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed.receipt import CARRIED_BY_OTHER, read_hop  # noqa: E402

RECORD = {"commitments": [
    {"commitment_id": "tests-pass", "obligor": "Developer", "obligee": "Yuri", "modality": "MUST",
     "act": "pass the library tests",
     "acceptance_criteria": [{"text": "the tests exit 0", "verification": "machine_checkable",
                              "field": "check_tests", "equals": True}]},
]}


class PartyChange(unittest.TestCase):
    def read(self, ok, ran_by):
        return read_hop(RECORD, {"delivers": ["tests-pass"], "values": {"check_tests": ok}, "ran_by": ran_by}, hop="h")

    def test_passed_by_another_agent_is_carried_not_held_and_names_the_agent(self):
        r = self.read(True, "Reviewer")
        x = r.lines[0]
        self.assertEqual(x.status, CARRIED_BY_OTHER)
        self.assertEqual(x.ran_by, "Reviewer")
        self.assertIn("carried by another agent", x.reason)
        self.assertIn("Reviewer", x.reason)
        self.assertEqual(r.held, ())

    def test_failed_by_another_agent_still_holds(self):
        r = self.read(False, "Reviewer")
        self.assertEqual([x.status for x in r.held], ["changed"])

    def test_failed_by_the_obligor_holds(self):
        self.assertEqual(len(self.read(False, "Developer").held), 1)

    def test_passed_by_the_obligor_is_kept(self):
        self.assertEqual(self.read(True, "Developer").lines[0].status, "kept")

    def test_names_compare_without_case_or_spacing(self):
        self.assertEqual(self.read(True, " developer ").lines[0].status, "kept")

    def test_no_runner_named_reads_as_the_obligor(self):
        self.assertEqual(self.read(True, None).lines[0].status, "kept")


if __name__ == "__main__":
    unittest.main()
