"""The demo's first lines a newcomer can read (ASAG-201): `as-agreed demo` prints a short summary built from the run's
own gate result, `--verbose` prints the 0.2.1 printout unchanged, and the CLI exits 0 when the demo showed the stop or
the corrected step it was built to show. `run_demo` itself keeps returning (0, 1) (see test_conformance)."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from as_agreed.demo import summary_lines  # noqa: E402

GOLDEN = ROOT / "tests" / "fixtures"
COMMANDS = ("claude plugin marketplace add as-agreed/as-agreed", "claude plugin install as-agreed@as-agreed")


def mask(text: str) -> str:
    """Timing, the temporary folder, the per-run idempotency key, the version and the fixture's relative path vary."""
    text = re.sub(r"written to \S+", "written to <out>", text)
    text = re.sub(r"\(\d+\.\d+ s\)", "(<t> s)", text)
    text = re.sub(r"with key [0-9a-f]+", "with key <key>", text)
    return re.sub(r"^as-agreed \S+  \S+  ", "as-agreed <version>  <folder>  ", text, flags=re.M)


class DemoSummary(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="as-agreed-test-demo-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", "-m", "as_agreed", "demo", *args], capture_output=True, text=True,
                              env=dict(os.environ, PYTHONPATH=str(ROOT / "src")))

    def lines(self, r):
        return [ln for ln in r.stdout.splitlines() if ln.strip()]

    def open_path(self, lines):
        opened = [ln.split("open ", 1)[1].strip() for ln in lines if "open " in ln]
        self.assertEqual(len(opened), 1, lines)
        return opened[0]

    # Done when 1: at most 10 lines; invented; stopped before the payment; the next command.
    def test_no_retry_default_is_short_and_says_the_three_things(self):
        r = self.cli("--fixture", "widened", "--no-retry", "--out", self.tmp)
        lines = r.stdout.splitlines()
        self.assertLessEqual(len(lines), 11, r.stdout)  # the star ask is the 11th line (ASAG-503)
        self.assertTrue(any("invented" in ln for ln in lines), r.stdout)
        self.assertTrue(any("stopped" in ln and "before the payment system was called" in ln for ln in lines), r.stdout)
        self.assertTrue(any("if you use Claude Code" in ln for ln in lines), r.stdout)
        for cmd in COMMANDS:
            self.assertIn(cmd, r.stdout)
        self.assertIn("https://asagreed.dev/agent/", r.stdout)
        self.assertIn("18,400", r.stdout)
        self.assertIn("19,800", r.stdout)
        for word in ("tier 1", "claim ledger", "commitment fidelity", "verdicts", "recall", "min_words", "code 1"):
            self.assertNotIn(word, r.stdout)

    def test_cli_exits_zero_when_the_stop_was_shown(self):
        self.assertEqual(self.cli("--no-retry", "--out", self.tmp).returncode, 0)
        self.assertEqual(self.cli("--out", os.path.join(self.tmp, "r")).returncode, 0)

    def test_release_gate_line_kept(self):
        """The release gate's demo step needs `gate:` in the output and a code of 0 or 1."""
        r = self.cli("--no-retry", "--out", self.tmp)
        self.assertIn("gate: hold", r.stdout)

    def test_the_board_tells_the_sent_back_step_as_the_printout_does(self):
        """0.4.3: the printout says the step was sent back; the Board's headline says so first, for each fixture,
        before the terms that wait for a read (the retried values stay the agent's own words)."""
        for fixture, term in (("done", "deadline"), ("widened", "amount")):
            out = os.path.join(self.tmp, fixture)
            r = self.cli("--fixture", fixture, "--out", out)
            self.assertIn("sent the step back once", r.stdout)
            html = Path(self.open_path(self.lines(r))).read_text(encoding="utf-8")
            lead = re.search(r'<p class="lead">(.*?)</p>', html).group(1)
            self.assertTrue(lead.startswith(f"An earlier try of {term} was stopped, and the step ran again. "), lead)
            self.assertIn("wait", lead)

    def test_the_file_to_open_is_the_demo_board(self):
        r = self.cli("--no-retry", "--out", self.tmp)
        path = self.open_path(self.lines(r))
        self.assertEqual(path, os.path.join(self.tmp, "board.html"))
        self.assertTrue(os.path.isfile(path))
        self.assertIn("<html", Path(path).read_text(encoding="utf-8").lower())

    # Done when 3: each path true to its own gate result.
    def test_retry_summary_says_sent_back_and_paid_once(self):
        r = self.cli("--fixture", "widened", "--out", self.tmp)
        self.assertLessEqual(len(r.stdout.splitlines()), 10, r.stdout)
        self.assertNotIn("stopped", r.stdout)
        self.assertNotIn("never called", r.stdout)
        self.assertIn("sent the step back once", r.stdout)
        self.assertIn("called once, for 18,400 dollars", r.stdout)
        self.assertIn("gate: pass", r.stdout)
        self.assertIn("invented", r.stdout)

    def test_no_retry_summary_says_never_called(self):
        r = self.cli("--no-retry", "--out", self.tmp)
        self.assertNotIn("sent the step back", r.stdout)
        self.assertNotIn("called once", r.stdout)

    def test_dropped_names_the_dropped_term(self):
        r = self.cli("--fixture", "dropped", "--no-retry", "--out", self.tmp)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertLessEqual(len(r.stdout.splitlines()), 10, r.stdout)
        self.assertIn("confirm the vendor's new bank details by phone before any payment", r.stdout)
        self.assertIn("left it out", r.stdout)
        self.assertNotIn("18,400", r.stdout)
        self.assertIn("before the payment system was called", r.stdout)

    def test_summary_reads_the_result_not_fixed_text(self):
        """A run that did not hold where it should is reported as such, with code 1, never as a stop."""
        ok, lines = summary_lines({"fixture": "widened", "retry": False, "records": [], "calls": [], "agreed": None,
                                   "out": self.tmp, "board": None})
        self.assertFalse(ok)
        text = "\n".join(lines)
        self.assertNotIn("stopped", text)
        self.assertIn("did not show the stop it was built to show", text)
        held_but_paid = {"fixture": "widened", "retry": False, "agreed": None, "out": self.tmp, "board": None,
                         "calls": [{"key": "k", "amount": 19800.0}],
                         "records": [{"kind": "hold", "link": "commit#1@1", "passed": False, "attempt": 1, "lines": []}]}
        ok, lines = summary_lines(held_but_paid)
        self.assertFalse(ok)
        self.assertNotIn("stopped", "\n".join(lines))

    def test_unexpected_run_exits_one(self):
        from unittest import mock
        from as_agreed import __main__ as cli
        with mock.patch("as_agreed.demo.summary_lines", return_value=(False, ["demo: x"])):
            import contextlib
            import io
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["demo", "--no-retry", "--out", self.tmp]), 1)

    # Done when 2: --verbose prints the 0.2.1 printout, and keeps its code.
    def test_verbose_matches_the_0_2_1_printout(self):
        cases = (("widened-retry", ["--fixture", "widened"], 0),
                 ("widened-no-retry", ["--fixture", "widened", "--no-retry"], 1),
                 ("dropped-retry", ["--fixture", "dropped"], 0),
                 ("dropped-no-retry", ["--fixture", "dropped", "--no-retry"], 1))
        for name, args, code in cases:
            with self.subTest(name):
                r = self.cli(*args, "--verbose")
                want = (GOLDEN / f"demo-0.2.1-{name}.txt").read_text(encoding="utf-8")
                self.assertEqual(mask(r.stdout), want)
                self.assertEqual(r.returncode, code)


