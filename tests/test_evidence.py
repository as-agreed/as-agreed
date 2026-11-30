"""Evidence re-measured by code (0.2.0, design-ledger part 6; ASAG-150; S2d findings 1 and 2).

A machine-checkable criterion can carry its check in the record: a kind and its arguments, run by the library
(S2d finding 1: "a path exists, a line count, a command's exit code, a pattern in a file"). A limit over code is the
kind `no_call_on_path`: no model or network module imported on a named path, read from the syntax tree and never
executed (S2d finding 2). Every path is relative to the root the caller names, and a path that leaves it is refused.
A command runs only through a runner the caller gives: the library imports no `subprocess` (test_no_network.py).
All data is invented.
"""
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import receipt as rc  # noqa: E402
from as_agreed.commitment import Criterion  # noqa: E402
from as_agreed.evidence import CHECK_KINDS, run_check  # noqa: E402
from as_agreed.grade import DIFFERS, MET, check_grades  # noqa: E402

AT = "2026-11-30T12:00:00Z"


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name, text):
        p = Path(self.root) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return name

    def run_(self, check, **kw):
        return run_check(check, root=self.root, **kw)


class Kinds(Case):
    def test_the_kinds(self):
        self.assertEqual(set(CHECK_KINDS), {"path_exists", "line_count", "pattern_in_file", "count_matches", "sha256",
                                            "command_exit", "no_call_on_path"})

    def test_path_exists(self):
        self.put("a/b.txt", "x")
        self.assertEqual(self.run_({"kind": "path_exists", "path": "a/b.txt"}).value, True)
        m = self.run_({"kind": "path_exists", "path": "a/none.txt"})
        self.assertTrue(m.ran)
        self.assertEqual(m.value, False)

    def test_line_count(self):
        self.put("l.txt", "one\ntwo\nthree\n")
        self.assertEqual(self.run_({"kind": "line_count", "path": "l.txt"}).value, 3)

    def test_pattern_and_count(self):
        self.put("p.md", "- [x] a\n- [ ] b\n- [x] c\n")
        self.assertEqual(self.run_({"kind": "pattern_in_file", "path": "p.md", "pattern": r"^- \[ \]"}).value, True)
        self.assertEqual(self.run_({"kind": "count_matches", "path": "p.md", "pattern": r"^- \[x\]"}).value, 2)

    def test_sha256(self):
        self.put("t.py", "print(1)\n")
        want = hashlib.sha256(b"print(1)\n").hexdigest()
        self.assertEqual(self.run_({"kind": "sha256", "path": "t.py"}).value, want)

    def test_a_missing_file_is_not_run(self):
        m = self.run_({"kind": "line_count", "path": "none.txt"})
        self.assertFalse(m.ran)
        self.assertIsNone(m.value)


class Commands(Case):
    def test_not_run_without_a_runner(self):
        m = self.run_({"kind": "command_exit", "argv": ["python3", "-c", "pass"]})
        self.assertFalse(m.ran)
        self.assertIn("no command runner", m.reason)

    def test_the_callers_runner_gets_the_argv_and_root(self):
        seen = []

        def runner(argv, cwd, timeout):
            seen.append((list(argv), cwd, timeout))
            return 0

        m = self.run_({"kind": "command_exit", "argv": ["make", "test"], "timeout": 30}, run_command=runner)
        self.assertEqual((m.ran, m.value), (True, 0))
        self.assertEqual(seen, [(["make", "test"], os.path.realpath(self.root), 30)])

    def test_a_shell_string_is_refused(self):
        with self.assertRaises(ValueError):
            Criterion("it builds", "machine_checkable", field="built", equals=0,
                      check={"kind": "command_exit", "argv": "make test && rm -rf ~"})


