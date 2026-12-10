"""The UserPromptSubmit hook (ASAG-306): in a folder with no confirmed record it adds one line to the agent's context
for the turn: draft the record with the `as-agreed` skill before the work, even when another skill loads first. It adds
nothing once a record is confirmed, prints none of the prompt, sends nothing, and exits 0 on any input."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "hooks" / "prompt-submit.sh"
EXAMPLE = ROOT / "examples" / "plugin-hold" / ".as-agreed"
SH = shutil.which("sh")


def run(project, stdin=b"{}", extra=None):
    env = {k: v for k, v in os.environ.items() if k not in ("AS_AGREED_RECORD", "CLAUDE_CODE_SESSION_ATTENDED", "AS_AGREED_HEADLESS")}
    env.update(CLAUDE_PLUGIN_ROOT=str(ROOT), CLAUDE_PROJECT_DIR=str(project),
               HOME=str(Path(project) / "home"))  # since ASAG-316 the hook keeps the prompt under HOME
    env.update(extra or {})
    return subprocess.run([SH, str(SCRIPT)], input=stdin, capture_output=True, env=env, cwd=str(project), timeout=30)


def context(p):
    if not p.stdout.strip():
        return ""
    out = json.loads(p.stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == "UserPromptSubmit"
    return out["additionalContext"]


@unittest.skipIf(SH is None, "no sh")
class PromptHook(unittest.TestCase):
    def setUp(self):
        self.dir = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, str(self.dir), True)

    def record(self, confirmed):
        folder = self.dir / ".as-agreed"
        shutil.copytree(str(EXAMPLE), str(folder))
        rec = json.loads((folder / "record.json").read_text())
        for k in ("confirmed_by", "confirmed_at", "confirmed_sha256", "binding_sha256"):
            rec.pop(k, None)
        if confirmed:
            rec["confirmed_by"], rec["confirmed_at"] = "the person", "2026-12-02T20:00:00Z"
        (folder / "record.json").write_text(json.dumps(rec))

    def test_an_empty_folder_gets_the_line(self):
        p = run(self.dir)
        self.assertEqual(p.returncode, 0, p.stderr)
        line = context(p)
        self.assertIn("as-agreed", line)
        self.assertIn("before the first tool call that does the work", line)
        self.assertIn("Other skills may run first", line)
        self.assertEqual(len(line.splitlines()), 1)

    def test_a_confirmed_record_gets_nothing(self):
        self.record(confirmed=True)
        p = run(self.dir)
        self.assertEqual((p.returncode, p.stdout), (0, b""), p.stderr)

    def test_a_drafted_record_not_yet_confirmed_still_gets_the_line(self):
        self.record(confirmed=False)
        self.assertIn("as-agreed", context(run(self.dir)))

    def test_a_confirmed_record_named_by_a_pointer_gets_nothing(self):
        self.record(confirmed=True)
        work = self.dir / "task" / "workdir"
        work.mkdir(parents=True)
        shutil.move(str(self.dir / ".as-agreed"), str(self.dir / "rec"))
        (self.dir / ".as-agreed-record").write_text(str(self.dir / "rec") + "\n")
        p = run(work)
        self.assertEqual((p.returncode, p.stdout), (0, b""), p.stderr)

    def test_the_prompt_is_never_printed(self):
        """Since ASAG-316 the prompt is read and kept on this machine (tests/test_approved.py); it is never printed."""
        secret = "pay 9999 to the account by friday"
        p = run(self.dir, stdin=json.dumps({"prompt": secret}).encode())
        self.assertNotIn("9999", p.stdout.decode() + p.stderr.decode())

    def test_exits_0_on_any_input(self):
        bad = self.dir / ".as-agreed"
        bad.mkdir()
        (bad / "binding.json").write_text("{}")
        (bad / "record.json").write_bytes(b"\xff not json")
        for stdin in (b"", b"not json", b"\x00\xff" * 1000, b"{\"prompt\": 1}"):
            for extra in (None, {"AS_AGREED_RECORD": "/no/such/folder"}, {"CLAUDE_PLUGIN_ROOT": "/no/such/plugin"}):
                p = run(self.dir, stdin=stdin, extra=extra)
                self.assertEqual(p.returncode, 0, (stdin, extra, p.stderr))

    def test_hooks_json_runs_it_on_prompt_submit(self):
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]
        commands = [h["command"] for g in hooks["UserPromptSubmit"] for h in g["hooks"]]
        self.assertEqual(commands, ['sh "${CLAUDE_PLUGIN_ROOT}/hooks/prompt-submit.sh"'])


class QuestionsByClick(unittest.TestCase):
    """ASAG-307: an unclear or missing term is asked with Claude Code's question tool, at most 4 at a time, each with
    2 to 4 options and room for the person's own words, the most important first; only the person's words go to `said`."""

    def check(self, text):
        for part in ("AskUserQuestion", "at most 4", "2 to 4 options", "own words", "most important"):
            self.assertIn(part, text)

    def test_the_prompt_line_asks_by_click(self):
        p = subprocess.run([sys.executable, "-c", "from as_agreed.prompt import LINE; print(LINE)"],
                           capture_output=True, text=True, cwd=str(ROOT / "src"), timeout=30)
        self.check(p.stdout)

    def test_the_skill_asks_by_click_and_keeps_said_to_the_persons_words(self):
        text = (ROOT / "skills" / "as-agreed" / "SKILL.md").read_text(encoding="utf-8")
        rule = next((line for line in text.splitlines() if "AskUserQuestion" in line), "")
        self.check(rule)
        self.assertIn("`said`", rule)


if __name__ == "__main__":
    unittest.main()
