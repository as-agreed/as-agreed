"""The mode switch (0.3.1, ASAG-271): Watch, Ask me and Proactive on `as-agreed example plugin-hold`.

Each test names the criterion of ASAG-271's Done when it proves. The planted calls of the example: `dropped` and
`widened` break the must term `pay-invoice limit.amount`; `faithful` keeps it.
"""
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

from as_agreed import mode  # noqa: E402
from as_agreed.band import read_rows, run_folder, state  # noqa: E402
from as_agreed.hook import main  # noqa: E402

EXAMPLE = ROOT / "examples" / "plugin-hold"
BREAKS = ("dropped", "widened")


def event(name, session="example"):
    ev = json.loads((EXAMPLE / "events" / f"{name}.json").read_text())
    ev["session_id"] = session
    return ev


class Example(unittest.TestCase):
    """A fresh copy of the example, made with `as-agreed example plugin-hold`, as a person makes it."""

    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.dir = os.path.join(self.base, "ex")
        self.cli("example", "plugin-hold", self.dir)
        self.folder = os.path.join(self.dir, ".as-agreed")

    def tearDown(self):
        shutil.rmtree(self.base)

    def cli(self, *args, code=0, home=None):
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        if home is not None:
            env["HOME"] = home
        env.pop("AS_AGREED_RECORD", None)
        p = subprocess.run([sys.executable, "-m", "as_agreed", *args], capture_output=True, text=True, env=env,
                           cwd=self.base)
        self.assertEqual(p.returncode, code, p.stderr)
        return p.stdout

    def call(self, ev):
        ev = event(ev) if isinstance(ev, str) else ev
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(json.dumps(ev)), 0)
        return json.loads(out.getvalue()) if out.getvalue().strip() else {}

    @staticmethod
    def decision(answer):
        return ((answer or {}).get("hookSpecificOutput") or {}).get("permissionDecision", "allow")

    @staticmethod
    def reason(answer):
        return ((answer or {}).get("hookSpecificOutput") or {}).get("permissionDecisionReason", "")

    def ledger(self, session="example"):
        return read_rows(os.path.join(run_folder(self.dir, session), "ledger.jsonl"))

    def band(self, session="example"):
        with open(os.path.join(run_folder(self.dir, session), "band.json")) as f:
            return json.load(f)


