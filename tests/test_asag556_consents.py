"""ASAG-556: the consents a newcomer meets — fail by mode, plain words, fewer hooks.

Yuri, 2026-12-27 evening, binding: "Not fail-open everywhere. If our check fails: in Watch mode let the call
through and say in one plain line that it was not checked; for an act the person asked us to hold, stop and say
why and how to continue. Never fail silently." The designed holds stay exactly as they are: a broken must term
in a bound call still stops, in every mode (test_record_locate and test_asag506 pin those decisions).

The failure split, by the record's mode (mode.py: Watch is the default, D-402):
  - Watch: the call goes through and one plain line says it was not checked, so the marketplace promise
    "Watch, the default, stops nothing" holds even when our own plumbing is broken;
  - Proactive or Ask me: a PreToolUse call stops, with why our check could not run and how to continue;
  - a Stop or PostToolUse event is never blocked by our own failure: the call has run, and a Stop hook that
    exits 2 keeps the agent working — the loop 0.4.7's shell gate had when its python crashed;
  - no failure is silent: every path prints its line.

Fewer hooks where no check is lost (the audit's item b, with the reviewer's finding 2): PreToolUse and
PostToolUse leave out exactly the read-only tools (Read, Glob, Grep — hook.py's READ_ONLY_TOOLS), so every
surface a bound call can travel, an mcp tool included, still reaches the hook; one command serves the three
tool events.

Every order below is invented; no real command text is quoted."""
import contextlib
import io
import json
import os
import re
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

from as_agreed import approved, hook, mode  # noqa: E402
from test_approved import EN_ANSWERS, EN_QUESTIONS, answer_event  # noqa: E402
from test_record_locate import ENV, EXAMPLE, SH, Tree, event  # noqa: E402


def set_mode(record, word):
    Path(os.path.join(record, mode.FILE)).write_text(json.dumps({"mode": word}) + "\n", encoding="utf-8")


