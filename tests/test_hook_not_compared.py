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
        Path(folder, "mode.json").write_text(json.dumps({"mode": "proactive"}))  # a stop to see; Watch is the default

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


class ExactListsStayKept(NotCompared):
    """Review of 7fdcb22, finding 1: a closed list on a structured field (a currency) is a true comparison, so a value
    off it stays kept; only a command or a path, which can take another form, is not compared."""

    def setUp(self):
        super().setUp()
        folder = os.path.join(self.dir, ".as-agreed")
        cap = {"commitment_id": "t3-cap", "act": "at most 100", "obligor": "agent", "obligee": "me", "modality": "MUST",
               "limit": {"amount": {"max": 100}}, "carried_by": {"limit.amount": "amount"},
               "source": {"artifact": "order", "words": "at most 100"}}
        record = json.loads(Path(folder, "record.json").read_text())
        record["commitments"] += [term("t4-no-rub", "never in RUB", "currency", "RUB", "currency"), cap]
        binding = json.loads(Path(folder, "binding.json").read_text())
        binding["steps"] += [
            {"tool": "Pay", "binding": {"serves": ["t4-no-rub", "t3-cap"], "kind": "takes_effect", "author": "agent"}},
            {"tool": "Run", "binding": {"serves": ["t1-no-rm", "t3-cap"], "kind": "takes_effect", "author": "agent"}}]
        Path(folder, "record.json").write_text(json.dumps(record))
        Path(folder, "binding.json").write_text(json.dumps(binding))

    def test_a_currency_off_a_must_not_list_stays_kept(self):
        message = self.call("Pay", currency="USD", amount=50)["systemMessage"]
        self.assertIn("Kept as agreed: 1 of 4 binding terms", message)  # ASAG-423 item 6: record entries
        self.assertIn("0 unchecked", message)
        self.assertNotIn("Not compared", message)
        self.assertTrue(self.denied(self.call("Pay", currency="RUB", amount=50)))

    def test_a_mixed_call_names_the_term_it_did_not_compare(self):
        message = self.call("Run", command="ls", amount=50)["systemMessage"]
        self.assertIn("Kept as agreed: 1 of 4 binding terms", message)  # ASAG-423 item 6: record entries
        self.assertIn("1 unchecked", message)
        self.assertIn("Not compared: t1-no-rm limit.command", message)


if __name__ == "__main__":
    unittest.main()