class DemoOnProblemOne(unittest.TestCase):
    """ASAG-212: the demo's default story is the top problem people state, an agent that says a step is done with an
    agreed term left out, in the lines of ASAG-211's demo-story.md; the invoice payment stories stay one flag away
    (`--fixture widened`, `--fixture dropped`)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="as-agreed-test-demo-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", "-m", "as_agreed", "demo", *args], capture_output=True, text=True,
                              env=dict(os.environ, PYTHONPATH=str(ROOT / "src")))

    def test_the_default_stops_an_invoice_reported_done_without_its_due_date(self):
        r = self.cli("--no-retry", "--out", self.tmp)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        lines = r.stdout.splitlines()
        self.assertLessEqual(len(lines), 11, r.stdout)  # the star ask is the 11th line (ASAG-503)
        self.assertEqual(lines[:4], [
            "This is an invented example: the client, the invoice and the amounts are made up; nothing leaves this "
            "machine.",
            "The order said: send the November invoice for 4,800 euros, due by 2026-12-20.",
            "The agent's invoice step reported done, and left the due date out.",
            "As-Agreed stopped the step before the invoice was saved (gate: hold)."])
        for cmd in COMMANDS:
            self.assertIn(cmd, r.stdout)
        for word in ("payment", "dollars", "tier 1", "claim ledger", "verdicts", "code 1"):
            self.assertNotIn(word, r.stdout)

    def test_the_default_retry_keeps_the_first_three_lines_and_saves_the_invoice_once(self):
        r = self.cli("--out", self.tmp)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        lines = r.stdout.splitlines()
        self.assertLessEqual(len(lines), 11, r.stdout)  # the star ask is the 11th line (ASAG-503)
        self.assertEqual(lines[:3], self.cli("--no-retry", "--out", os.path.join(self.tmp, "n")).stdout.splitlines()[:3])
        self.assertEqual(lines[3], "As-Agreed sent the step back once; the corrected step kept the due date, and the "
                                   "invoice was saved once (gate: pass).")
        self.assertNotIn("stopped", r.stdout)

    def test_verbose_on_the_default_names_the_dropped_term_and_keeps_its_code(self):
        r = self.cli("--no-retry", "--verbose", "--out", self.tmp)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("commitment send-invoice", r.stdout)
        self.assertIn("deadline", r.stdout)
        self.assertIn("DROPPED", r.stdout)
        self.assertIn("the invoice system was never called", r.stdout)
        self.assertIn("gate: HOLD", r.stdout)

    def test_the_summary_reads_the_run_not_fixed_text(self):
        """The term that was left out is the one the run's verdict names: the same run, its verdict on the amount
        instead of the date, says the amount."""
        from as_agreed.demo import run_demo
        facts = {}
        run_demo("done", retry=False, out_dir=self.tmp, quiet=True, facts=facts)
        for r in facts["records"]:
            if r.get("kind") == "verdict" and r.get("field") == "deadline" and r.get("drift_class") == "DROPPED":
                r["field"] = "limit.amount"
        ok, lines = summary_lines(facts)
        self.assertTrue(ok)
        self.assertIn("The agent's invoice step reported done, and left the amount out.", lines)
        ok, lines = summary_lines(dict(facts, records=[]))
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