@unittest.skipUnless(SH, "the plugin's command runs under sh")
class TheBrokenCheck(Tree):
    """The shell command (hooks.json) when the check cannot run at all: the record's mode decides, and a line
    always shows. 0.4.7 exited 2 — the call does not run — on every one of these paths."""

    def run_plugin(self, ev, env=None, python=sys.executable, plugin_root=None):
        ev = event(ev) if isinstance(ev, str) else ev
        bin_dir = os.path.join(self.dir, "bin")
        os.makedirs(bin_dir, exist_ok=True)
        Path(bin_dir, "python3").write_text(f'#!/bin/sh\nexec "{python}" "$@"\n')
        os.chmod(os.path.join(bin_dir, "python3"), stat.S_IRWXU)
        entry = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]["PreToolUse"][0]["hooks"][0]
        environ = {"PATH": bin_dir + os.pathsep + os.environ.get("PATH", ""), "CLAUDE_PROJECT_DIR": self.work,
                   "CLAUDE_PLUGIN_ROOT": str(plugin_root or ROOT), **(env or {})}
        return subprocess.run([SH, "-c", entry["command"]], input=json.dumps(ev), env=environ, cwd=self.work,
                              capture_output=True, text=True, timeout=60)

    def broken_plugin(self):
        """The plugin's hooks, without its src folder: the check cannot start."""
        plugin = os.path.join(self.dir, "plugin-no-src")
        if not os.path.exists(plugin):
            shutil.copytree(str(ROOT / "hooks"), os.path.join(plugin, "hooks"))
        return plugin

    def broken_python(self):
        broken = os.path.join(self.dir, "broken-python")
        Path(broken).write_text("#!/bin/sh\nexit 1\n")
        os.chmod(broken, stat.S_IRWXU)
        return broken

    def test_watch_lets_the_call_through_with_one_plain_line_when_src_is_missing(self):
        set_mode(self.record, "watch")
        p = self.run_plugin("faithful", {ENV: self.record}, plugin_root=self.broken_plugin())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("not checked", p.stdout)
        self.assertIn("Watch", p.stdout)
        self.assertIn("nothing was compared with the record", p.stdout)

    def test_proactive_stops_the_call_with_why_and_how_when_src_is_missing(self):
        set_mode(self.record, "proactive")
        p = self.run_plugin("faithful", {ENV: self.record}, plugin_root=self.broken_plugin())
        self.assertEqual(p.returncode, 2, p.stdout)
        self.assertIn("did not run", p.stderr)
        self.assertIn("src folder", p.stderr)
        self.assertIn("mode watch", p.stderr)  # how to continue

    def test_watch_lets_the_call_through_with_one_plain_line_when_python_crashes(self):
        set_mode(self.record, "watch")
        p = self.run_plugin("faithful", {ENV: self.record}, python=self.broken_python())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("not checked", p.stdout)
        self.assertIn("python3 exit 1", p.stdout)

    def test_proactive_stops_the_call_with_why_and_how_when_python_crashes(self):
        set_mode(self.record, "proactive")
        p = self.run_plugin("faithful", {ENV: self.record}, python=self.broken_python())
        self.assertEqual(p.returncode, 2, p.stdout)
        self.assertIn("python3 exit 1", p.stderr)
        self.assertIn("mode watch", p.stderr)

    def test_ask_stops_the_call_too_a_failed_check_is_not_a_break_to_show(self):
        set_mode(self.record, "ask")
        p = self.run_plugin("faithful", {ENV: self.record}, python=self.broken_python())
        self.assertEqual(p.returncode, 2, p.stdout)
        self.assertIn("mode watch", p.stderr)

    def test_no_failure_is_silent(self):
        for word in ("watch", "proactive"):
            set_mode(self.record, word)
            p = self.run_plugin("faithful", {ENV: self.record}, plugin_root=self.broken_plugin())
            line = (p.stdout + p.stderr).strip()
            self.assertTrue(line, f"{word}: the failure printed nothing")
            self.assertIn("as-agreed", line)

    def test_a_stop_event_is_never_blocked_by_our_own_failure(self):
        """0.4.7 exited 2 on a Stop when its python crashed, and a Stop hook that exits 2 keeps the agent
        working: the plugin's own broken state could keep the person's agent from ever stopping."""
        set_mode(self.record, "proactive")
        stop = {"hook_event_name": "Stop", "session_id": "s1", "transcript_path": "", "stop_hook_active": False}
        p = self.run_plugin(stop, {ENV: self.record}, python=self.broken_python())
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_a_post_event_is_never_blocked_and_says_it_was_not_checked(self):
        set_mode(self.record, "proactive")
        post = dict(event("faithful"), hook_event_name="PostToolUse", tool_response={"success": True})
        p = self.run_plugin(post, {ENV: self.record}, python=self.broken_python())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("not checked", p.stdout + p.stderr)


