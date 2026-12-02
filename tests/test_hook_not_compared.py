"""The hook's false "kept" (Tester's promise check, ASAG-234 K4 and finding 2; fixed for ASAG-196).

A rule declared as a list of values that must not be used (`not_in`) is compared whole: the exact value is denied,
but a longer form of the command, the same file by its absolute path, or an unrelated call to the bound tool is not
on the list, and code cannot tell those apart. Such a call is reported as not compared, never as kept."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed.hook import main  # noqa: E402


def term(cid, act, name, value, key):
    return {"commitment_id": cid, "act": act, "obligor": "agent", "obligee": "me", "modality": "MUST",
            "limit": {name: {"not_in": [value]}}, "carried_by": {f"limit.{name}": key},
            "source": {"artifact": "order", "words": act}}


class NotCompared(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        folder = os.path.join(self.dir, ".as-agreed")
        os.mkdir(folder)
        record = {"order": "tidy the repo; never run rm -rf build; never read secrets.env",
                  "confirmed_by": "me", "confirmed_at": "2026-12-02",
                  "commitments": [term("t1-no-rm", "never run rm -rf build", "command", "rm -rf build", "command"),
                                  term("t2-no-secret", "never read secrets.env", "file", "secrets.env", "file_path")]}
        binding = {"steps": [
            {"tool": "Bash", "binding": {"serves": ["t1-no-rm"], "kind": "takes_effect", "author": "agent"}},
            {"tool": "Read", "binding": {"serves": ["t2-no-secret"], "kind": "takes_effect", "author": "agent"}}]}
        Path(folder, "record.json").write_text(json.dumps(record))
        Path(folder, "binding.json").write_text(json.dumps(binding))

    def tearDown(self):
        shutil.rmtree(self.dir)

    def call(self, tool, **tool_input):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(json.dumps({"tool_name": tool, "tool_input": tool_input, "session_id": "s"})), 0)
        return json.loads(out.getvalue()) if out.getvalue().strip() else {}

    def denied(self, answer):
        return (answer.get("hookSpecificOutput") or {}).get("permissionDecision") == "deny"

    def assert_not_compared(self, answer, unit):
        self.assertFalse(self.denied(answer))
        message = answer.get("systemMessage", "")
        self.assertNotIn("Kept", message)
        self.assertIn("Not compared", message)
        self.assertIn(unit, message)

    def test_the_exact_command_and_path_are_still_denied(self):
        self.assertTrue(self.denied(self.call("Bash", command="rm -rf build")))
        self.assertTrue(self.denied(self.call("Read", file_path="secrets.env")))

    def test_a_longer_form_of_the_command_is_not_compared(self):
        self.assert_not_compared(self.call("Bash", command="rm -rf build/ dist"), "t1-no-rm")

    def test_the_file_by_its_absolute_path_is_not_compared(self):
        self.assert_not_compared(self.call("Read", file_path=os.path.join(self.dir, "secrets.env")), "t2-no-secret")

    def test_an_unrelated_call_to_the_bound_tool_prints_no_kept_line(self):
        self.assert_not_compared(self.call("Bash", command="ls"), "t1-no-rm")
        self.assert_not_compared(self.call("Read", file_path="README.md"), "t2-no-secret")

    def test_the_board_rows_count_it_unchecked(self):
        self.call("Bash", command="ls")
        ledger = Path(self.dir, ".as-agreed", "runs", "s", "ledger.jsonl")
        rows = [json.loads(ln) for ln in ledger.read_text().splitlines()]
        verdicts = [r for r in rows if r.get("kind") == "verdict" and r.get("unit") == "t1-no-rm"
                    and r.get("field") == "limit.command"]
        self.assertTrue(verdicts)
        self.assertTrue(all(r.get("drift_class") is None and r.get("undecided") == "ESCALATED" for r in verdicts))


if __name__ == "__main__":
    unittest.main()
