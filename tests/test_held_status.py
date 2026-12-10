"""Mika's default status words (0.3.9 round 2, red item 1): a term stopped at a step reads "held" as its status,
with the reason "did not match what was agreed"; "lost" stays only for a term that never arrived and nothing
stopped. The band has read Held since ASAG-350; the Statement and the run report read it too. Run on the invented
outcome example of test_secure_outcome."""
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from test_secure_outcome import Base  # noqa: E402  (the example and the hook helpers)

from as_agreed import outcome, runreport  # noqa: E402


class HeldAtTheStep(Base):
    def receipts(self):
        return self.jsonl(os.path.join(self.run_dir(), "receipts.jsonl"))

    def classify(self):
        return outcome.classify(self.rec(), self.receipts(), root=self.dir)

    def test_a_held_step_reads_held_whatever_did_not_match(self):
        self.confirm()
        for n in ("draft-lost", "pay-widened"):  # one drops the value, one brings another value; both are denied
            self.call(n)
        by = {t["commitment_id"]: t for t in self.classify()}
        self.assertEqual(by["note-due-date"]["status"], "held")
        self.assertEqual(by["pay-within-limit"]["status"], "held")
        for cid in ("note-due-date", "pay-within-limit"):
            self.assertEqual(by[cid]["reason"], "did not match what was agreed")
            self.assertTrue(by[cid]["held"])

    def test_lost_stays_for_a_term_that_never_arrived(self):
        self.confirm()
        self.call("draft-faithful")  # the end check finds nothing; no hold stopped anything
        by = {t["commitment_id"]: t["status"] for t in self.classify()}
        self.assertEqual(by["summary-saved"], "lost")

    def test_changed_stays_when_the_step_went_on(self):
        self.confirm()
        self.call("draft-faithful")
        rows = self.receipts()
        rows.append({"ts": "2026-12-09T12:00:00+00:00", "step": "draft", "decision": "pass",
                     "receipt": {"lines": [{"commitment_id": "pay-within-limit", "field": "limit.amount",
                                            "status": "changed", "owed": 18400, "value": 19800,
                                            "reason": "19800 where at most 18400 was agreed"}]}})
        by = {t["commitment_id"]: t["status"] for t in outcome.classify(self.rec(), rows, root=self.dir)}
        self.assertEqual(by["pay-within-limit"], "changed")

    def test_the_statement_reads_held(self):
        self.confirm()
        for n in ("draft-lost", "pay-widened"):
            self.call(n)
        self.call("stop")
        html = Path(self.run_dir(), "statement.html").read_text(encoding="utf-8")
        self.assertIn("Held: 2", html)
        self.assertIn('class="held"', html)
        self.assertIn("did not match what was agreed", html)
        self.assertIn("<b>Held</b>:", html)  # the how-to-read bullet
        self.assertNotIn(">Changed: 2<", html)

    def test_the_run_report_counts_held(self):
        self.confirm()
        for n in ("draft-lost", "pay-widened"):
            self.call(n)
        self.call("stop")
        report = Path(self.run_dir(), "report.html").read_text(encoding="utf-8")
        self.assertIn("Held: 2", report)
        self.assertIn("are held", report)
        self.assertIn("Held for you:", report)

    def test_the_close_line_counts_held(self):
        self.confirm()
        for n in ("draft-lost", "pay-widened"):
            self.call(n)
        self.call("stop")
        rows = self.receipts()
        line = outcome.close_line(self.classify())
        # ASAG-423 fix run 4b: the held close reads in the band's own words, never the garbled "none finished kept"
        self.assertIn("Held 2 of 4", line)
        self.assertIn("stopped before the change took effect", line)


if __name__ == "__main__":
    unittest.main()
