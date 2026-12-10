"""ASAG-360 must 2 (0.3.10): two copies of As-Agreed on one Mac at different versions are never silent.

Mika's case (Yuri's screenshot, 2026-12-09, ASAG-366): the plugin ran 0.3.8 while the terminal's pip copy stayed
0.3.7; the hook and the band said 0.3.8 while `as-agreed show` in the same session served 0.3.7, and nothing named
it. Three tests, red before, green after (Mika's list of 2026-12-09 13:18):
1. the plugin's confirm names both versions on the first line and gives the one align line (the terminal copy is
   found on PATH, as the person's shell would find it);
2. `show` and `confirm` refuse with the align line while the folder's plugin-written band version differs from the
   running copy — never whichever copy is first on PATH, silently;
3. the align line names the check that reads both copies: `as-agreed --version` and the band's version agree;
   aligned copies, or no terminal copy at all, stay silent — no false alarm.

Every read here is local (the person's own PATH, the folder's own band.json); no test opens a network connection.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import capture, version  # noqa: E402

EXAMPLE_RECORD = ROOT / "examples" / "capture" / ".as-agreed"
NO_TERMINAL = {"PATH": "/nonexistent-asag360-bin"}  # no as-agreed findable on PATH: the silence case


def stub_terminal(v, shebang=None, with_prefix_pkg=True):
    """A PATH whose first `as-agreed` is a console script of the real shape: its shebang names a direct
    interpreter, and its prefix's site-packages hold the package's `__init__.py` with the version — the file
    layout `terminal_version` reads, and the layout pip's console scripts really have. `shebang` overrides the
    first line (the pipx-style and env cases); `with_prefix_pkg=False` leaves the script's own prefix without
    the package, so only the interpreter's prefix can name the version."""
    d = Path(tempfile.mkdtemp(prefix="asagreed-stub-bin-"))
    exe = d / "bin" / "as-agreed"
    exe.parent.mkdir(parents=True)
    exe.write_text(f"{shebang or f'#!{sys.executable}'}\nimport sys; sys.exit(0)\n", encoding="utf-8")
    exe.chmod(0o755)
    if with_prefix_pkg:
        pkg = d / "lib" / "python3.9" / "site-packages" / "as_agreed"
        pkg.mkdir(parents=True)
        (pkg / "__init__.py").write_text(f'__version__ = "{v}"\nNAME = "as-agreed"\n', encoding="utf-8")
    return unittest.mock.patch.dict(os.environ, {"PATH": f"{d / 'bin'}:{os.environ.get('PATH', '')}"})


def stub_separate_venv_terminal(v):
    """The pipx-style layout the review's finding 2 probes: the script sits outside the venv, its shebang is a
    single token naming the venv's Python, and only the venv's site-packages hold the package."""
    d = Path(tempfile.mkdtemp(prefix="asagreed-stub-venv-bin-"))
    exe = d / "bin" / "as-agreed"
    exe.parent.mkdir(parents=True)
    venv = Path(tempfile.mkdtemp(prefix="asagreed-stub-venv-"))
    py = venv / "bin" / "python3.12"
    py.parent.mkdir(parents=True)
    py.write_text("#!fake\n", encoding="utf-8")  # only the prefix is read, never run
    exe.write_text(f"#!{py}\nimport sys; sys.exit(0)\n", encoding="utf-8")
    exe.chmod(0o755)
    pkg = venv / "lib" / "python3.12" / "site-packages" / "as_agreed"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text(f'__version__ = "{v}"\nNAME = "as-agreed"\n', encoding="utf-8")
    return unittest.mock.patch.dict(os.environ, {"PATH": f"{exe.parent}:{os.environ.get('PATH', '')}"})


