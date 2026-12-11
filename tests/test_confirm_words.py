"""ASAG-367: the confirm asks in business words, a run that stops for the person says "Paused — waiting for your
answer", and the dialog's "approved, not in the record" list holds at 5 one-line items and a count. The Experience
designer's verdict (ASAG-366, comment 01a242f4) is the copy source; code only renders and shows, it never decides a
hold, and no record or binding format changes. Every order below is invented."""
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from as_agreed import approved, capture, endings, hook  # noqa: E402
from test_approved import Base, prompt_event, term  # noqa: E402

PAUSED = "Paused — waiting for your answer"


def record_n(n, order="Deliver the monthly report pack for October."):
    """An invented order with n plain terms."""
    return {"order": order, "purpose": "the October report", "commitments": [
        term(f"t{i}", f"deliver part {i} of the pack", {"act": f"deliver part {i} of the pack"})
        for i in range(1, n + 1)]}


PLANTS = ("fern", "oak", "ash", "elm", "yew", "pine", "birch", "reed")


def noisy_item(i):
    """An approved item that carries a path and a clock time, as raw prompts do. One number, the same in every
    item, so no item reads as replaced by a later one and all 56 stay in the missing list."""
    plant = PLANTS[i % len(PLANTS)]
    return (f"Include the {plant} survey charts from /Users/tester/reports/{plant}.md by 9:00 AM every week")


class ThirtyTerms(Base):
    """Counterexample 1: a record with 30+ terms — the question still opens with at most three sentences and one
    choice; the full list renders only behind the expand (`as-agreed show`)."""

    def test_the_question_opens_short_and_the_terms_stay_behind_show(self):
        self.write_record(record_n(30))
        code, text = capture.confirm_text(str(self.folder))
        self.assertEqual(code, 0)
        lines = text.splitlines()
        approve = next(i for i, ln in enumerate(lines) if "Approve?" in ln)
        # ASAG-454 (Mika's decision, 2026-12-11): the question opens with the head, "Approve?" and the term
        # lines; the order's words and "It stops" follow them, still in the dialog (the order pins lifted)
        self.assertLessEqual(approve, 4, lines[:approve + 1])
        self.assertIn("Deliver the monthly report pack", text)
        self.assertIn("sends nothing anywhere", text)
        # the full list is behind the expand: at most 5 numbered terms, the rest counted, `show` named
        numbered = [ln for ln in lines if re.match(r"^\s*\d+\. ", ln)]
        self.assertLessEqual(len(numbered), 5, numbered)
        self.assertIn("and 25 more terms", text)
        self.assertIn("as-agreed show", text)


class FiftySixItems(Base):
    """Counterexample 2: a session with 56+ approved-not-in-record items — the dialog shows the count and at most 5
    one-line items, never raw prompt fragments, timestamps or paths."""

    def keep_noisy(self):
        for i in range(1, 57):
            approved.keep_prompt(prompt_event(noisy_item(i)), str(self.dir), now=f"2026-12-04T12:{i % 60:02d}:00Z")

    def test_the_dialog_shows_the_count_and_at_most_five_one_liners(self):
        self.keep_noisy()
        self.write_record(record_n(2))
        code, text = capture.confirm_text(str(self.folder))
        self.assertEqual(code, 0)
        self.assertIn("Approved, not in the record (56)", text)
        shown = [ln for ln in text.splitlines() if ln.startswith(" - ") and "not in the record" in ln
                 and not ln.startswith(" - and")]
        self.assertLessEqual(len(shown), 5, shown)
        rest = [ln for ln in text.splitlines() if ln.startswith(" - and") and "more not in the record" in ln]
        self.assertTrue(rest, text)
        for ln in shown:
            self.assertNotRegex(ln, r"\d{1,2}:\d{2}\s*(?:AM|PM)?", ln)  # no clock times
            self.assertNotIn("/Users/", ln)  # no paths
            self.assertLessEqual(len(ln), 140, ln)  # one line, not a raw prompt fragment
        self.assertNotIn("2026-12-04T12:", text)  # no ledger timestamps anywhere in the dialog


class Endings(unittest.TestCase):
    """Counterexamples 3 and 4: waiting, failed and finished endings differ — only the waiting one says "Paused —
    waiting for your answer" and names what to type; a failed run never says "paused"; a waiting run with a wakeup
    also names when it resumes by itself."""

    def test_the_waiting_ending_says_paused_and_names_what_to_type(self):
        line = endings.paused()
        self.assertIn(PAUSED, line)
        self.assertIn("Nothing runs until you reply", line)
        self.assertIn("as-agreed confirm", line)

    def test_the_failed_ending_differs_and_never_says_paused(self):
        line = endings.failed("the record folder cannot be read")
        self.assertNotIn("paused", line.lower())
        self.assertNotIn(PAUSED, line)
        self.assertIn("error", line.lower())

    def test_the_finished_ending_differs_from_both(self):
        line = endings.finished(3, 4)
        self.assertNotIn(PAUSED, line)
        self.assertNotEqual(line, endings.failed("x"))

    def test_a_wakeup_names_when_the_run_resumes_by_itself(self):
        self.assertIn("resumes by itself", endings.paused(resume="09:00 tomorrow"))


class PausedStop(Base):
    """A live-like run: the turn ends while the record is still a draft — the run's last line is the paused one.
    After the person confirms, the same turn end never says "Paused"."""

    def stop(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.dir)}), \
                contextlib.redirect_stdout(out):
            code = hook.main(json.dumps({"hook_event_name": "Stop", "session_id": "s-367"}))
        self.assertEqual(code, 0)
        return out.getvalue()

    def test_a_turn_that_ends_on_a_draft_record_says_paused(self):
        self.write_record(record_n(2))
        out = self.stop()
        self.assertIn("systemMessage", out)
        self.assertIn(PAUSED, out)
        self.assertIn("Nothing runs until you reply", out)

    def test_after_the_confirm_the_turn_end_never_says_paused(self):
        self.write_record(record_n(2))
        capture.write_confirm(str(self.folder), "tester")
        self.assertNotIn(PAUSED, self.stop())


class ChangeIt(Base):
    """Counterexample 5: "change it" returns the order to draft and starts nothing — the dialog and the skill name
    it, and the record is still a draft after the question."""

    def test_the_dialog_names_change_it_and_the_record_stays_a_draft(self):
        rec = record_n(2)
        self.write_record(rec)
        decision, shown_lines, _held = hook._asked(str(self.folder), str(self.folder) + os.sep, rec, None, None)
        self.assertEqual(decision, "confirm")
        text = "\n".join(shown_lines)
        self.assertIn("change it", text)
        self.assertIn("back to draft", text)
        with open(self.folder / "record.json", encoding="utf-8") as f:
            self.assertFalse(json.load(f).get("confirmed_by"))

    def test_the_skill_copy_carries_the_three_sentences_the_paused_line_and_change_it(self):
        skill = (ROOT / "skills" / "as-agreed" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("three plain sentences", skill)
        self.assertIn(PAUSED, skill)
        self.assertIn("change it", skill)


if __name__ == "__main__":
    unittest.main()
