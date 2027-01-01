"""ASAG-557: the four small repairs that ship with the consents fix as 0.4.8.

a. pre-tool-use.sh read "Stop" first in the event text, so a PreToolUse call whose own input embeds a Stop line
   (a payment whose command quotes one) was sorted as the end of the turn: with the check broken, or the
   payment's data unreadable, a held payment ran. 0.4.7 stopped it. PreToolUse is read first now; when in doubt
   the call is read as the kind that can be stopped.
b. ${line#~/} and ${AS_AGREED_RECORD#~/} left the tilde in the path (verified: "$HOME/~/..." is not a folder), so
   a record named by a ~/ pointer or env var was never found and the failure stopped every call in Watch. The
   pattern is quoted now: ${line#"~/"}.
c. prompt-submit.sh and the AskUserQuestion branch of pre-tool-use.sh said nothing when python3 or the plugin's
   src failed. Each prints one visible line now; no failure is silent (ASAG-556's rule, closed here).
d. hook.py's bare `raise` outside an except showed "RuntimeError: No active exception to reraise" as the person's
   reason. It raises the read error itself now.

Every order below is invented; no real command text is quoted."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from as_agreed import hook  # noqa: E402
from test_approved import EN_ANSWERS, EN_QUESTIONS, answer_event  # noqa: E402
from test_asag556_consents import TheBrokenCheck, TheBrokenCheckInside, set_mode  # noqa: E402
from test_record_locate import ENV, SH, event  # noqa: E402

TILDE = chr(0x7E)  # "~", kept out of this file's literals so no path here names a home folder


@unittest.skipUnless(SH, "the plugin's command runs under sh")
class TheEventKindIsReadPreToolUseFirst(TheBrokenCheck):
    """Repair (a): the kind is read PreToolUse first, so a call whose own text embeds another event's line cannot
    be sorted as that event while the check is broken — the 0.4.8 card's held payment."""

    def nested(self):
        """A bound call whose tool_input carries a nested object naming another event kind (an agent sending a
        hook payload through a tool): the key is plain JSON, so the shell's grep sees it unescaped."""
        ev = event("faithful")
        ev["tool_input"]["payload"] = {"hook_event_name": "Stop"}
        return ev

    def test_a_held_call_whose_text_names_a_stop_stops_when_the_check_is_broken(self):
        set_mode(self.record, "proactive")
        p = self.run_plugin(self.nested(), {ENV: self.record}, python=self.broken_python())
        self.assertEqual(p.returncode, 2, p.stdout)  # 0.4.7-in-between read Stop first: the payment ran
        self.assertIn("did not run", p.stderr)
        self.assertIn("mode watch", p.stderr)  # how to continue

    def test_a_watch_call_whose_text_names_a_stop_still_passes_with_the_line(self):
        set_mode(self.record, "watch")
        p = self.run_plugin(self.nested(), {ENV: self.record}, python=self.broken_python())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("not checked", p.stdout)
        self.assertIn("Watch", p.stdout)


@unittest.skipUnless(SH, "the plugin's command runs under sh")
class TheRecordNamedByTilde(TheBrokenCheck):
    """Repair (b): a record named by a ~/ pointer or AS_AGREED_RECORD is found when our own check cannot run, so
    Watch runs the call with its one plain line instead of stopping every call (the record never being found)."""

    def under_home(self):
        home = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, True)
        target = os.path.join(home, "orders-557")
        shutil.move(self.record, target)
        self.record = target
        return home, "orders-557"

    def test_the_pointer_names_it_by_tilde_and_watch_runs_the_call(self):
        home, rel = self.under_home()
        set_mode(self.record, "watch")
        self.point(self.work, TILDE + "/" + rel)
        p = self.run_plugin("faithful", {"HOME": home}, python=self.broken_python())
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("not checked", p.stdout)
        self.assertIn("Watch", p.stdout)

    def test_as_agreed_record_names_it_by_tilde_and_watch_runs_the_call(self):
        home, rel = self.under_home()
        set_mode(self.record, "watch")
        p = self.run_plugin("faithful", {"HOME": home, ENV: TILDE + "/" + rel}, python=self.broken_python())
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("not checked", p.stdout)
        self.assertIn("Watch", p.stdout)

    def test_a_real_tilde_pointer_is_found_by_the_working_check_too(self):
        """The quoting changes the shell's failure path only; the working check reads the pointer as before
        (locate.py expands the tilde itself), pinned here so the repair cannot hide behind a broken check."""
        home, rel = self.under_home()
        self.point(self.work, TILDE + "/" + rel)
        deny, why = None, None
        environ = {"CLAUDE_PROJECT_DIR": self.work, "HOME": home, "PATH": os.environ.get("PATH", "")}
        with mock.patch.dict(os.environ, environ, clear=True):
            code = hook.main(json.dumps(event("dropped")))
        self.assertEqual(code, 0)