class TwoCopies(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(prefix="asagreed-two-copies-")
        self.addCleanup(self.dir.cleanup)
        self.folder = Path(self.dir.name) / "project" / ".as-agreed"
        shutil.copytree(EXAMPLE_RECORD, self.folder, dirs_exist_ok=True)

    def band_version(self, v):
        """The folder's band.json as the plugin's hook writes it since ASAG-368: the plugin copy's version."""
        run = self.folder / "runs" / "s1"
        run.mkdir(parents=True, exist_ok=True)
        (run / "band.json").write_text(json.dumps({"version": v}), encoding="utf-8")

    # --- test 1: the confirm names both copies and gives the one align line

    def test_confirm_names_both_versions_and_gives_the_align_line(self):
        with stub_terminal("0.3.7"):
            code, shown = capture.confirm_text(str(self.folder))
        self.assertEqual(code, 0)
        first = shown.splitlines()[0]
        self.assertIn(version.installed(), first)  # the plugin's copy, as before
        self.assertIn("0.3.7", first)  # the terminal copy, named on the first line
        self.assertIn("Two copies", shown)
        self.assertIn("claude plugin update as-agreed", shown)
        self.assertIn("python3 -m pip install -U as-agreed", shown)

    # --- test 2: the commands refuse with the align line while the copies disagree
    # (the review's finding 1, 2026-12-10: the only refusing direction is a band NEWER than this running copy —
    # that is a terminal copy older than what the plugin ran here. A band older than this copy says only that
    # the folder has not run under the plugin since the plugin updated; refusing there blocks the first-run
    # confirm in every folder used before an update, on a false line.)

    def test_show_refuses_with_the_align_line_while_versions_disagree(self):
        self.band_version("9.9.9")  # the plugin ran a copy newer than this running one (any release's own version)
        code, shown = capture.show(str(self.folder.parent))
        self.assertEqual(code, 2)
        self.assertIn("Two copies", shown)
        self.assertIn("9.9.9", shown)
        self.assertIn("the plugin's copy", shown)

    def test_confirm_refuses_with_the_align_line_while_versions_disagree(self):
        self.band_version("9.9.9")
        code, shown = capture.confirm(str(self.folder.parent), tty=os.path.join(self.dir.name, "no-tty"))
        self.assertEqual(code, 2)
        self.assertIn("Two copies", shown)
        self.assertIn("Nothing was written", shown)

    def test_show_serves_when_the_band_is_older_than_this_copy(self):
        # the review's probe: both copies updated, the folder's last run was under the old plugin
        self.band_version("0.3.8")
        code, shown = capture.show(str(self.folder.parent))
        self.assertEqual(code, 0)
        self.assertNotIn("Two copies", shown)

    def test_confirm_serves_when_the_band_is_older_than_this_copy(self):
        self.band_version("0.3.8")
        code, shown = capture.confirm(str(self.folder.parent), tty=os.path.join(self.dir.name, "no-tty"))
        # with no tty the confirm refuses for that reason alone ("no terminal"); the copies line must not be it
        self.assertIn("no terminal", shown)
        self.assertNotIn("Two copies", shown)

    # --- test 3: the align line names the check; silence when there is nothing to align

    def test_the_align_line_names_the_check_that_reads_both(self):
        with stub_terminal("0.3.7"):
            code, shown = capture.confirm_text(str(self.folder))
        self.assertIn("as-agreed --version", shown)
        self.assertIn("the band's version", shown)

    def test_equal_copies_stay_silent(self):
        with stub_terminal(version.installed()):
            code, shown = capture.confirm_text(str(self.folder))
        self.assertNotIn("Two copies", shown)
        self.assertNotIn("0.3.7", shown.splitlines()[0])

    def test_no_terminal_copy_stays_silent(self):
        self.band_version(version.installed())  # the copies agree: show serves the record
        with unittest.mock.patch.dict(os.environ, NO_TERMINAL):
            code, shown = capture.show(str(self.folder.parent))
            self.assertEqual(code, 0)
            self.assertNotIn("Two copies", shown)
            code, shown = capture.confirm_text(str(self.folder))  # no PATH copy: nothing to name
            self.assertEqual(code, 0)
            self.assertNotIn("Two copies", shown)

    # --- the review's finding 2 (2026-12-10): the shebang walk must find the interpreter whatever the token
    # count, and must not guess from an `env` line

    def test_single_token_shebang_names_the_venv_behind_it(self):
        # pipx-style: the script sits outside the venv; only the venv named on the shebang holds the package
        with stub_separate_venv_terminal("0.3.7"):
            self.assertEqual(version.terminal_version(), "0.3.7")

    def test_shebang_with_a_flag_still_names_the_interpreter(self):
        with stub_terminal("0.3.6", shebang=f"#!{sys.executable} -E"):
            self.assertEqual(version.terminal_version(), "0.3.6")

    def test_env_shebang_names_no_interpreter_and_guesses_nothing(self):
        # "#!/usr/bin/env python3" names no readable interpreter; without a package beside the script there is
        # nothing honest to read — None, never a guess from the /usr prefix (the review's finding 2)
        with stub_terminal("0.3.7", shebang="#!/usr/bin/env python3", with_prefix_pkg=False):
            self.assertIsNone(version.terminal_version())


if __name__ == "__main__":
    unittest.main()
