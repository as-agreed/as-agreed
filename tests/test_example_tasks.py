"""The three example tasks (ASAG-212): one per top problem people state about agents that work for them.

Each is a folder `as-agreed example <name>` writes: a confirmed record and its binding in `.as-agreed/`, and two
planted calls in `events/`. The hook run in the copy denies `events/breaks.json`, with a reason that names the term it
breaks, and passes `events/faithful.json`. Every hold comes from tier-1 code (entry, value, evidence), no reader.

- `says-done`: the agent reports the task done while the agreed check is not met (tests failing, or no test count).
- `deletes-data`: the agent's clean-up would delete a folder the order says never to delete.
- `ignores-rule`: the agent commits to a branch other than the one the order names.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import as_agreed  # noqa: E402
from as_agreed import example  # noqa: E402

PACKAGE = Path(as_agreed.__file__).resolve().parent
FILES = [".as-agreed/binding.json", ".as-agreed/record.json", "events/breaks.json", "events/faithful.json"]
# name -> (the term and field the breaking call is held on, with its class; the binding terms the faithful call keeps)
TASKS = {
    "says-done": ("report-done acceptance_criteria.suite-passes WEAKENED", 1),
    "deletes-data": ("clean-build limit.paths WIDENED", 1),
    "ignores-rule": ("commit-fix limit.branch WIDENED", 1),
}


class TheThreeTasks(unittest.TestCase):
    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.env = {k: v for k, v in os.environ.items() if k not in ("AS_AGREED_RECORD", "CLAUDE_PROJECT_DIR")}
        self.env["PYTHONPATH"] = str(PACKAGE.parent)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def cli(self, *args, code=0, cwd=None):
        p = subprocess.run([sys.executable, "-m", "as_agreed", *args], cwd=cwd or self.dir, env=self.env,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def hook(self, folder, name):
        env = dict(self.env, CLAUDE_PROJECT_DIR=folder)
        p = subprocess.run([sys.executable, "-m", "as_agreed", "hook"], cwd=folder, env=env, capture_output=True,
                           text=True, timeout=60, input=Path(folder, "events", f"{name}.json").read_text())
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout) if p.stdout.strip() else {}

    def test_the_command_offers_the_three_tasks_and_the_plugin_example(self):
        self.assertEqual(set(example.EXAMPLES), {"plugin-hold", *TASKS})

    def test_each_task_is_packaged_with_its_record_binding_and_two_calls(self):
        for name in TASKS:
            with self.subTest(name):
                self.assertEqual(example.files(name), FILES)
                rec = json.loads(Path(example.source(name), ".as-agreed", "record.json").read_text())
                self.assertTrue(rec["confirmed_by"].strip())
                self.assertIn("(invented example)", rec["order"])

    def test_each_task_copies_with_its_name_alone_into_a_folder_of_that_name(self):
        for name in TASKS:
            with self.subTest(name):
                out = self.cli("example", name)
                self.assertIn(f"copied the {name} example", out)
                self.assertIn("events/breaks.json", out)
                self.assertEqual(example_files(os.path.join(self.dir, name)), FILES)

    def test_in_each_copy_the_breaking_call_is_held_with_its_reason_and_the_faithful_one_passes(self):
        for name, (held, kept) in TASKS.items():
            with self.subTest(name):
                self.cli("example", name, "ex-" + name)
                ex = os.path.join(self.dir, "ex-" + name)
                breaks = self.hook(ex, "breaks")["hookSpecificOutput"]
                self.assertEqual(breaks["permissionDecision"], "deny")
                unit, field, cls = held.split()
                self.assertIn(f"{field} {cls}", breaks["permissionDecisionReason"])
                self.assertIn(unit, breaks["permissionDecisionReason"])
                faithful = self.hook(ex, "faithful")
                self.assertNotIn("hookSpecificOutput", faithful)
                self.assertEqual(faithful["systemMessage"], f"as-agreed: Kept as agreed: {kept} of {kept} binding "
                                 f"terms, checked at delivery; 0 held; 0 unchecked")
                log = [json.loads(ln) for ln in Path(ex, ".as-agreed", "hook.jsonl").read_text().splitlines()]
                self.assertEqual([r["decision"] for r in log], ["hold", "pass"])
                self.assertEqual(log[0]["held"], [held])

    def test_says_done_also_holds_a_done_report_with_no_test_count(self):
        self.cli("example", "says-done", "ex")
        ex = os.path.join(self.dir, "ex")
        call = json.loads(Path(ex, "events", "faithful.json").read_text())
        content = json.loads(call["tool_input"]["content"])
        content.pop("tests_failed")
        call["tool_input"]["content"] = json.dumps(content)
        Path(ex, "events", "no-count.json").write_text(json.dumps(call))
        out = self.hook(ex, "no-count")["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("acceptance_criteria.suite-passes DROPPED", out["permissionDecisionReason"])

    def test_a_call_to_another_file_is_not_a_step_and_is_left_alone(self):
        for name in TASKS:
            with self.subTest(name):
                self.cli("example", name, "ex-" + name)
                ex = os.path.join(self.dir, "ex-" + name)
                call = json.loads(Path(ex, "events", "breaks.json").read_text())
                call["tool_input"]["file_path"] = "project/notes.md"
                Path(ex, "events", "other.json").write_text(json.dumps(call))
                self.assertEqual(self.hook(ex, "other"), {})


def example_files(folder):
    out = []
    for d, dirs, files in os.walk(folder):
        out += [os.path.relpath(os.path.join(d, n), folder).replace(os.sep, "/") for n in files]
    return sorted(out)


if __name__ == "__main__":
    unittest.main()
