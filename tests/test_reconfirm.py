"""ASAG-318: no dead end after Allow. A record or binding changed after the person confirmed it asks the person again,
in Claude Code's own dialog, at the next checked call, with what changed marked at the top; Allow writes the new
confirm, Deny keeps the stop. Before, every call was refused until the person ran `as-agreed confirm` in a terminal,
which a person in Claude Code may never find (round 2b of the lab: 2 of 8 sessions ended with no work). The agent
still cannot confirm, and nothing is confirmed that the person was not shown. Invented records only."""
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

from as_agreed import capture  # noqa: E402
from as_agreed.hook import main  # noqa: E402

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


class ReconfirmInPlace(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.folder = os.path.join(self.dir, ".as-agreed")
        shutil.copytree(EXAMPLE / ".as-agreed", self.folder)
        self.record = os.path.join(self.folder, "record.json")
        rec = json.loads(Path(self.record).read_text())
        for k in capture.CONFIRM_FIELDS:
            rec.pop(k, None)
        Path(self.record).write_text(json.dumps(rec, indent=1))
        # the person's first Allow, as in test_confirm_ask
        ev = event("faithful", tool_use_id="toolu_first")
        self.assertEqual(self.decision(self.call(ev))[0], "ask")
        self.post(ev)
        self.assertTrue(self.rec().get("confirmed_sha256"))

    def tearDown(self):
        shutil.rmtree(self.dir)

    def call(self, ev):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(json.dumps(ev)), 0)
        return json.loads(out.getvalue()) if out.getvalue().strip() else None

    def decision(self, answer):
        out = (answer or {}).get("hookSpecificOutput") or {}
        return out.get("permissionDecision"), out.get("permissionDecisionReason", "")

    def post(self, ev):
        return self.call(dict(ev, hook_event_name="PostToolUse", tool_response={"success": True}))

    def rec(self):
        return json.loads(Path(self.record).read_text())

    def agent_edits(self, change, name="record.json"):
        """The agent changes a file after the Allow, outside a file tool (a shell command), as in the lab's sessions."""
        path = os.path.join(self.folder, name)
        data = json.loads(Path(path).read_text())
        change(data)
        Path(path).write_text(json.dumps(data, indent=1))

    def lower_the_limit(self):
        self.agent_edits(lambda r: r["commitments"][0]["limit"]["amount"].update(max=18000))

    # Done when 3a: an edit after Allow leads to one new question, not a dead end
    def test_an_edit_after_allow_asks_again_with_the_change_marked_at_the_top(self):
        self.lower_the_limit()
        decision, why = self.decision(self.call(event("faithful", tool_use_id="toolu_2")))
        self.assertEqual(decision, "ask", why)
        self.assertIn("Allow confirms", why)
        top = why.split(" 1. ")[0]  # before the first term line
        self.assertIn("changed since", top)
        self.assertIn("pay-invoice", top)
        self.assertIn("18,400", top)
        self.assertIn("18,000", top)

    def test_allow_on_the_new_question_writes_the_new_confirm_and_work_goes_on(self):
        self.lower_the_limit()
        ev = event("faithful", tool_use_id="toolu_3")
        self.assertEqual(self.decision(self.call(ev))[0], "ask")
        answer = self.post(ev)
        rec = self.rec()
        self.assertIsNone(capture.stale(self.folder, rec))
        self.assertEqual(rec["commitments"][0]["limit"]["amount"]["max"], 18000)
        self.assertIn("confirmed", answer["systemMessage"])
        self.assertIsNone(self.decision(self.call(event("faithful", tool_use_id="toolu_4")))[0])  # passes
        self.assertEqual(self.decision(self.call(event("widened", tool_use_id="toolu_5")))[0], "deny")

    # Done when 3b: Deny keeps the stop
    def test_deny_keeps_the_stop_and_the_next_call_asks_again(self):
        self.lower_the_limit()
        self.assertEqual(self.decision(self.call(event("faithful", tool_use_id="toolu_6")))[0], "ask")
        # Deny: Claude Code sends no PostToolUse; the call did not run and nothing is written
        self.assertIsNotNone(capture.stale(self.folder, self.rec()))
        decision, _ = self.decision(self.call(event("faithful", tool_use_id="toolu_7")))
        self.assertIn(decision, ("ask", "deny"))  # never a pass while the change is not confirmed
        show = {"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                "tool_use_id": "toolu_7b", "tool_input": {"command": "as-agreed show"}}
        self.assertEqual(self.decision(self.call(show))[0], "ask")  # the way forward stays in Claude Code
        self.assertIsNotNone(capture.stale(self.folder, self.rec()))

    def test_a_binding_changed_after_allow_asks_again_and_says_so(self):
        self.agent_edits(lambda b: b["steps"].append({"tool": "Bash", "binding": {"serves": [], "kind": "sets_terms",
                                                                                 "author": "x"}}), "binding.json")
        decision, why = self.decision(self.call(event("faithful", tool_use_id="toolu_8")))
        self.assertEqual(decision, "ask", why)
        self.assertIn("binding", why.split(" 1. ")[0])

    def test_a_call_that_breaks_the_changed_record_is_refused_not_asked(self):
        self.lower_the_limit()
        self.assertEqual(self.decision(self.call(event("widened", tool_use_id="toolu_9")))[0], "deny")

    def test_files_changed_again_after_the_new_question_are_not_confirmed(self):
        self.lower_the_limit()
        ev = event("faithful", tool_use_id="toolu_10")
        self.assertEqual(self.decision(self.call(ev))[0], "ask")
        self.agent_edits(lambda r: r["commitments"][0]["limit"]["amount"].update(max=99999))
        self.post(ev)
        self.assertIsNotNone(capture.stale(self.folder, self.rec()))

    def test_the_agent_still_cannot_confirm(self):
        self.lower_the_limit()
        bash = {"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                "tool_use_id": "toolu_11", "tool_input": {"command": "as-agreed confirm"}}
        self.assertEqual(self.decision(self.call(bash))[0], "deny")
        write = {"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": "Write",
                 "tool_use_id": "toolu_12", "tool_input": {"file_path": self.record, "content": "{}"}}
        self.assertEqual(self.decision(self.call(write))[0], "deny")
        self.assertIsNotNone(capture.stale(self.folder, self.rec()))

    def test_a_tampered_copy_of_the_earlier_terms_is_not_trusted(self):
        """The marks at the top come from the copy the confirm wrote, checked against the hash in the record; a copy
        that does not match says so, and the person reads every term."""
        self.lower_the_limit()
        copy = os.path.join(self.folder, capture.CONFIRMED_COPY)
        data = json.loads(Path(copy).read_text())
        data["record"]["commitments"][0]["limit"]["amount"]["max"] = 18000  # hide the change
        Path(copy).write_text(json.dumps(data))
        decision, why = self.decision(self.call(event("faithful", tool_use_id="toolu_13")))
        self.assertEqual(decision, "ask")
        self.assertIn("cannot be read", why.split(" 1. ")[0])

    # send-back 1, finding 1: a step re-pointed after Allow must not run its old path unasked
    def test_a_step_re_pointed_after_allow_does_not_run_its_old_path_unasked(self):
        self.agent_edits(lambda b: b["steps"][0].update(path="*/elsewhere/never.json"), "binding.json")
        for tid in ("toolu_14", "toolu_15"):
            decision, why = self.decision(self.call(event("faithful", tool_use_id=tid)))
            self.assertIn(decision, ("ask", "deny"), tid)  # never runs unasked while the change is not confirmed
        decision, why = self.decision(self.call(event("faithful")))  # a call that cannot ask
        self.assertEqual(decision, "deny")

    def test_while_changed_any_call_that_can_ask_asks_and_shows_the_binding_change(self):
        self.agent_edits(lambda b: b["steps"][0].update(path="*/elsewhere/never.json"), "binding.json")
        ls = {"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": "Bash",
              "tool_use_id": "toolu_16", "tool_input": {"command": "ls"}}
        decision, why = self.decision(self.call(ls))
        self.assertEqual(decision, "ask", why)
        top = why.split(" 1. ")[0]
        self.assertIn("*/outbox/payment.json", top)
        self.assertIn("*/elsewhere/never.json", top)

    def test_allow_at_an_unbound_call_confirms_the_change_then_work_is_checked(self):
        self.lower_the_limit()
        ls = {"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": "Bash",
              "tool_use_id": "toolu_17", "tool_input": {"command": "ls"}}
        self.assertEqual(self.decision(self.call(ls))[0], "ask")
        self.post(ls)
        self.assertIsNone(capture.stale(self.folder, self.rec()))
        self.assertIsNone(self.decision(self.call(dict(ls, tool_use_id="toolu_18")))[0])  # unbound again: runs
        self.assertEqual(self.decision(self.call(event("widened", tool_use_id="toolu_19")))[0], "deny")

    def test_a_call_with_no_id_keeps_the_terminal_path(self):
        self.lower_the_limit()
        decision, why = self.decision(self.call(event("faithful")))
        self.assertEqual(decision, "deny")
        self.assertIn("changed after the person confirmed it", why)


class TheAgentIsToldOnce(unittest.TestCase):
    """The skill and the prompt line: draft, show, complete every MISSING term, ask once; no edit after the Allow
    unless the person asks; and what happens when one is made."""
    def test_skill_and_prompt_line(self):
        from as_agreed import prompt
        skill = (ROOT / "skills" / "as-agreed" / "SKILL.md").read_text(encoding="utf-8")
        for text in (" ".join(prompt.LINE.split()), " ".join(skill.split())):
            self.assertIn("then ask once", text)
            self.assertIn("Do not change the record or the binding after the person allowed it, unless the person "
                          "asks", text)
        self.assertIn("asks the person again at the next call", " ".join(skill.split()))
        self.assertNotIn("the hook stops every call until the person confirms again", " ".join(skill.split()))


if __name__ == "__main__":
    unittest.main()
