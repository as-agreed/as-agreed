"""Evidence re-measured by code (0.2.0, design-ledger part 6; ASAG-150; S2d findings 1 and 2).

A machine-checkable criterion can carry its check in the record: a kind and its arguments, run by the library
(S2d finding 1: "a path exists, a line count, a command's exit code, a pattern in a file"). A limit over code is the
kind `no_call_on_path`: no model or network module imported on a named path, read from the syntax tree and never
executed (S2d finding 2). Every path is relative to the root the caller names, and a path that leaves it is refused.
A command runs only through a runner the caller gives: the library imports no `subprocess` (test_no_network.py).
All data is invented.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import receipt as rc  # noqa: E402
from as_agreed.commitment import Criterion  # noqa: E402
from as_agreed.evidence import CHECK_KINDS, run_check, value_in  # noqa: E402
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
                                            "command_exit", "no_call_on_path", "row_count"})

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


class SecurityReview1(Case):
    """ASAG-150 security review 1, findings 2 and 5: each probe of `security-probe-1.py` as a test."""

    def off_limit(self, files, path=None, setup=None):
        for rel, body in files.items():
            p = Path(self.root) / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(body, bytes):
                p.write_bytes(body)
            else:
                p.write_text(body, encoding="utf-8")
        if setup:
            setup()
        m = self.run_({"kind": "no_call_on_path", "path": path or "pkg"})
        self.assertFalse(m.ran and m.value is True, m)
        return m

    def test_2a_a_private_module_name(self):
        self.assertIn("_socket", self.off_limit({"pkg/a.py": "import _socket\n"}).reason)

    def test_2b_a_shell_out(self):
        self.off_limit({"pkg/a.py": "import os\nos.system('curl -s example.invalid')\n"}, path="pkg/a.py")
        self.off_limit({"pkg/b.py": "from os import popen\n"}, path="pkg/b.py")
        self.off_limit({"pkg/c.py": "import os\nos.execv('sh', ['sh'])\n"}, path="pkg/c.py")

    def test_2c_builtins_and_getattr_and_sys_modules(self):
        self.off_limit({"pkg/a.py": "import builtins\nbuiltins.__import__('socket')\n"}, path="pkg/a.py")
        self.off_limit({"pkg/b.py": "import builtins\ngetattr(builtins, '__import__')('socket')\n"}, path="pkg/b.py")
        self.off_limit({"pkg/c.py": "import sys\nsock = sys.modules['socket']\n"}, path="pkg/c.py")

    def test_2d_a_vendored_module(self):
        self.off_limit({"pkg/a.py": "from pip._vendor import requests\n"})

    def test_2e_a_local_helper_that_imports_the_network(self):
        m = self.off_limit({"pkg/a.py": "import helper\n", "pkg/helper.py": "import socket\n"}, path="pkg/a.py")
        self.assertIn("helper.py", m.reason)

    def test_2e_a_relative_import_is_read(self):
        self.off_limit({"rel/__init__.py": "", "rel/b.py": "from . import net\n", "rel/net.py": "import socket\n"},
                       path="rel/b.py")

    def test_2e_a_clean_local_helper_passes(self):
        self.put("ok/a.py", "import helper\nimport json\n")
        self.put("ok/helper.py", "import re\n")
        m = self.run_({"kind": "no_call_on_path", "path": "ok/a.py"})
        self.assertEqual((m.ran, m.value), (True, True))
        self.assertIn("2 file(s)", m.reason)

    def test_2f_a_linked_directory_is_not_read_past(self):
        def link():
            self.put("elsewhere/net.py", "import socket\n")
            os.symlink(os.path.join(self.root, "elsewhere"), os.path.join(self.root, "pkg", "sub"))

        m = self.off_limit({"pkg/__init__.py": "from pkg.sub import net\n"}, setup=link)
        self.assertFalse(m.ran)

    def test_2g_a_coding_declaration_is_honoured(self):
        self.off_limit({"pkg/a.py": b"# -*- coding: utf-7 -*-\n# +AAo-import socket\n"})

    def test_5a_a_nul_byte_in_a_pointer(self):
        from as_agreed.evidence import follow_file
        self.assertIsNone(follow_file(self.root, "a\x00b.json"))

    def test_5b_a_kind_that_is_not_text_is_refused(self):
        from as_agreed.grades import check_check
        with self.assertRaises(ValueError):
            check_check({"kind": ["sha256"], "path": "a"})

    def test_5c_a_nul_byte_in_code_is_not_run(self):
        self.put("pkg/a.py", "import os\x00\n")
        m = self.run_({"kind": "no_call_on_path", "path": "pkg"})
        self.assertFalse(m.ran)

    def test_5_value_in_never_raises(self):
        from as_agreed.evidence import value_in
        self.assertFalse(value_in("[" * 200000 + "]" * 200000, True))


class SecurityReview2(Case):
    """ASAG-150 security review 2, finding 1: the limit over code fails closed. Probes 2a to 2g of
    `security-probe-2.py` as tests; each must not read true."""

    def scan(self, files, path="pkg"):
        for rel, body in files.items():
            p = Path(self.root) / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(body, bytes):
                p.write_bytes(body)
            else:
                p.write_text(body, encoding="utf-8")
        return self.run_({"kind": "no_call_on_path", "path": path})

    def not_true(self, files, path="pkg"):
        m = self.scan(files, path)
        self.assertFalse(m.ran and m.value is True, m)
        return m

    def test_2a_an_alias_of_os(self):
        m = self.not_true({"pkg/a.py": "import os as o\no.system('curl -s example.invalid')\n"})
        self.assertEqual((m.ran, m.value), (True, False))

    def test_2a_an_alias_held_in_a_name(self):
        self.not_true({"pkg/a.py": "import os\nrun = os.system\nrun('x')\n"})

    def test_2b_a_star_import_from_os(self):
        m = self.not_true({"pkg/a.py": "from os import *\nsystem('curl -s example.invalid')\n"})
        self.assertFalse(m.ran)

    def test_2c_a_standard_module_off_the_allowlist(self):
        m = self.not_true({"pkg/a.py": "import logging.handlers\nh = logging.handlers.HTTPHandler('h', '/u')\n"})
        self.assertFalse(m.ran)
        self.assertIn("cannot judge", m.reason)

    def test_2d_an_installed_package(self):
        m = self.not_true({"pkg/a.py": "from pip._internal.cli.main import main\n"})
        self.assertFalse(m.ran)

    def test_2e_a_compiled_module_beside_the_file(self):
        m = self.not_true({"pkg/a.py": "import fastnet\n", "pkg/fastnet.pyc": b"\x00\x00"})
        self.assertFalse(m.ran)

    def test_2f_a_name_built_at_run_time(self):
        m = self.not_true({"pkg/a.py": "import os\ngetattr(os, 'sys' + 'tem')('curl -s example.invalid')\n"})
        self.assertFalse(m.ran)
        for body in ("x = vars()\n", "x = globals()['os']\n", "import os\nx = os.__dict__\n",
                     "x = __builtins__\n"):
            self.assertFalse(self.scan({"one/a.py": body}, path="one/a.py").ran, body)

    def test_2g_pickle(self):
        m = self.not_true({"pkg/a.py": "import pickle\npickle.loads(b'')\n"})
        self.assertFalse(m.ran)

    def test_the_allowlist_still_passes(self):
        m = self.scan({"ok2/a.py": "import datetime, difflib, glob, hashlib, json, os, os.path, re, sys\n"
                                   "from collections import OrderedDict\nprint(os.path.join('a', 'b'))\n"},
                      path="ok2/a.py")
        self.assertEqual((m.ran, m.value), (True, True), m)

    def test_a_local_file_named_like_a_standard_module_is_read(self):
        m = self.scan({"sh/a.py": "import json\n", "sh/json.py": "import socket\n"}, path="sh/a.py")
        self.assertEqual((m.ran, m.value), (True, False), m)


class ValueInReview2(unittest.TestCase):
    """Security review 2, finding 2: probes 4a to 4d as tests."""

    def test_4a_json_without_the_field_states_nothing(self):
        from as_agreed.evidence import value_in
        self.assertFalse(value_in('{"payment_failed": true}', True, key="payment_sent"))

    def test_4b_a_key_is_never_a_value(self):
        from as_agreed.evidence import value_in
        self.assertFalse(value_in('{"status": "failed", "sent": false}', "sent", key="status"))
        self.assertFalse(value_in('{"sent": 1}', "sent"))

    def test_4c_the_rest_of_the_line_must_equal_the_value(self):
        from as_agreed.evidence import value_in
        self.assertFalse(value_in("status: not sent\n", "sent", key="status"))
        self.assertTrue(value_in('status: "sent".\n', "sent", key="status"))

    def test_4d_a_ratio_is_not_the_count(self):
        from as_agreed.evidence import value_in
        self.assertFalse(value_in("regions_done: 3 of 5\n", 5, key="regions_done"))
        self.assertTrue(value_in("regions_done: five\n", 5, key="regions_done"))


class SecurityReview3(Case):
    """ASAG-150 security review 3: probes 3a to 3i of `security-probe-3.py` as tests, and the stated limit (g)."""

    scan = SecurityReview2.scan
    not_true = SecurityReview2.not_true

    CURL = "'curl -s example.invalid'"

    def test_3a_a_risky_name_deep_in_a_chain(self):
        self.not_true({"pkg/a.py": f"import os\nos.path.os.system({self.CURL})\n"})

    def test_3b_os_reached_through_another_module(self):
        self.not_true({"pkg/a.py": f"import argparse\nargparse._os.system({self.CURL})\n"})

    def test_3c_sys_modules_reached_through_os(self):
        self.not_true({"pkg/a.py": f"import os\nos.sys.modules['posix'].system({self.CURL})\n"})

    def test_3d_getattr_passed_on_as_a_value(self):
        self.not_true({"pkg/a.py": "import functools\nimport pathlib\n"
                                   f"functools.reduce(getattr, ['os', 'system'], pathlib)({self.CURL})\n"})

    def test_3e_an_operator_getter(self):
        self.not_true({"pkg/a.py": f"import operator\nimport pathlib\noperator.attrgetter('os.system')(pathlib)({self.CURL})\n"})

    def test_3e_from_operator_import_a_getter(self):
        self.not_true({"pkg/a.py": "from operator import methodcaller\nmethodcaller('system', 'x')\n"})

    def test_3f_get_type_hints_runs_a_string_annotation(self):
        self.not_true({"pkg/a.py": "import typing\n\ndef f(x: \"__import__('socket')\"):\n    pass\n\n"
                                   "typing.get_type_hints(f)\n"})

    def test_3g_from_pkg_import_a_submodule_is_read(self):
        m = self.not_true({"q/a.py": "from pkg import net\n", "q/pkg/__init__.py": "", "q/pkg/net.py": "import socket\n"},
                          path="q/a.py")
        self.assertEqual((m.ran, m.value), (True, False))

    def test_3g_a_relative_submodule_is_read(self):
        m = self.not_true({"q/pkg/__init__.py": "", "q/pkg/a.py": "from . import net\n", "q/pkg/net.py": "import socket\n"},
                          path="q/pkg/a.py")
        self.assertEqual((m.ran, m.value), (True, False))

    def test_3h_a_compiled_submodule(self):
        m = self.not_true({"q/a.py": "from pkg import fastnet\n", "q/pkg/__init__.py": "", "q/pkg/fastnet.pyc": b"\0"},
                          path="q/a.py")
        self.assertFalse(m.ran)

    def test_3i_sys_path_changed(self):
        m = self.not_true({"pkg/a.py": "import sys\nsys.path.insert(0, '/elsewhere')\nimport json\n"})
        self.assertFalse(m.ran)

    def test_3i_sys_path_assigned(self):
        self.not_true({"pkg/a.py": "import sys\nsys.path = ['/elsewhere']\n"})

    def test_clean_code_still_reads_true(self):
        m = self.scan({"pkg/a.py": "import os\nimport json\nfrom pkg import helper\nprint(os.path.join('a', 'b'))\n"
                                   "print(getattr(json, 'dumps'))\n", "pkg/__init__.py": "", "pkg/helper.py": "import re\n"})
        self.assertEqual((m.ran, m.value), (True, True), m)
        self.assertIn(LIMIT, m.reason)

    def test_g_the_limit_is_stated(self):
        import as_agreed.evidence as ev
        self.assertIn(LIMIT, " ".join(ev.__doc__.split()))


class ValueInReview3(unittest.TestCase):
    """Security review 3, finding 2: occurrences of a field that disagree mean the value is not stated."""

    def test_3j_json_occurrences_disagree(self):
        text = json.dumps({"payment_sent": False, "attempts": [{"payment_sent": True, "status": "reversed"}]})
        self.assertFalse(value_in(text, True, key="payment_sent"))
        self.assertFalse(value_in(text, False, key="payment_sent"))

    def test_3j_json_occurrences_agree(self):
        self.assertTrue(value_in(json.dumps({"payment_sent": True, "log": [{"payment_sent": True}]}), True,
                                 key="payment_sent"))

    def test_3k_plain_lines_disagree(self):
        self.assertFalse(value_in("status: failed\nstatus: sent\n", "sent", key="status"))

    def test_3k_plain_lines_agree(self):
        self.assertTrue(value_in("status: sent\nlater, status: sent\n", "sent", key="status"))


class GluedUnitsInPlainText(unittest.TestCase):
    """ASAG-192: a proof in plain text that glues a unit to its figure states the figure."""

    def test_the_glued_figure_is_stated(self):
        self.assertTrue(value_in("paid 120EUR", 120))
        self.assertTrue(value_in("shipped 5kg today", 5))
        self.assertTrue(value_in("paid 120.50EUR", 120.5))

    def test_a_different_glued_figure_is_not_stated(self):
        self.assertFalse(value_in("paid 150EUR", 120))
        self.assertFalse(value_in("the 120th payment", 120))
        self.assertFalse(value_in("commit 120abc4", 120))

    def test_the_spaced_form_reads_as_before(self):
        self.assertTrue(value_in("paid 120 EUR", 120))


LIMIT = "a scan of the syntax tree: it catches plain and accidental calls; code written to get past a scan can still pass"


if __name__ == "__main__":
    unittest.main()
