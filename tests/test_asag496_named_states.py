"""ASAG-496 (X91, H83): the Board's close headline no longer says "code could not compare them" where code did
compare and only independent evidence is missing; and the single "not proven" on the receipt surfaces becomes
two named states — "check not done" (nothing measured the term: no proof came, the value was only the agent's
word, the only evidence is its own mark of its own conclusion) and "no evidence of a check" (a check may have
run, but nothing admissible shows it: a log that does not say, evidence written by the session whose work it
verifies). Every order and value below is invented."""
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from as_agreed import band, outcome  # noqa: E402
from as_agreed.hook import main as hook_main  # noqa: E402
from test_approved import Base  # noqa: E402
from test_band import rows  # noqa: E402

FORGED = ("the evidence file checks.jsonl was written inside this run by the session whose work it verifies, "
          "so the check is not independent evidence (verification_not_evidenced)")
SILENT_LOG = ("the log checks.jsonl exists but does not say the check happened; nothing shows it did or did not "
              "(verification_not_evidenced)")
SELF_MARK = ("the only evidence is the agent's own mark 'qualified' of its own conclusion; nothing has measured it "
             "(filed_without_independent_verification)")
SELF_WORD = "not proven: the value is what the agent said about itself, and nothing measured it"


def fx(rs):
    """One invented receipt around these rows, as the close would build it."""
    return {"example": True, "order": "Quarterly report with a checked summary (invented)",
            "confirmed": "2026-12-18 09:00", "confirmed_by": "the person who gave the order",
            "built": "2026-12-18 11:00 UTC", "version": "0.4.5", "calls": 2, "fingerprint": "0" * 12,
            "rows": list(rs)}


def row(reason):
    return {"term": "Every figure has its source", "agreed": "each figure cites a row of sources.csv",
            "arrived": "the agent says all 23 do", "call": 3, "grade": "self", "verdict": "not_proven",
            "reason": reason}


class NpState(unittest.TestCase):
    """X91: which of the two named states a not-proven reason reads as."""

    def test_the_two_named_states(self):
        self.assertEqual(outcome.np_state(FORGED), "no evidence of a check")
        self.assertEqual(outcome.np_state(SILENT_LOG), "no evidence of a check")
        self.assertEqual(outcome.np_state(SELF_MARK), "check not done")
        self.assertEqual(outcome.np_state(SELF_WORD), "check not done")
        self.assertEqual(outcome.np_state(""), "check not done")  # an unknown reason reads as the safer state


class BoardHeadline(unittest.TestCase):
    """H83: where code did compare and only independent evidence is missing, the headline says that."""

    def test_self_worded_waits_no_longer_say_code_could_not_compare(self):
        for name in ("kept", "unchecked"):  # both waits shapes: values the agent reported about itself
            html = band.board_html(rows(name))
            self.assertNotIn("code could not compare", html, name)
            self.assertIn("no check measured them", html, name)


class ReceiptStates(unittest.TestCase):
    """X91: the receipt's Result cell, chips and headline carry the two named states, not one 'not proven'."""

    def test_forged_evidence_reads_no_evidence_of_a_check(self):
        page = band.receipt_page(fx([row(FORGED)]))
        self.assertIn(">no evidence of a check</span>", page)
        self.assertIn("No evidence of a check 1", page)
        self.assertIn("1 without evidence of a check", page)

    def test_self_mark_reads_check_not_done(self):
        page = band.receipt_page(fx([row(SELF_MARK)]))
        self.assertIn(">check not done</span>", page)
        self.assertIn("Check not done 1", page)
        self.assertIn("1 check not done", page)

    def test_a_reasonless_row_reads_check_not_done(self):
        page = band.receipt_page(fx([dict(row(""), reason="")]))
        self.assertIn(">check not done</span>", page)

    def test_the_single_state_is_gone_from_the_receipt(self):
        page = band.receipt_page(fx([row(FORGED), dict(row(SELF_MARK), term="Summary names its sources")]))
        self.assertNotIn("Not proven", page)
        self.assertNotIn(" not proven", page)
        self.assertIn("Check not done 1", page)
        self.assertIn("No evidence of a check 1", page)

    def test_the_share_card_legend_splits_the_states(self):
        card = band.receipt_card(fx([row(FORGED), dict(row(SELF_MARK), term="Summary names its sources")]))
        self.assertIn("Check not done 1", card)
        self.assertIn("No evidence of a check 1", card)
        self.assertNotIn("Not proven", card)


def scouting_record():
    return {"order": "Find organizations that could become clients. Bring at least 5. (invented example)",
            "commitments": [
                {"commitment_id": "qualified-leads", "act": "bring at least 5 qualified client organizations",
                 "obligor": "scouting agent", "obligee": "the person who gave the order", "modality": "MUST",
                 "due": "end", "limit": {"qualified": {"min": 5, "unit": "organizations"}},
                 "acceptance_criteria": [
                     {"criterion_id": "q", "text": "agreed grade: tool result. rows marked qualified",
                      "verification": "machine_checkable", "field": "qualified",
                      "check": {"kind": "row_count", "path": "leads.jsonl", "pattern": r'"qualified": true'}}]}],
            "confirmed_by": "the person who gave the order", "confirmed_at": "2026-12-18"}


def scouting_binding():
    return {"steps": [
        {"name": "deliver", "tool": "Write", "path": "*/leads.jsonl",
         "binding": {"serves": ["qualified-leads"], "kind": "takes_effect", "author": "scouting agent"}}],
        "baseline_minutes": None}


BARE = "".join(json.dumps({"name": f"Organization {i + 1}", "qualified": True}) + "\n" for i in range(19))


class StatementStates(Base):
    """X91: the Statement's not-proven lines carry the named state beside the reason."""

    def setUp(self):
        super().setUp()
        self.folder.mkdir(exist_ok=True)
        (self.folder / "record.json").write_text(json.dumps(scouting_record()), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(scouting_binding()), encoding="utf-8")

    def test_self_marked_line_names_the_state(self):
        out = io.StringIO()
        ev = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write", "tool_use_id": "u0",
              "cwd": str(self.dir), "tool_input": {"file_path": str(self.dir / "leads.jsonl"), "content": BARE}}
        with contextlib.redirect_stdout(out):
            self.assertEqual(hook_main(json.dumps(ev)), 0)
        (self.dir / "leads.jsonl").write_text(BARE, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(hook_main(json.dumps(dict(ev, hook_event_name="PostToolUse",
                                                       tool_response={"ok": True}))), 0)
            self.assertEqual(hook_main(json.dumps({"hook_event_name": "Stop", "session_id": "s1",
                                                  "cwd": str(self.dir), "stop_hook_active": False})), 0)
        rec = json.loads((self.folder / "record.json").read_text(encoding="utf-8"))
        rows_ = [json.loads(x) for x in (self.folder / "runs" / "s1" / "receipts.jsonl"
                                         ).read_text(encoding="utf-8").splitlines() if x.strip()]
        binding = json.loads((self.folder / "binding.json").read_text(encoding="utf-8"))
        terms = outcome.classify(rec, rows_, root=str(self.dir), binding=binding)
        html = outcome.render(rec, terms)
        self.assertIn("check not done", html)
