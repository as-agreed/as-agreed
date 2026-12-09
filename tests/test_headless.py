"""Headless sessions (ASAG-397): a session that cannot ask a person is detected, is never blocked waiting for a
confirm, runs the order as Watch, and writes unconfirmed on the receipt with what could not be proven (CORNERSTONE.md
Mechanism line 3). The signal: AS_AGREED_HEADLESS (the runner, CI or a scheduler sets it) or the event's
`permission_mode` `dontAsk` — Claude Code exposes no in-band marker for print mode. Each cell has a paired guard that
pins the interactive behavior it replaces."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import headless as hl  # noqa: E402
from as_agreed.hook import main  # noqa: E402

EXAMPLE = ROOT / "examples" / "plugin-hold"
SH = shutil.which("sh")


def hook_event(name):
    return json.loads((EXAMPLE / "events" / f"{name}.json").read_text())


class Detection(unittest.TestCase):
    def test_the_env_signal_is_honoured(self):
        for v in ("1", "true", "YES", "on"):
            self.assertTrue(hl.is_headless({}, {"AS_AGREED_HEADLESS": v}), v)
        for v in ("0", "false", "", "off"):
            self.assertFalse(hl.is_headless({}, {"AS_AGREED_HEADLESS": v}), v)
        self.assertFalse(hl.is_headless({}, {}))

    def test_dont_ask_is_a_session_that_cannot_ask(self):
        self.assertTrue(hl.is_headless({"permission_mode": "dontAsk"}, {}))
        for m in ("default", "acceptEdits", "bypassPermissions", "plan", ""):
            self.assertFalse(hl.is_headless({"permission_mode": m}, {}), m)
        self.assertTrue(hl.is_headless({"permission_mode": "default"}, {"AS_AGREED_HEADLESS": "1"}))


class NeverBlocked(unittest.TestCase):
    """The plugin's hook on the example order, its record unconfirmed: nobody can Allow here."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.dir), True)
        self.folder = self.dir / ".as-agreed"
        shutil.copytree(str(EXAMPLE / ".as-agreed"), str(self.folder))
        rec = json.loads((self.folder / "record.json").read_text())
        rec["confirmed_by"] = ""
        (self.folder / "record.json").write_text(json.dumps(rec))

    def call(self, name, headless=False, extra=None):
        env = {"CLAUDE_PROJECT_DIR": str(self.dir)}
        if headless:
            env["AS_AGREED_HEADLESS"] = "1"
        env.update(extra or {})
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = main(json.dumps(hook_event(name)))
        self.assertEqual(code, 0, err.getvalue())
        return json.loads(out.getvalue()) if out.getvalue().strip() else None

    def denied(self, answer):
        out = (answer or {}).get("hookSpecificOutput") or {}
        return out.get("permissionDecision") in ("deny", "ask")

    def log(self):
        with open(self.folder / "hook.jsonl") as f:
            return [json.loads(ln) for ln in f]

    def receipts(self):
        with open(self.folder / "runs" / "example" / "receipts.jsonl") as f:
            return [json.loads(ln) for ln in f]

    def test_a_headless_step_is_never_held_at_the_confirm(self):
        answer = self.call("faithful", headless=True)
        self.assertFalse(self.denied(answer), answer)
        self.assertIn(self.log()[-1]["decision"], ("pass", "watch"))

    def test_paired_the_dialog_still_stops_an_interactive_session(self):
        answer = self.call("faithful")
        self.assertTrue(self.denied(answer), answer)
        self.assertIn("not confirmed by a person", (answer or {}).get("hookSpecificOutput", {})
                      .get("permissionDecisionReason", ""))

    def test_a_must_term_loss_is_shown_not_hidden(self):
        answer = self.call("dropped", headless=True)
        self.assertFalse(self.denied(answer), answer)
        self.assertEqual(self.log()[-1]["decision"], "watch")
        self.assertEqual(self.log()[-1]["held"], ["pay-invoice limit.amount DROPPED"])
        line = self.receipts()[-1]
        statuses = [ln.get("status") for ln in line["receipt"]["lines"]]
        self.assertIn("lost", statuses)  # nothing is hidden under Watch

    def test_a_terms_ask_setting_records_without_a_person(self):
        rec = json.loads((self.folder / "record.json").read_text())
        rec["commitments"][0]["setting"] = "ask"
        (self.folder / "record.json").write_text(json.dumps(rec))
        answer = self.call("dropped", headless=True)
        self.assertFalse(self.denied(answer), answer)
        self.assertEqual(self.log()[-1]["decision"], "watch")

    def test_paired_an_ask_setting_still_asks_a_person(self):
        rec = json.loads((self.folder / "record.json").read_text())
        rec["commitments"][0]["setting"] = "ask"
        (self.folder / "record.json").write_text(json.dumps(rec))
        self.assertTrue(self.denied(self.call("dropped")))

    def test_the_receipt_reads_unconfirmed_with_what_could_not_be_proven(self):
        self.call("faithful", headless=True)
        line = self.receipts()[-1]
        self.assertTrue(line["unconfirmed"])
        self.assertIn("could not be proven", line["unconfirmed_why"])

    def test_paired_a_confirmed_session_writes_no_unconfirmed(self):
        rec = json.loads((self.folder / "record.json").read_text())
        rec["confirmed_by"] = "the person"
        (self.folder / "record.json").write_text(json.dumps(rec))
        self.call("faithful")
        self.assertNotIn("unconfirmed", self.receipts()[-1])

    def test_the_hook_never_confirms_the_record_itself(self):
        self.call("faithful", headless=True)
        rec = json.loads((self.folder / "record.json").read_text())
        self.assertEqual(rec["confirmed_by"], "")


@unittest.skipIf(SH is None, "no sh")
class ThePromptLine(unittest.TestCase):
    """The UserPromptSubmit hook under AS_AGREED_HEADLESS: no record is drafted and nobody is asked."""

    def setUp(self):
        self.dir = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, str(self.dir), True)

    def run_hook(self, extra=None):
        env = {k: v for k, v in os.environ.items() if k != "AS_AGREED_RECORD"}
        env.update(CLAUDE_PLUGIN_ROOT=str(ROOT), CLAUDE_PROJECT_DIR=str(self.dir),
                   HOME=str(self.dir / "home"))
        env.update(extra or {})
        return subprocess.run([SH, str(ROOT / "hooks" / "prompt-submit.sh")], input=b"{}",
                              capture_output=True, env=env, cwd=str(self.dir), timeout=30)

    def context(self, p):
        if not p.stdout.strip():
            return ""
        return json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_a_headless_session_is_never_asked_to_draft_or_confirm(self):
        line = self.context(self.run_hook({"AS_AGREED_HEADLESS": "1"}))
        self.assertIn("Watch", line)
        self.assertNotIn("AskUserQuestion", line)
        self.assertNotIn("draft the record with the as-agreed skill", line)

    def test_paired_an_interactive_session_gets_the_draft_line(self):
        line = self.context(self.run_hook())
        self.assertIn("draft the record with the as-agreed skill", line)
        self.assertIn("AskUserQuestion", line)

    def test_a_confirmed_record_gets_nothing_even_headless(self):
        folder = self.dir / ".as-agreed"
        shutil.copytree(str(EXAMPLE / ".as-agreed"), str(folder))
        rec = json.loads((folder / "record.json").read_text())
        rec["confirmed_by"] = "the person"
        (folder / "record.json").write_text(json.dumps(rec))
        self.assertEqual(self.context(self.run_hook({"AS_AGREED_HEADLESS": "1"})), "")


if __name__ == "__main__":
    unittest.main()