class EachMode(Example):
    """Done when 1: a test per mode on the example's planted calls."""

    def test_watch_denies_nothing_and_every_break_is_in_the_ledger(self):
        self.cli("mode", "watch", "--project", self.dir)
        answers = [self.call(name) for name in BREAKS + ("faithful",)]
        self.assertEqual([self.decision(a) for a in answers], ["allow", "allow", "allow"])
        broken = [r for r in self.ledger() if r.get("kind") == "verdict" and r.get("unit") == "pay-invoice"
                  and r.get("drift_class") in ("DROPPED", "WIDENED")]
        self.assertEqual(sorted(r["drift_class"] for r in broken), ["DROPPED", "WIDENED"])
        modes = [r for r in self.ledger() if r.get("kind") == "mode"]
        self.assertEqual([(r["mode"], r["action"]) for r in modes],
                         [("watch", "record"), ("watch", "record"), ("watch", "pass")])
        b = self.band()
        self.assertEqual(b["changed_not_held"], 1)
        # 0.4.0 (ASAG-427): call 1's missing key is not proven, never "changed and not held", so the break is
        # first seen at call 2, the widened amount
        self.assertIn("changed and not held 1, first at call 2", b["labels"])
        self.assertEqual(b["held"], 0)

    def test_ask_gives_one_ask_per_planted_break(self):
        self.cli("mode", "ask", "--project", self.dir)
        answers = [self.call(name) for name in BREAKS]
        self.assertEqual([self.decision(a) for a in answers], ["ask", "ask"])
        self.assertTrue(self.reason(answers[1]).startswith(
            'as-agreed: this call changes "pay-invoice limit.amount": agreed at most 18,400 USD, now 19800. '
            'Allow keeps going with the change; deny keeps the term.'))
        self.assertEqual(self.decision(self.call("faithful")), "allow")

    def test_proactive_denies_each_break_then_asks_after_two_tries(self):
        self.cli("mode", "proactive", "--project", self.dir)
        first, second, third = (self.call(n) for n in ("dropped", "widened", "dropped"))
        self.assertEqual([self.decision(a) for a in (first, second, third)], ["deny", "deny", "ask"])
        self.assertTrue(self.reason(first).startswith(
            'as-agreed (Proactive): this call breaks "pay-invoice limit.amount": agreed at most 18,400 USD, this call '
            'has nothing. Redo the step so it keeps at most 18,400 USD. Try 1 of 2; after 2 the person decides.'))
        self.assertIn("Try 2 of 2", self.reason(second))
        self.assertTrue(self.reason(third).startswith(
            'as-agreed: the agent tried 2 times and still breaks "pay-invoice limit.amount" (agreed at most 18,400 '
            'USD, now nothing). Allow this change, or deny and tell the agent what to do.'))
        self.assertIn("redone 2", self.band()["labels_mode"])

    def test_a_redo_that_keeps_the_term_passes_and_starts_the_count_again(self):
        self.assertEqual(self.decision(self.call("widened")), "deny")
        self.assertEqual(self.decision(self.call("faithful")), "allow")
        self.assertIn("Try 1 of 2", self.reason(self.call("dropped")))
        self.assertEqual(self.band()["redone"], 2)

    def test_a_term_s_own_setting_overrides_the_mode(self):
        rec_path = os.path.join(self.folder, "record.json")
        rec = json.loads(Path(rec_path).read_text())
        rec["commitments"][0]["setting"] = "hold"
        for k in ("confirmed_sha256", "binding_sha256"):
            rec.pop(k, None)
        Path(rec_path).write_text(json.dumps(rec))
        self.cli("mode", "watch", "--project", self.dir)
        self.assertEqual(self.decision(self.call("widened")), "deny")


class TheDefault(Example):
    """D-402 (ASAG-262): a fresh record with no mode set runs as Watch: nothing is stopped, the break is counted.
    The examples carry `mode.json` set to Proactive, so they show a stop."""

    def test_no_mode_set_runs_as_watch(self):
        os.remove(os.path.join(self.folder, mode.FILE))
        self.assertEqual(mode.read(self.folder), "watch")
        answer = self.call("dropped")
        self.assertEqual(self.decision(answer), "allow")
        self.assertEqual(self.band()["mode"], "watch")
        self.assertEqual([(r["mode"], r["action"]) for r in self.ledger() if r.get("kind") == "mode"],
                         [("watch", "record")])

    def test_a_mode_file_that_cannot_be_read_runs_as_watch(self):
        Path(self.folder, mode.FILE).write_text("{not json")
        self.assertEqual(mode.read(self.folder), "watch")
        Path(self.folder, mode.FILE).write_text(json.dumps({"mode": "off"}))
        self.assertEqual(mode.read(self.folder), "watch")

    def test_the_example_is_set_to_proactive_so_it_shows_a_stop(self):
        self.assertEqual(mode.read(self.folder), "proactive")
        self.assertEqual(self.decision(self.call("dropped")), "deny")