class LimitOverCode(Case):
    def test_clean_path(self):
        self.put("hook/guard.py", "import json\nimport re\n\ndef decide(x):\n    return json.dumps(x)\n")
        m = self.run_({"kind": "no_call_on_path", "path": "hook"})
        self.assertEqual((m.ran, m.value), (True, True))

    def test_a_network_import(self):
        self.put("hook/guard.py", "import json\nfrom urllib import request\n")
        m = self.run_({"kind": "no_call_on_path", "path": "hook/guard.py"})
        self.assertEqual(m.value, False)
        self.assertIn("urllib", m.reason)

    def test_a_model_client_import(self):
        model = "open" + "ai"  # kept off an import line, so the release gate's own scan does not read this file
        self.put("hook/judge.py", f"from {model} import OpenAI\n")
        m = self.run_({"kind": "no_call_on_path", "path": "hook"})
        self.assertEqual(m.value, False)
        self.assertIn(model, m.reason)

    def test_a_dynamic_import_counts(self):
        self.put("hook/g.py", "m = __import__('socket')\n")
        self.assertEqual(self.run_({"kind": "no_call_on_path", "path": "hook"}).value, False)

    def test_code_that_does_not_parse_is_not_run(self):
        self.put("hook/bad.py", "def (:\n")
        m = self.run_({"kind": "no_call_on_path", "path": "hook"})
        self.assertFalse(m.ran)

    def test_the_scan_never_executes(self):
        self.put("hook/boom.py", "raise SystemExit('executed')\n")
        self.assertEqual(self.run_({"kind": "no_call_on_path", "path": "hook"}).value, True)


class Escapes(Case):
    def test_absolute_and_parent_paths_are_refused_in_the_record(self):
        for path in ("/etc/hosts", "../x.txt", "a/../../x.txt"):
            with self.assertRaises(ValueError, msg=path):
                Criterion("it exists", "machine_checkable", field="exists",
                          check={"kind": "path_exists", "path": path})

    def test_a_link_that_leaves_the_root_is_not_followed(self):
        outside = tempfile.TemporaryDirectory()
        try:
            Path(outside.name, "secret.txt").write_text("a\nb\n", encoding="utf-8")
            os.symlink(os.path.join(outside.name, "secret.txt"), os.path.join(self.root, "link.txt"))
            m = self.run_({"kind": "line_count", "path": "link.txt"})
            self.assertFalse(m.ran)
            self.assertIn("outside", m.reason)
        finally:
            outside.cleanup()

    def test_no_root_runs_nothing(self):
        m = run_check({"kind": "path_exists", "path": "a.txt"}, root=None)
        self.assertFalse(m.ran)


class InTheRecord(Case):
    def test_unknown_kind_and_missing_arguments_are_refused(self):
        with self.assertRaises(ValueError):
            Criterion("x", "machine_checkable", field="f", check={"kind": "ask_a_model", "path": "a"})
        with self.assertRaises(ValueError):
            Criterion("x", "machine_checkable", field="f", check={"kind": "line_count"})
        with self.assertRaises(ValueError):
            Criterion("x", "human_judged", check={"kind": "line_count", "path": "a"})

    def test_the_check_travels_in_the_criterions_record(self):
        c = Criterion("agreed grade: tool result. three lines", "machine_checkable", field="n", equals=3,
                      check={"kind": "line_count", "path": "l.txt"})
        self.assertEqual(c.record()["check"], {"kind": "line_count", "path": "l.txt"})
        self.assertEqual(Criterion(**c.record()).check, c.check)

    def test_a_declared_count_is_remeasured(self):
        self.put("out/files.txt", "a\nb\nc\nd\n")
        rec = [{"commitment_id": "files", "obligor": "a", "obligee": "b", "act": "write the files", "modality": "MUST",
                "acceptance_criteria": [{"criterion_id": "n", "text": "agreed grade: tool result. four files",
                                         "verification": "machine_checkable", "field": "files", "equals": 4,
                                         "check": {"kind": "line_count", "path": "out/files.txt"}}]}]
        r = rc.read_hop(rec, {"values": {"files": 4}}, hop="h", at=AT)
        (g,) = check_grades(rec, r, root=self.root)
        self.assertEqual((g.status, g.found, g.measured), (MET, "tool result", 4))
        self.put("out/files.txt", "a\nb\n")
        (g,) = check_grades(rec, r, root=self.root)
        self.assertEqual((g.status, g.measured), (DIFFERS, 2))

    def test_a_declared_command_is_rerun(self):
        rec = [{"commitment_id": "tests", "obligor": "a", "obligee": "b", "act": "pass the tests", "modality": "MUST",
                "acceptance_criteria": [{"criterion_id": "t", "text": "agreed grade: tool result. the tests exit 0",
                                         "verification": "machine_checkable", "field": "tests_exit", "equals": 0,
                                         "check": {"kind": "command_exit", "argv": ["make", "test"]}}]}]
        r = rc.read_hop(rec, {"values": {"tests_exit": 0}}, hop="h", at=AT)
        (g,) = check_grades(rec, r, root=self.root, run_command=lambda argv, cwd, timeout: 2)
        self.assertEqual((g.status, g.measured), (DIFFERS, 2))


if __name__ == "__main__":
    unittest.main()