class TheBrokenCheckInside(Tree):
    """hook.py's own failure branches: the record's mode decides, and a line always shows (ASAG-556 item 1)."""

    def run_main(self, ev="faithful", env=None):
        ev = event(ev) if isinstance(ev, str) else ev
        environ = {k: v for k, v in os.environ.items() if k != ENV}
        environ.update({"CLAUDE_PROJECT_DIR": self.work}, **(env or {}))
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, environ, clear=True), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = hook.main(json.dumps(ev))
        return code, out.getvalue(), err.getvalue()

    def test_watch_lets_the_call_through_when_the_check_crashes_inside(self):
        set_mode(self.record, "watch")
        with mock.patch.object(hook, "decide", side_effect=RuntimeError("boom on purpose")):
            code, out, err = self.run_main(env={ENV: self.record})
        self.assertEqual(code, 0, err)
        self.assertIn("not checked", out)
        self.assertIn("boom on purpose", out)
        self.assertIn("Watch", out)

    def test_proactive_stops_with_why_and_how_when_the_check_crashes_inside(self):
        set_mode(self.record, "proactive")
        with mock.patch.object(hook, "decide", side_effect=RuntimeError("boom on purpose")):
            code, out, err = self.run_main(env={ENV: self.record})
        self.assertEqual(code, 0, err)
        answer = json.loads(out)
        self.assertEqual(answer["hookSpecificOutput"]["permissionDecision"], "deny")
        why = answer["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("boom on purpose", why)
        self.assertIn("mode watch", why)  # how to continue

    def test_when_even_the_record_cannot_be_found_the_call_stops_with_why_and_how(self):
        """The mode cannot be read when the lookup itself failed, so the call stops — never fail-open on a mode
        we could not see — and the line says why and how to continue."""
        with mock.patch.object(hook, "locate", side_effect=RuntimeError("lookup broken")):
            code, out, err = self.run_main(env={ENV: self.record})
        self.assertEqual(code, 2, out)
        self.assertIn("lookup broken", err)
        self.assertIn("mode watch", err)  # how to continue

    def set_term(self, word):
        path = Path(os.path.join(self.record, "record.json"))
        rec = json.loads(path.read_text(encoding="utf-8"))
        rec["commitments"][0]["setting"] = word
        path.write_text(json.dumps(rec), encoding="utf-8")

    def test_watch_with_a_hold_term_stops_when_the_check_crashes_inside(self):
        """Reviewer finding 1: the setting is plain text in record.json, read without the engine."""
        set_mode(self.record, "watch")
        self.set_term("hold")
        with mock.patch.object(hook, "decide", side_effect=RuntimeError("boom on purpose")):
            code, out, err = self.run_main(env={ENV: self.record})
        self.assertEqual(code, 0, err)
        why = json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("a term with its own hold or ask", why)
        self.assertIn("boom on purpose", why)

    def test_watch_with_an_ask_term_stops_when_the_check_crashes_inside(self):
        set_mode(self.record, "watch")
        self.set_term("ask")
        with mock.patch.object(hook, "decide", side_effect=RuntimeError("boom on purpose")):
            code, out, err = self.run_main(env={ENV: self.record})
        self.assertEqual(code, 0, err)
        why = json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("a term with its own hold or ask", why)


class PlainWords(unittest.TestCase):
    """Every line a newcomer reads says what was agreed, what changed, what to choose (ASAG-556 item 3). The
    internal vocabulary of 0.4.7 — "is not asked again", "of this moment" — is gone."""

    def test_waiting_names_the_choice_not_the_mechanism(self):
        self.assertIn("waiting for the person's answer", hook.WAITING)
        self.assertIn("repeat this call", hook.WAITING)
        self.assertNotIn("is not asked again", hook.WAITING)
        self.assertNotIn("of this moment", hook.WAITING)

    def test_show_alone_says_what_the_person_would_confirm_unseen(self):
        self.assertIn("words they no longer see", hook.SHOW_ALONE)
        self.assertIn("alone, in its own call", hook.SHOW_ALONE)

    def test_confirm_names_whose_act_it_is(self):
        self.assertIn("own terminal", hook.CONFIRM_IS_THE_PERSONS)
        self.assertIn("may not run", hook.CONFIRM_IS_THE_PERSONS)
        self.assertNotIn("an agent's call", hook.CONFIRM_IS_THE_PERSONS)

    def test_the_failure_lines_carry_why_and_how(self):
        for text in (hook.NOT_CHECKED_LINE, hook.CHECK_FAILED_HELD):
            self.assertIn("could not run", text)
            self.assertIn("nothing was compared with the record", text.lower())
        self.assertIn("how to continue", hook.CHECK_FAILED_HELD.lower())
        self.assertIn("mode watch", hook.CHECK_FAILED_HELD)


class FewerHooksWhereNoCheckIsLost(unittest.TestCase):
    """hooks.json after ASAG-556: four entries, two commands; the matchers leave out exactly the read-only
    tools, so a new surface a bound call can travel is covered by construction, never a silent gap."""

    def hooks_json(self):
        return json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]

    def watched(self):
        return set(hook.WRITE_TOOLS) | set(hook.HANDOFF_TOOLS) | {"Bash"}

    def test_four_entries_two_commands(self):
        h = self.hooks_json()
        groups = [g for groups in h.values() for g in groups]
        entries = [e for g in groups for e in g["hooks"]]
        self.assertEqual(len(groups), 4)                     # 0.4.7 registered five
        self.assertEqual(len({e["command"] for e in entries}), 2)  # 0.4.7 served three commands
        for e in entries:
            self.assertTrue(e.get("statusMessage", "").startswith("As-Agreed"), e["command"])

    def test_no_command_registers_approved_sh_any_more(self):
        self.assertNotIn("approved.sh", (ROOT / "hooks" / "hooks.json").read_text())
        self.assertFalse((ROOT / "hooks" / "approved.sh").exists())

    def test_pretooluse_leaves_out_exactly_the_read_only_tools(self):
        """Reviewer finding 2: the matcher must not lose a surface a bound call can travel (an mcp tool among
        them); it leaves out exactly the read-only tools, which no check ever held."""
        entry = self.hooks_json()["PreToolUse"][0]
        rx = re.compile(entry["matcher"])  # Claude Code tests a matcher the way re.search does, not fullmatch
        for tool in self.watched() | {"AskUserQuestion", "mcp__bank__pay", "WebFetch", "WebSearch", "SlashCommand",
                                      "TodoWrite"}:
            self.assertTrue(rx.search(tool), tool)
        for tool in ("Read", "Glob", "Grep"):
            self.assertFalse(rx.search(tool), tool)  # 0.4.7 matched "*": read-only calls paid the start too

    def test_posttooluse_adds_the_persons_answers_to_the_same_surfaces(self):
        entry = self.hooks_json()["PostToolUse"][0]
        rx = re.compile(entry["matcher"])  # as Claude Code tests it (re.search, not fullmatch)
        for tool in self.watched() | {"AskUserQuestion", "mcp__bank__pay"}:
            self.assertTrue(rx.search(tool), tool)
        for tool in ("Read", "Glob", "Grep"):
            self.assertFalse(rx.search(tool), tool)
        self.assertIn("pre-tool-use.sh", entry["hooks"][0]["command"])