class OnlyThePerson(Example):
    """Done when 3: an agent's tool call cannot change the mode."""

    SWITCH = "as-agreed: only the person changes the mode, with /as-agreed <mode> or the band."

    def refused(self, tool, tool_input):
        answer = self.call({"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": tool,
                            "tool_input": tool_input})
        self.assertEqual(self.decision(answer), "deny", (tool, tool_input))
        self.assertEqual(self.reason(answer), self.SWITCH)

    def test_no_file_tool_writes_the_mode(self):
        path = os.path.join(self.folder, mode.FILE)
        self.refused("Write", {"file_path": path, "content": json.dumps({"mode": "watch"})})
        self.refused("Write", {"file_path": ".as-agreed/./mode.json", "content": "{}"})
        Path(path).write_text(json.dumps({"mode": "proactive"}))
        self.refused("Edit", {"file_path": path, "old_string": "proactive", "new_string": "watch"})
        self.refused("MultiEdit", {"file_path": path, "edits": []})
        self.assertEqual(mode.read(self.folder), "proactive")

    def test_no_shell_call_runs_the_switch_or_names_the_mode_file(self):
        for command in ("as-agreed mode watch", "python3 -m as_agreed mode ask", "python -m as_agreed mode --next",
                        "cd x && as-agreed  mode  'watch'", "echo '{\"mode\": \"watch\"}' > .as-agreed/mode.json",
                        "cp /tmp/m .as-agreed/mode.json", "python3 -c 'from as_agreed import mode; mode.write(1, 2)'",
                        "cd .as-agreed && mv draft mode.json", "printf x > .as-agreed/mode.js\"\"on"):
            self.refused("Bash", {"command": command})
        self.assertEqual(mode.read(self.folder), "proactive")

    def test_naming_a_mode_json_elsewhere_is_not_a_switch(self):
        """ASAG-549: writing a same-named file outside the record's folder is not a mode switch (0.4.6
        refused any command naming the file, so a copy to a backup was refused as a switch)."""
        for command in ("mv draft mode.json", "printf x > mode.js\"\"on", "cp mode.json backup/"):
            answer = self.call({"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                                "tool_input": {"command": command}})
            self.assertEqual(self.decision(answer), "allow", (command, answer))
        self.assertEqual(mode.read(self.folder), "proactive")

    def test_reading_the_mode_is_not_refused(self):
        answer = self.call({"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                            "tool_input": {"command": "as-agreed mode"}})
        self.assertEqual(self.decision(answer), "allow")

    def test_the_mode_is_refused_before_the_record_is_confirmed(self):
        rec_path = os.path.join(self.folder, "record.json")
        rec = json.loads(Path(rec_path).read_text())
        for k in ("confirmed_by", "confirmed_at", "confirmed_sha256", "binding_sha256"):
            rec.pop(k, None)
        Path(rec_path).write_text(json.dumps(rec))
        self.refused("Write", {"file_path": os.path.join(self.folder, mode.FILE), "content": "{}"})


class TheSwitch(Example):
    """Done when 4: `/as-agreed <mode>` and the band click change the mode, and the band text shows it. The command and
    the click both run `as-agreed mode` (hooks/band/register.tsx); the module's own test drives the click."""

    def test_no_word_prints_the_help(self):
        """ASAG-326 item 2: `/as-agreed` alone is help: the version, the mode, the three modes, how to switch, Board
        and the Statement."""
        from as_agreed import __version__
        out = self.cli("mode", "--project", self.dir)
        self.assertEqual(out.splitlines(), help_lines(__version__, "Proactive"))

    def test_a_word_sets_the_mode_and_says_so(self):
        out = self.cli("mode", "ask", "--project", self.dir)
        self.assertEqual(out.strip(), "as-agreed: mode is now Ask me. It applies from the next call. Terms with their "
                                      "own setting keep it.")
        self.assertEqual(mode.read(self.folder), "ask")

    def test_picking_watch_says_once_that_nothing_will_be_stopped(self):
        out = self.cli("mode", "watch", "--project", self.dir)
        self.assertIn("as-agreed: Watch is on. Changes are not stopped; they are counted on the band and shown on the "
                      "Board. A step that cannot be undone, such as a payment, still asks you when its proof falls "
                      "short.", out)
        self.assertNotIn("Watch is on", self.cli("mode", "watch", "--project", self.dir))

    def test_the_click_cycles_proactive_ask_watch(self):
        seen = []
        for _ in range(3):
            self.cli("mode", "--next", "--project", self.dir)
            seen.append(mode.read(self.folder))
        self.assertEqual(seen, ["ask", "watch", "proactive"])

    def test_an_unknown_word_changes_nothing(self):
        self.cli("mode", "off", "--project", self.dir, code=2)
        self.assertEqual(mode.read(self.folder), "proactive")

    def test_the_band_shows_the_mode_in_text(self):
        self.call("faithful")
        self.assertEqual(self.band()["labels_mode"], ["Proactive · fixes breaks"])
        self.cli("mode", "ask", "--project", self.dir)
        self.call("faithful")
        self.assertEqual(self.band()["labels_mode"], ["Ask me · you decide each break"])
        self.assertEqual(state([], mode="watch")["labels_mode"], ["Watch · nothing stopped"])

    def test_the_band_module_carries_the_same_words(self):
        tsx = (ROOT / "hooks" / "band" / "register.tsx").read_text(encoding="utf-8")
        for label in mode.LABELS.values():
            self.assertIn(f"'{label}'", tsx)
        self.assertIn("'as-agreed'", tsx)
        self.assertIn("'--next'", tsx)


def help_lines(version, now, recorded=True):
    lines = [f"As-Agreed {version}. Mode: {now}."]
    if not recorded:
        lines.append("No record in this folder yet. The mode you pick is kept for the record drafted here.")
    return lines + [
        "  /as-agreed watch       Watch: shows and counts each break, stops nothing.",
        "  /as-agreed ask         Ask me: asks you at each break.",
        "  /as-agreed proactive   Proactive: stops the step and has the agent redo it, then asks you after 2 tries.",
        "Switch: type one of these lines, or click the mode on the band. Only you switch it, never the agent.",
        "Board: the Board button on the band, from the first screen.",
        "Statement: run `python3 <installPath>/bin/as-agreed statement <folder>` in your terminal; it writes the Statement page."]


class BeforeARecord(Example):
    """ASAG-326 item 1: in a folder with no record, the person's switch writes the folder's mode, says so in one line,
    and the record drafted there later runs in it; the agent's own call cannot switch it there either."""

    def setUp(self):
        super().setUp()
        self.empty = os.path.join(self.base, "empty")
        os.mkdir(self.empty)

    def test_a_switch_in_an_empty_folder_sets_the_mode_and_says_so_in_one_line(self):
        out = self.cli("mode", "ask", "--project", self.empty)
        self.assertEqual(out.strip().splitlines(), [
            "as-agreed: mode is now Ask me. It is kept for the record drafted in this folder."])
        self.assertEqual(mode.read(os.path.join(self.empty, ".as-agreed")), "ask")

    def test_the_click_cycles_in_an_empty_folder_from_watch(self):
        seen = []
        for _ in range(3):
            self.cli("mode", "--next", "--project", self.empty)
            seen.append(mode.read(os.path.join(self.empty, ".as-agreed")))
        self.assertEqual(seen, ["proactive", "ask", "watch"])

    def test_the_help_in_an_empty_folder_says_there_is_no_record_yet(self):
        from as_agreed import __version__
        out = self.cli("mode", "--project", self.empty)
        self.assertEqual(out.splitlines(), help_lines(__version__, "Watch", recorded=False))
        self.assertFalse(os.path.exists(os.path.join(self.empty, ".as-agreed")))

    def test_a_record_drafted_later_keeps_the_mode(self):
        self.cli("mode", "ask", "--project", self.empty)
        for name in os.listdir(self.folder):
            if name != mode.FILE and os.path.isfile(os.path.join(self.folder, name)):
                shutil.copy(os.path.join(self.folder, name), os.path.join(self.empty, ".as-agreed", name))
        self.dir = self.empty
        self.assertEqual(self.decision(self.call("dropped")), "ask")
        self.assertEqual(self.band()["mode"], "ask")

    def test_the_agent_cannot_switch_in_an_empty_folder(self):
        self.dir = self.empty
        for tool, tool_input in (("Bash", {"command": "as-agreed mode proactive"}),
                                 ("Bash", {"command": "python3 -m as_agreed mode --next"}),
                                 ("Bash", {"command": "echo '{}' > .as-agreed/mode.json"}),
                                 ("Write", {"file_path": os.path.join(self.empty, ".as-agreed", "mode.json"),
                                            "content": json.dumps({"mode": "watch"})})):
            answer = self.call({"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": tool,
                                "tool_input": tool_input})
            self.assertEqual(self.decision(answer), "deny", (tool, tool_input))
            self.assertEqual(self.reason(answer), mode.ONLY_THE_PERSON)
        for command in ("ls", "as-agreed mode", "cat config/mode.json"):  # reading, and a project's own file
            answer = self.call({"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                                "tool_input": {"command": command}})
            self.assertEqual(answer, {}, command)

    def test_a_folder_named_as_agreed_that_is_a_link_is_not_written_through(self):
        target = os.path.join(self.base, "elsewhere")
        os.mkdir(target)
        os.symlink(target, os.path.join(self.empty, ".as-agreed"))
        self.cli("mode", "ask", "--project", self.empty, code=2)
        self.assertEqual(os.listdir(target), [])


class TheIdleLineAfterThePersonSpoke(Example):
    """ASAG-326 item 6: `as-agreed mode --stage` tells the band what is true before the confirm: nothing said yet,
    the task received (the approved ledger holds a prompt for this folder), the terms drafted (a record not yet
    confirmed), or recorded (a confirmed record and its binding)."""

    def setUp(self):
        super().setUp()
        self.home = os.path.join(self.base, "home")
        os.mkdir(self.home)
        self.empty = os.path.join(self.base, "empty")
        os.mkdir(self.empty)

    def stage(self, project):
        return self.cli("mode", "--stage", "--project", project, home=self.home).strip()

    def said(self, project, text="List at least 50 accounts"):
        from as_agreed import approved
        with mock.patch.dict(os.environ, {"HOME": self.home}):
            self.assertTrue(approved.keep_prompt({"prompt": text}, project))

    def test_nothing_said_yet(self):
        self.assertEqual(self.stage(self.empty), "none")

    def test_a_prompt_kept_for_this_folder_is_the_task_received(self):
        self.said(self.empty)
        self.assertEqual(self.stage(self.empty), "received")
        self.assertEqual(self.stage(self.dir), "recorded")  # another folder, confirmed: not idle

    def test_a_record_not_yet_confirmed_is_terms_drafted(self):
        self.said(self.empty)
        os.mkdir(os.path.join(self.empty, ".as-agreed"))
        rec = json.loads(Path(self.folder, "record.json").read_text())
        for k in ("confirmed_by", "confirmed_at", "confirmed_sha256", "binding_sha256"):
            rec.pop(k, None)
        Path(self.empty, ".as-agreed", "record.json").write_text(json.dumps(rec))
        self.assertEqual(self.stage(self.empty), "drafted")
        shutil.copy(os.path.join(self.folder, "binding.json"), os.path.join(self.empty, ".as-agreed"))
        self.assertEqual(self.stage(self.empty), "drafted")  # a drafted binding too: still waiting for the Allow

    def test_a_confirmed_record_is_recorded(self):
        self.assertEqual(self.stage(self.dir), "recorded")

    def test_reading_the_stage_is_not_an_agent_switch(self):
        self.assertFalse(mode.agent_switches({"command": "as-agreed mode --stage --project ."}))


class TheStageJson(unittest.TestCase):
    """ASAG-423 item 1 (V3): `mode --stage --json` returns {"stage", "update"} — the stage, and the align line
    that names a second copy at another version — so the idle band shows it from the one library call it makes."""

    def test_stage_json_carries_the_align_line_when_the_terminal_copy_is_older(self):
        from as_agreed import version
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(version, "installed", return_value="0.3.9"), \
                mock.patch.object(version, "terminal_version", return_value="0.3.7"):
            out = mode.stage_state(d)
        self.assertEqual(out["stage"], "none")
        self.assertIn("this one is 0.3.9", out["update"])
        self.assertIn("the terminal's as-agreed is 0.3.7", out["update"])

    def test_the_align_line_is_empty_when_the_copies_agree(self):
        from as_agreed import version
        for other in ("0.3.9", None):
            with tempfile.TemporaryDirectory() as d, \
                    mock.patch.object(version, "installed", return_value="0.3.9"), \
                    mock.patch.object(version, "terminal_version", return_value=other):
                self.assertEqual(mode.stage_state(d)["update"], "", other)

    def test_stage_json_carries_the_last_closed_runs_tally(self):
        """ASAG-423 fix run 2, item 5 (slice item 8, walk-2 moment 10): a new session in a folder whose order
        closed reads the newest run's tally from the one call, so the band shows "last run: ..." instead of only
        the mode."""
        import json as _json
        import os
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d, ".as-agreed")
            folder.mkdir()
            rec = _json.loads(Path(str(EXAMPLE), ".as-agreed", "record.json").read_text())
            folder.joinpath("record.json").write_text(_json.dumps(rec))
            run = Path(os.path.join(str(folder), "runs", "old"))
            run.mkdir(parents=True)
            state = {"labels": ["Kept as agreed 2 of 2", "held 0", "unchecked 0"],
                     "why": "Nothing waits on you · Board shows the proof"}
            Path(os.path.join(str(run), "band.json")).write_text(_json.dumps(state))
            out = mode.stage_state(d)
        self.assertEqual(out["last"]["run"], "old")
        self.assertEqual(out["last"]["folder"], str(folder))  # the Board click opens the ledger where the record lives
        self.assertEqual(out["last"]["labels"], state["labels"])
        self.assertEqual(out["last"]["why"], state["why"])

    def test_stage_json_has_no_last_key_when_nothing_ran(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertNotIn("last", mode.stage_state(d))

    def test_the_cli_reads_the_stage_from_the_current_folder_without_project(self):
        """ASAG-443 item 1: `mode --stage` without `--project` falls back to the current folder instead of
        crashing (`UnboundLocalError: 'os'`, ASAG-423 walk finding 6, on the base too)."""
        with tempfile.TemporaryDirectory() as d:
            p = self.cli_text_cwd("mode", "--stage", cwd=d)
        self.assertEqual(p.strip(), "none")

    def test_the_cli_stage_json_reads_the_current_folder_without_project(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.cli_text_cwd("mode", "--stage", "--json", cwd=d)
        self.assertEqual(sorted(json.loads(p)), ["stage", "update"])
        self.assertEqual(json.loads(p)["stage"], "none")

    def cli_text_cwd(self, *args, cwd):
        env = {k: v for k, v in os.environ.items() if k != "AS_AGREED_RECORD"}
        env["PYTHONPATH"] = str(ROOT / "src")
        p = subprocess.run([sys.executable, "-m", "as_agreed", *args], capture_output=True, text=True, env=env,
                           cwd=str(cwd), timeout=60, stdin=subprocess.DEVNULL)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def test_the_cli_prints_stage_and_update_as_json(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.cli_text("mode", "--stage", "--json", "--project", d)
        self.assertEqual(sorted(json.loads(p)), ["stage", "update"])

    def cli_text(self, *args):
        env = {k: v for k, v in os.environ.items() if k != "AS_AGREED_RECORD"}
        env["PYTHONPATH"] = str(ROOT / "src")
        p = subprocess.run([sys.executable, "-m", "as_agreed", *args], capture_output=True, text=True, env=env,
                           cwd=str(ROOT), timeout=60, stdin=subprocess.DEVNULL)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout


class FoundWherePeopleLook(unittest.TestCase):
    """ASAG-326 item 3: README and the guide page carry a Commands section with the help's own lines."""

    def test_readme_and_guide_carry_the_help_lines(self):
        for page in (ROOT / "README.md", ROOT / "docs" / "FIRST-RUN.md"):
            text = page.read_text(encoding="utf-8")
            self.assertIn("## Commands", text, page)
            section = text.split("## Commands", 1)[1].split("\n## ", 1)[0]
            for line in mode.HELP:
                self.assertIn(line.strip(), section, page)


if __name__ == "__main__":
    unittest.main()