@unittest.skipUnless(SH, "the plugin's command runs under sh")
class NoFailureIsSilentAnywhere(TheBrokenCheck):
    """Repair (c): the prompt step and the answer-keeping step each say one visible line when they cannot run;
    both still exit 0 (a UserPromptSubmit adds context, an answer is kept after the fact — neither stops work)."""

    def bin_dir(self, python):
        bin_dir = os.path.join(self.dir, "bin")
        os.makedirs(bin_dir, exist_ok=True)
        Path(bin_dir, "python3").write_text(f'#!/bin/sh\nexec "{python}" "$@"\n')
        os.chmod(os.path.join(bin_dir, "python3"), stat.S_IRWXU)
        return bin_dir

    def run_entry(self, group, stdin, env=None):
        entry = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"][group][0]["hooks"][0]
        environ = {"CLAUDE_PROJECT_DIR": self.work, "CLAUDE_PLUGIN_ROOT": str(ROOT),
                   "HOME": os.path.join(self.dir, "home"), **(env or {})}
        os.makedirs(environ["HOME"], exist_ok=True)
        return subprocess.run([SH, "-c", entry["command"]], input=stdin, env=environ, cwd=self.work,
                              capture_output=True, text=True, timeout=60)

    def run_prompt(self, plugin_root=None, python=sys.executable):
        env = {"PATH": self.bin_dir(python) + os.pathsep + os.environ.get("PATH", "")}
        if plugin_root is not None:
            env["CLAUDE_PLUGIN_ROOT"] = str(plugin_root)
        return self.run_entry("UserPromptSubmit", "{}", env)

    def run_answer_post(self, plugin_root=None, python=sys.executable):
        env = {"PATH": self.bin_dir(python) + os.pathsep + os.environ.get("PATH", "")}
        if plugin_root is not None:
            env["CLAUDE_PLUGIN_ROOT"] = str(plugin_root)
        return self.run_entry("PostToolUse", json.dumps(answer_event(EN_QUESTIONS, EN_ANSWERS)), env)

    def test_the_prompt_step_says_one_line_when_src_is_missing(self):
        p = self.run_prompt(plugin_root=self.broken_plugin())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(p.stdout.strip(), "the failure printed nothing")
        self.assertIn("as-agreed", p.stdout)

    def test_the_prompt_step_says_one_line_when_python_crashes(self):
        p = self.run_prompt(python=self.broken_python())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(p.stdout.strip(), "the failure printed nothing")
        self.assertIn("as-agreed", p.stdout)
        self.assertIn("exit 1", p.stdout)

    def test_the_answer_post_says_one_line_when_src_is_missing(self):
        p = self.run_answer_post(plugin_root=self.broken_plugin())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(p.stdout.strip(), "the failure printed nothing")
        self.assertIn("as-agreed", p.stdout)

    def test_the_answer_post_says_one_line_when_python_crashes(self):
        p = self.run_answer_post(python=self.broken_python())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(p.stdout.strip(), "the failure printed nothing")
        self.assertIn("as-agreed", p.stdout)
        self.assertIn("exit 1", p.stdout)


class TheReasonIsTheRealOne(TheBrokenCheckInside):
    """Repair (d): an unreadable delivery in a mode that holds names its real reason, not Python's complaint
    about the bare raise ("No active exception to reraise") — hook.py raised outside its except."""

    def test_an_unreadable_delivery_names_its_real_reason(self):
        set_mode(self.record, "proactive")
        boom = ValueError("cannot read what the call wrote, on purpose")
        with mock.patch.object(hook, "_outputs", side_effect=boom):
            code, out, err = self.run_main(env={ENV: self.record})
        self.assertEqual(code, 2, out)
        self.assertIn("cannot read what the call wrote", err)
        self.assertNotIn("No active exception", err)
        self.assertIn("mode watch", err)  # how to continue


if __name__ == "__main__":
    unittest.main()
