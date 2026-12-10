"""0.3.4 (ASAG-309): four fixes from the first full live run on 0.3.3. Every order here is invented.

1. Parallel calls while the record is unconfirmed: the person is asked once; the other calls of that moment are held
   with "waiting for the person's answer", and `as-agreed show` always asks.
2. The confirm dialog: the folder's name, one line per term (value, the step that owes it, how it is proven), the
   marks in plain words, the order last and cut short.
3. Board before the first checked call: the page opens and says no term was checked yet.
4. Words in another language than the value's: not marked as differing; named as not compared.
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import band, capture, hook  # noqa: E402

EXAMPLE = ROOT / "examples" / "plugin-hold"


def event(name, **kw):
    ev = json.loads((EXAMPLE / "events" / f"{name}.json").read_text())
    ev.update(kw)
    return ev


def setUpModule():
    # ASAG-443: the suite runs wherever the host runs it, including an unattended session, and the
    # library reads the ambient environment like any process — it never branches on a test runner.
    # The host session's marks leave here; a test that needs one passes its own env (the Detection
    # tests in test_headless own the mark semantics).
    for _mark in ("CLAUDE_CODE_SESSION_ATTENDED", "AS_AGREED_HEADLESS"):
        os.environ.pop(_mark, None)


class _Drafted(unittest.TestCase):
    """The plugin example's record, drafted and not confirmed, in a project folder named `quarter-close`."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.dir = os.path.join(self.tmp, "quarter-close")
        self.folder = os.path.join(self.dir, ".as-agreed")
        shutil.copytree(EXAMPLE / ".as-agreed", self.folder)
        self.record = os.path.join(self.folder, "record.json")
        rec = json.loads(Path(self.record).read_text())
        for k in capture.CONFIRM_FIELDS:
            rec.pop(k, None)
        Path(self.record).write_text(json.dumps(rec, indent=1))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def call(self, ev):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(hook.main(json.dumps(ev)), 0)
        return json.loads(out.getvalue()) if out.getvalue().strip() else None

    @staticmethod
    def decision(answer):
        out = (answer or {}).get("hookSpecificOutput") or {}
        return out.get("permissionDecision"), out.get("permissionDecisionReason", "")

    def post(self, ev):
        return self.call(dict(ev, hook_event_name="PostToolUse", tool_response={"success": True}))

    def rec(self):
        return json.loads(Path(self.record).read_text())


class OneConfirmForParallelCalls(_Drafted):
    def test_five_calls_of_one_moment_ask_once(self):
        calls = [event("faithful", tool_use_id=f"toolu_P{i}") for i in range(5)]
        answers = [self.decision(self.call(ev)) for ev in calls]
        self.assertEqual([d for d, _ in answers], ["ask", "deny", "deny", "deny", "deny"])
        for _, why in answers[1:]:
            self.assertIn("waiting for the person's answer", why)
            self.assertIn("repeat this call", why)
        self.post(calls[0])  # Allow on the first: confirmed
        self.assertTrue(self.rec().get("confirmed_by"))
        self.assertIsNone(self.decision(self.call(calls[1]))[0])  # the repeated call passes, no second ask

    def test_after_a_deny_the_next_call_asks_again_once_the_moment_has_passed(self):
        self.assertEqual(self.decision(self.call(event("faithful", tool_use_id="toolu_Q1")))[0], "ask")
        later = hook.time.time() + hook.ASK_MOMENT + 1
        with mock.patch.object(hook.time, "time", return_value=later):
            self.assertEqual(self.decision(self.call(event("faithful", tool_use_id="toolu_Q2")))[0], "ask")

    def test_show_always_asks(self):
        self.assertEqual(self.decision(self.call(event("faithful", tool_use_id="toolu_S1")))[0], "ask")
        ev = {"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": "Bash",
              "tool_use_id": "toolu_S2", "tool_input": {"command": "as-agreed show"}}
        self.assertEqual(self.decision(self.call(ev))[0], "ask")
        self.post(ev)
        self.assertTrue(self.rec().get("confirmed_by"))

    def test_the_skill_and_the_prompt_line_ask_for_the_confirm_before_parallel_work(self):
        from as_agreed import prompt
        skill = (ROOT / "skills" / "as-agreed" / "SKILL.md").read_text(encoding="utf-8")
        for text in (prompt.LINE, skill):
            self.assertIn("before any parallel work", text)
            self.assertIn("as-agreed show", text)


