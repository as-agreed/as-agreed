"""0.3.2 (ASAG-293): the person confirms the record inside Claude Code, in its own permission dialog.

While the record is drafted and not confirmed, a bound call, or the agent's `as-agreed show`, gets an "ask" whose text
is what `as-agreed show` prints. Allow lets the call run, and the PostToolUse event of that same call (its
tool_use_id) writes confirmed_by, confirmed_at and the two hashes, as `as-agreed confirm` does. Deny: Claude Code
sends no PostToolUse for the call, so nothing is written. The agent still cannot confirm."""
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


class ConfirmInClaudeCode(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.folder = os.path.join(self.dir, ".as-agreed")
        shutil.copytree(EXAMPLE / ".as-agreed", self.folder)
        self.record = os.path.join(self.folder, "record.json")
        rec = json.loads(Path(self.record).read_text())
        for k in capture.CONFIRM_FIELDS:
            rec.pop(k, None)
        Path(self.record).write_text(json.dumps(rec, indent=1))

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

    def rec(self):
        return json.loads(Path(self.record).read_text())

    def post(self, ev):
        return self.call(dict(ev, hook_event_name="PostToolUse", tool_response={"success": True}))

    # Done when 1: a drafted record, then Allow in the dialog, gives a confirmed record with name, time, two hashes
    def test_a_bound_call_asks_the_person_with_the_show_text(self):
        decision, why = self.decision(self.call(event("faithful", tool_use_id="toolu_A1")))
        self.assertEqual(decision, "ask")
        code, shown = capture.confirm_text(self.folder)  # 0.3.4 (ASAG-309): the terms in short, not the whole show
        self.assertEqual(code, 0)
        self.assertIn(shown, why)
        self.assertIn("Allow confirms", why)
        self.assertNotIn("confirmed_by", self.rec())

    def test_allow_confirms_with_name_time_and_two_hashes(self):
        ev = event("faithful", tool_use_id="toolu_A2")
        self.assertEqual(self.decision(self.call(ev))[0], "ask")
        before = self.rec()
        answer = self.post(ev)
        rec = self.rec()
        for k in capture.CONFIRM_FIELDS:
            self.assertTrue(str(rec.get(k) or "").strip(), k)
        self.assertEqual(rec["confirmed_sha256"], capture.record_sha256(rec))
        binding = json.loads(Path(self.folder, "binding.json").read_text())
        self.assertEqual(rec["binding_sha256"], capture.binding_sha256(binding))
        self.assertIsNone(capture.stale(self.folder, rec))
        self.assertIn("Claude Code", rec["confirmed_by"])
        self.assertEqual({k: v for k, v in rec.items() if k not in capture.CONFIRM_FIELDS}, before)
        self.assertIn("confirmed", answer["systemMessage"])
        # from now on the hook checks against the confirmed record: the next faithful call passes, a widened one holds
        self.assertIsNone(self.decision(self.call(event("faithful", tool_use_id="toolu_A3")))[0])
        self.assertEqual(self.decision(self.call(event("widened", tool_use_id="toolu_A4")))[0], "deny")

    def test_the_agents_show_asks_too(self):
        ev = {"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": "Bash",
              "tool_use_id": "toolu_S1", "tool_input": {"command": "as-agreed show"}}
        decision, why = self.decision(self.call(ev))
        self.assertEqual(decision, "ask")
        self.assertIn("pay-invoice", why)
        self.post(ev)
        self.assertTrue(self.rec().get("confirmed_by"))

    def test_a_show_that_cannot_ask_runs_as_before(self):
        ev = {"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": "Bash",
              "tool_input": {"command": "as-agreed show"}}
        self.assertIsNone(self.call(ev))  # no call id: no ask, no refusal
        rec = self.rec()
        rec["commitments"][0]["due"] = "no-such-step"  # no owing step; a missing proof route is filled (ASAG-317)
        Path(self.record).write_text(json.dumps(rec, indent=1))
        self.assertIsNone(self.call(dict(ev, tool_use_id="toolu_S2")))  # unsecured: show tells what is missing

    def test_deny_leaves_the_record_unconfirmed(self):
        ev = event("faithful", tool_use_id="toolu_D1")
        self.assertEqual(self.decision(self.call(ev))[0], "ask")
        # Deny: Claude Code does not run the call, so no PostToolUse comes for it; the next call asks again once the
        # moment of the first ask has passed (0.3.4, ASAG-309: the calls of one moment get one dialog)
        self.assertNotIn("confirmed_by", self.rec())
        from as_agreed import hook
        with mock.patch.object(hook.time, "time", return_value=hook.time.time() + hook.ASK_MOMENT + 1):
            self.assertEqual(self.decision(self.call(event("faithful", tool_use_id="toolu_D2")))[0], "ask")
        self.assertNotIn("confirmed_by", self.rec())

    def test_a_post_of_another_call_confirms_nothing(self):
        self.assertEqual(self.decision(self.call(event("faithful", tool_use_id="toolu_B1")))[0], "ask")
        self.post(event("faithful", tool_use_id="toolu_B2"))
        self.post(dict(event("faithful"), tool_name="Read"))  # no id at all
        self.assertNotIn("confirmed_by", self.rec())

    def test_after_the_allow_the_band_counts_the_record(self):
        """ASAG-423 item 5 (N4): right after the Allow the session's band.json holds the record's own state —
        the not-due-yet count and the line under it — never the mode alone."""
        ev = event("faithful", tool_use_id="toolu_B1")
        self.assertEqual(self.decision(self.call(ev))[0], "ask")
        self.post(ev)
        with open(os.path.join(self.folder, "runs", ev["session_id"], "band.json"), encoding="utf-8") as f:
            shown = json.load(f)
        self.assertTrue(shown["labels"])  # a count, never the mode alone
        self.assertIn(f"not due yet {sum(1 for c in self.rec()['commitments'])}", " ".join(shown["labels"]))
        self.assertIn("not due yet", shown["why"])

    def test_a_record_changed_after_the_ask_is_not_confirmed(self):
        ev = event("faithful", tool_use_id="toolu_C1")
        self.assertEqual(self.decision(self.call(ev))[0], "ask")
        rec = self.rec()
        rec["commitments"][0]["limit"]["amount"]["max"] = 99999
        Path(self.record).write_text(json.dumps(rec, indent=1))
        answer = self.post(ev)
        self.assertNotIn("confirmed_by", self.rec())
        self.assertIn("changed", answer["systemMessage"])

    def test_one_allow_confirms_once(self):
        ev = event("faithful", tool_use_id="toolu_E1")
        self.call(ev)
        self.post(ev)
        first = self.rec()
        self.post(ev)  # a repeated event writes nothing new
        self.assertEqual(self.rec(), first)

    def test_a_call_that_breaks_a_term_is_refused_not_asked(self):
        decision, why = self.decision(self.call(event("widened", tool_use_id="toolu_W1")))
        self.assertEqual(decision, "deny")
        self.assertIn("not confirmed", why)
        self.assertIn("WIDENED", why)

    def test_an_event_with_no_id_is_refused_as_before(self):
        decision, why = self.decision(self.call(event("faithful")))
        self.assertEqual(decision, "deny")
        self.assertIn('bin/as-agreed" confirm', why)

    def test_an_unsecured_record_is_refused_with_what_it_lacks(self):
        rec = self.rec()
        rec["commitments"][0]["due"] = "no-such-step"  # no owing step; a missing proof route is filled (ASAG-317)
        Path(self.record).write_text(json.dumps(rec, indent=1))
        decision, why = self.decision(self.call(event("faithful", tool_use_id="toolu_U1")))
        self.assertEqual(decision, "deny")
        self.assertIn("pay-invoice", why)

    # Done when 2: the agent still cannot confirm
    def test_the_agents_own_confirm_is_still_refused(self):
        for command in ("as-agreed confirm", "python3 -m as_agreed confirm", "cd x && as-agreed confirm .as-agreed"):
            ev = {"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                  "tool_use_id": "toolu_R1", "tool_input": {"command": command}}
            decision, why = self.decision(self.call(ev))
            self.assertEqual(decision, "deny", command)
            self.assertIn("only the person", why)
            self.post(ev)
        self.assertNotIn("confirmed_by", self.rec())

    def test_the_agents_file_write_of_confirmed_fields_is_still_refused(self):
        rec = self.rec()
        rec.update(confirmed_by="the person", confirmed_at="2026-12-02T10:00:00+00:00")
        ev = {"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": "Write",
              "tool_use_id": "toolu_F1", "tool_input": {"file_path": self.record, "content": json.dumps(rec)}}
        decision, why = self.decision(self.call(ev))
        self.assertEqual(decision, "deny")
        self.assertIn("only the person writes confirmed_by", why)


if __name__ == "__main__":
    unittest.main()