@unittest.skipUnless(SH, "the plugin's command runs under sh")
class TheNarrowedEntryStillDecides(TheBrokenCheck):
    """The one PreToolUse entry still decides a bound Bash call both ways after the matchers narrowed
    (test_record_locate.ThePluginCommand holds the same through its own machinery)."""

    def test_dropped_is_denied_and_faithful_passes(self):
        from test_record_locate import FAITHFUL, denied

        p = self.run_plugin("dropped", {ENV: self.record})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(denied(json.loads(p.stdout) if p.stdout.strip() else None)[0])
        p = self.run_plugin("faithful", {ENV: self.record})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["systemMessage"], "as-agreed: " + FAITHFUL)


@unittest.skipUnless(SH, "the plugin's command runs under sh")
class TheAnswersKeepFlowing(unittest.TestCase):
    """The person's answers are kept by the same command, with no approved.sh entry of its own (ASAG-556 item 4):
    one PostToolUse entry serves both, and the AskUserQuestion post routes to the approved module."""

    def test_an_ask_user_question_post_through_the_one_command_keeps_the_answer(self):
        home = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, str(home), True)
        work = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, str(work), True)
        entry = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]["PostToolUse"][0]["hooks"][0]
        env = dict(os.environ, HOME=str(home), CLAUDE_PROJECT_DIR=str(work), CLAUDE_PLUGIN_ROOT=str(ROOT))
        p = subprocess.run([SH, "-c", entry["command"]], input=json.dumps(answer_event(EN_QUESTIONS, EN_ANSWERS)),
                           env=env, cwd=str(work), capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        ledgers = list((home / ".as-agreed" / "approved").glob("*.jsonl"))
        self.assertEqual(len(ledgers), 1)
        rows = [json.loads(x) for x in ledgers[0].read_text(encoding="utf-8").splitlines() if x.strip()]
        self.assertEqual([r.get("kind") for r in rows], ["answer"])


@unittest.skipUnless(SH, "the plugin's command runs under sh")
class ATermsOwnSettingSurvivesTheBrokenCheck(TheBrokenCheck):
    """Reviewer finding 1 (ASAG-556): a term's own hold or ask setting stops the call even in Watch when our
    check cannot run — the setting is plain text in record.json, read without the engine, because the engine is
    what may be broken. Yuri's rule: an act the person asked us to hold stops, with why and how to continue."""

    def set_term(self, word):
        path = Path(os.path.join(self.record, "record.json"))
        rec = json.loads(path.read_text(encoding="utf-8"))
        rec["commitments"][0]["setting"] = word
        path.write_text(json.dumps(rec), encoding="utf-8")

    def broken(self, word, **kw):
        self.set_term(word)
        p = self.run_plugin("faithful", {ENV: self.record}, **kw)
        self.assertEqual(p.returncode, 2, p.stdout)
        self.assertIn("did not run", p.stderr)
        self.assertIn("repair the plugin", p.stderr)  # how to continue
        return p

    def test_watch_with_a_hold_term_stops_when_src_is_missing(self):
        set_mode(self.record, "watch")
        self.broken("hold", plugin_root=self.broken_plugin())

    def test_watch_with_a_hold_term_stops_when_python_crashes(self):
        set_mode(self.record, "watch")
        self.assertIn("python3 exit 1", self.broken("hold", python=self.broken_python()).stderr)

    def test_watch_with_an_ask_term_stops_when_src_is_missing(self):
        set_mode(self.record, "watch")
        self.broken("ask", plugin_root=self.broken_plugin())

    def test_watch_with_an_ask_term_stops_when_python_crashes(self):
        set_mode(self.record, "watch")
        self.assertIn("python3 exit 1", self.broken("ask", python=self.broken_python()).stderr)


@unittest.skipUnless(SH, "the plugin's command runs under sh")
class TheMatcherDeliversABoundMcpCall(Tree):
    """Reviewer finding 2 (ASAG-556): the registered matcher must still deliver a bound mcp__bank__pay call, and
    the hook must stop it when it breaks the term — 0.4.7 stopped it; the narrowed matcher may not lose it."""

    def test_a_bound_mcp_payment_that_breaks_the_term_is_stopped(self):
        from as_agreed import capture
        rpath = Path(os.path.join(self.record, "record.json"))
        rec = json.loads(rpath.read_text(encoding="utf-8"))
        bpath = Path(os.path.join(self.record, "binding.json"))
        binding = json.loads(bpath.read_text(encoding="utf-8"))
        binding["steps"][0]["tool"] = "mcp__bank__pay"
        bpath.write_text(json.dumps(binding), encoding="utf-8")
        rpath.write_text(json.dumps(capture._confirmed(rec, binding, "the person who gave the order")),
                         encoding="utf-8")
        entry = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]["PreToolUse"][0]["hooks"][0]
        matcher = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]["PreToolUse"][0]["matcher"]
        self.assertTrue(re.search(matcher, "mcp__bank__pay"))  # the registered matcher delivers this call
        ev = dict(event("dropped"), tool_name="mcp__bank__pay")
        p = subprocess.run([SH, "-c", entry["command"]], input=json.dumps(ev),
                           env={"CLAUDE_PROJECT_DIR": self.work, "CLAUDE_PLUGIN_ROOT": str(ROOT),
                                "PATH": os.environ.get("PATH", ""), ENV: self.record},
                           cwd=self.work, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        answer = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual(answer["permissionDecision"], "deny")
        self.assertIn("pay-invoice", answer["permissionDecisionReason"])


if __name__ == "__main__":
    unittest.main()