class ReadableConfirm(_Drafted):
    def test_the_dialog_names_the_folder_then_one_line_per_term_then_the_order(self):
        decision, why = self.decision(self.call(event("faithful", tool_use_id="toolu_R1")))
        self.assertEqual(decision, "ask")
        first = why.splitlines()[0]
        self.assertIn("quarter-close", first)
        self.assertNotIn("..", why.split("Allow confirms")[0])
        term = next(line for line in why.splitlines() if "at most 18,400 USD" in line)
        self.assertIn("owed by", term)
        self.assertIn("proven by", term)
        # ASAG-367: the question in business words first, then the term lines, then the whole order
        self.assertLess(why.index("Approve?"), why.index("at most 18,400 USD"))
        self.assertLess(why.index("at most 18,400 USD"), why.index('The order: "'))
        self.assertIn("Allow confirms", why)

    def test_marks_read_in_plain_words_and_a_long_order_is_cut(self):
        rec = self.rec()
        rec["order"] = rec["order"] + " Also: " + "keep every line short. " * 40
        rec["commitments"][0]["said"] = {"limit.amount": "up to 19,000 dollars"}
        Path(self.record).write_text(json.dumps(rec, indent=1))
        _, why = self.decision(self.call(event("faithful", tool_use_id="toolu_R2")))
        self.assertNotIn("MARK", why)
        self.assertIn("2 values have no words of yours (marked)", why)  # the words differ, and they are not in the order
        self.assertIn("18,400 is not in its words", why)
        self.assertIn("as-agreed show", why)  # where the whole order is read
        self.assertLess(len(why.split("Allow confirms")[0]), 1600)


class BoardBeforeTheFirstCheckedCall(unittest.TestCase):
    def test_no_ledger_yet_builds_the_page_that_says_so(self):
        tmp = tempfile.mkdtemp()
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = band.main(os.path.join(tmp, "runs", "s", "ledger.jsonl"), board_temp_=True)
            self.assertEqual(code, 0)
            page = json.loads(out.getvalue())["board"]
            try:
                self.assertIn(band.NO_TASK, Path(page).read_text())  # ASAG-304 M1: the no-task page, with the demo
            finally:
                os.unlink(page)
        finally:
            shutil.rmtree(tmp)

    def test_a_link_at_the_ledger_is_still_refused(self):
        tmp = tempfile.mkdtemp()
        try:
            Path(tmp, "real.jsonl").write_text("")
            os.symlink(os.path.join(tmp, "real.jsonl"), os.path.join(tmp, "ledger.jsonl"))
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(band.main(os.path.join(tmp, "ledger.jsonl"), board_temp_=True), 2)
        finally:
            shutil.rmtree(tmp)


RU = {"order": "Подготовь отчёт для клиента к 2026-12-10, не больше 10 страниц. (придуманный пример)",
      "commitments": [{"commitment_id": "report", "act": "prepare the client report", "obligor": "agent",
                       "obligee": "client", "modality": "MUST", "deadline": "2026-12-10",
                       "limit": {"pages": {"max": 10}},
                       "said": {"act": "Подготовь отчёт", "obligee": "для клиента", "deadline": "к 2026-12-10",
                                "limit.pages": "не больше 10 страниц"}}]}


class WordsInAnotherLanguage(unittest.TestCase):
    def test_agreeing_russian_words_get_no_mark(self):
        self.assertEqual(capture.marks(RU), [])

    def test_a_number_or_a_date_the_code_reads_is_still_compared(self):
        rec = json.loads(json.dumps(RU))
        rec["commitments"][0]["limit"]["pages"]["max"] = 12
        rec["commitments"][0]["deadline"] = "2026-12-11"
        kinds = {(m.path, m.kind) for m in capture.marks(rec)}
        self.assertIn(("limit.pages", capture.MISMATCH), kinds)
        self.assertIn(("deadline", capture.MISMATCH), kinds)

    def test_show_names_what_it_did_not_compare(self):
        text = "\n".join(capture.show_lines(RU))
        self.assertIn("not compared", text)
        self.assertEqual(sorted(capture.not_compared(RU)), [("report", "act"), ("report", "obligee")])

    def test_english_words_are_compared_as_before(self):
        rec = {"order": "Pay Northwind up to 18,400 dollars.",
               "commitments": [{"commitment_id": "p", "act": "pay", "obligor": "a", "obligee": "acme",
                                "modality": "MUST", "said": {"obligee": "Northwind"}}]}
        self.assertEqual([m.kind for m in capture.marks(rec)], [capture.MISMATCH])
        self.assertEqual(capture.not_compared(rec), [])


if __name__ == "__main__":
    unittest.main()
