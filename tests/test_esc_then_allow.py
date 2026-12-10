"""ASAG-443 (Tester's walk of `469d137`, finding 2): Esc at the confirm dialog, then Allow — the confirm lands, but
the turn ends on the agent's cached draft state: no close is written (nothing was checked yet), so the newest
As-Agreed word in its context stayed the earlier turn's paused line, and the agent asked for the confirm again.

The turn end reads the confirm from `record.json` on disk, never from the turn: once the record is confirmed and
nothing is checked, the Stop hook states the confirm it reads now. The paused line keeps its own cases: a draft, and
a record changed after its confirm."""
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
from as_agreed import hook  # noqa: E402

EXAMPLE = ROOT / "examples" / "plugin-hold"


def event(name, **kw):
    ev = json.loads((EXAMPLE / "events" / f"{name}.json").read_text())
    ev.update(kw)
    return ev


class EscThenAllow(unittest.TestCase):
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
            self.assertEqual(hook.main(json.dumps(ev)), 0)
        return json.loads(out.getvalue()) if out.getvalue().strip() else None

    def decision(self, answer):
        out = (answer or {}).get("hookSpecificOutput") or {}
        return out.get("permissionDecision"), out.get("permissionDecisionReason", "")

    def rec(self):
        return json.loads(Path(self.record).read_text())

    def post(self, ev):
        return self.call(dict(ev, hook_event_name="PostToolUse", tool_response={"success": True}))

    def stop(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(hook.main(json.dumps({"hook_event_name": "Stop",
                                                   "session_id": event("faithful")["session_id"]})), 0)
        return out.getvalue()

    def esc_then_allow(self):
        """The walk's sequence: the dialog asks, the person presses Esc (no PostToolUse, the record stays a draft);
        later in the same session the next dialog is asked and Allowed — the confirm path runs."""
        self.assertEqual(self.decision(self.call(event("faithful", tool_use_id="toolu_E1")))[0], "ask")
        self.assertNotIn("confirmed_by", self.rec())  # Esc: nothing is written
        from as_agreed import hook as h
        with mock.patch.object(h.time, "time", return_value=h.time.time() + h.ASK_MOMENT + 1):
            self.assertEqual(self.decision(self.call(event("faithful", tool_use_id="toolu_E2")))[0], "ask")
            self.post(event("faithful", tool_use_id="toolu_E2"))
        self.assertTrue(str(self.rec().get("confirmed_by") or "").strip())
        self.assertIsNone(capture.stale(self.folder, self.rec()))

    def test_after_esc_then_allow_the_turn_end_states_the_confirm_it_reads_from_disk(self):
        """The turn ends with nothing checked yet: no close can be tallied, and the last As-Agreed word names the
        confirm now on disk — never the earlier turn's paused words."""
        self.esc_then_allow()
        out = self.stop()
        self.assertIn("systemMessage", out)
        self.assertIn("confirmed by", out)
        self.assertIn(self.rec()["confirmed_by"], out)
        self.assertNotIn("Paused", out)
        self.assertNotIn("! as-agreed confirm", out)

    def test_after_esc_then_allow_a_turn_with_a_checked_step_keeps_the_close(self):
        """With a checked step the close line speaks, as before: the new words only fill the turn end where no
        close exists."""
        self.esc_then_allow()
        self.call(event("faithful", tool_use_id="toolu_E3"))  # the bound step passes against the confirmed record
        out = self.stop()
        self.assertIn("Statement", out)
        self.assertNotIn("Paused", out)

    def test_the_allowing_call_tells_the_model_the_confirm_landed(self):
        """Review round 1 (ASAG-443 item 3): the person-facing systemMessage shows after the agent has already
        answered, and the person, not the model, reads it. At the allowing call itself the hook tells the model,
        through hookSpecificOutput.additionalContext: the record is confirmed now, and any `as-agreed show`
        output it read earlier is older."""
        self.assertEqual(self.decision(self.call(event("faithful", tool_use_id="toolu_E1")))[0], "ask")
        from as_agreed import hook as h
        with mock.patch.object(h.time, "time", return_value=h.time.time() + h.ASK_MOMENT + 1):
            self.assertEqual(self.decision(self.call(event("faithful", tool_use_id="toolu_E2")))[0], "ask")
        out = self.post(event("faithful", tool_use_id="toolu_E2"))
        ctx = ((out or {}).get("hookSpecificOutput") or {}).get("additionalContext") or ""
        self.assertIn("confirmed", ctx)
        self.assertIn("show", ctx)  # the older show output is named as older
        self.assertIn(self.rec()["confirmed_by"], ctx)

    def test_another_call_after_the_allow_carries_no_second_context(self):
        """One Allow, one notice: a later PostToolUse on the confirmed record adds nothing."""
        self.esc_then_allow()
        out = self.post(event("faithful", tool_use_id="toolu_E3"))
        self.assertIsNone(((out or {}).get("hookSpecificOutput") or {}).get("additionalContext"))

    def test_a_turn_that_ends_on_a_draft_still_says_paused(self):
        """No confirm yet: the paused line is the turn's last word, unchanged."""
        self.assertEqual(self.decision(self.call(event("faithful", tool_use_id="toolu_E4")))[0], "ask")
        out = self.stop()
        self.assertIn("Paused", out)
        self.assertNotIn("confirmed by", out)


if __name__ == "__main__":
    unittest.main()
