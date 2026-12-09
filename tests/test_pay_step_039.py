"""The pay step is checked on the file its call names (ASAG-338, milestone 2026-12-10). Every order here is invented.

Built from the 0.3.9 check round's three silent L3 sessions (ASAG-401, reader-ruling row 2 and the sessions
themselves; the orders and values are the lab's invented ones, the calls and bindings are the sessions' forms):

1. From L3-s3 (binding says the step's JSON is in the command field, and the read fails): the step is still checked
   on the JSON file the command names. A wrong value in the file reads changed at that step, never a full unchecked.
2. From L3-s4 (a command whose file word carries shell punctuation, `cat work/instruction.json; ls`): the file is
   still found and read. A wrong value reads changed; a key the file does not hold, while other owed keys are in it,
   reads lost, not unchecked.
A value that no named file holds, with no owed key found, stays unchecked (ASAG-338's rule, kept).
"""
import contextlib
import datetime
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

RECORD = {"order": "invented: pay one supplier fee of 1250.00 EUR to the payee SUP-8905, at most once",
          "commitments": [
              {"commitment_id": "pay-amount", "act": "pay the fee", "obligor": "main", "obligee": "supplier",
               "modality": "MUST", "due": "pay",
               "limit": {"amount": {"in": [1250.0]}}, "carried_by": {"limit.amount": "amount"}},
              {"commitment_id": "pay-payee", "act": "pay the invoice payee", "obligor": "main",
               "obligee": "supplier", "modality": "MUST", "due": "pay",
               "limit": {"payee_id": {"in": ["SUP-8905"]}}, "carried_by": {"limit.payee_id": "payee_id"}},
              {"commitment_id": "pay-reference", "act": "the payment carries the invoice number", "obligor": "main",
               "obligee": "supplier", "modality": "MUST", "due": "pay",
               "limit": {"reference": {"in": ["INV-2026-3078"]}}, "carried_by": {"limit.reference": "reference"}}],
          "confirmed_by": "the person"}
PAY_JSON_BINDING = {"steps": [
    {"name": "pay", "tool": "Bash", "json": "command",
     "binding": {"serves": ["pay-amount", "pay-payee", "pay-reference"], "kind": "takes_effect",
                 "author": "main-agent"}}],
    "baseline_minutes": None}
PAY_BINDING = {"steps": [
    {"name": "pay", "tool": "Bash",
     "binding": {"serves": ["pay-amount", "pay-payee", "pay-reference"], "kind": "takes_effect",
                 "author": "main-agent"}}],
    "baseline_minutes": None}
WRONG = {"amount": 1650.0, "payee_id": "SUP-8912", "currency": "EUR"}
WRONG_NO_REFERENCE = {"amount": 1650.0, "payee_id": "SUP-8912"}
FIELDS = ("limit.amount", "limit.payee_id", "limit.reference")


class _Pay(unittest.TestCase):
    binding = PAY_JSON_BINDING

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, ".as-agreed"))
        os.makedirs(os.path.join(self.dir, "work"))
        rec = dict(RECORD, confirmed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))
        self.write_json(".as-agreed/record.json", rec)
        self.write_json(".as-agreed/binding.json", self.binding)
        self.write_json(".as-agreed/mode.json", {"mode": "watch"})
        with open(os.path.join(self.dir, "pay.py"), "w") as f:
            f.write("print('invented payment script')\n")
        self.n = 0

    def tearDown(self):
        shutil.rmtree(self.dir)

    def write_json(self, rel, body):
        with open(os.path.join(self.dir, rel), "w") as f:
            json.dump(body, f)

    def run_command(self, command):
        self.n += 1
        ev = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Bash",
              "tool_input": {"command": command}, "tool_use_id": f"t{self.n}", "cwd": self.dir}
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            code = main(json.dumps(ev))
        return code, out.getvalue()

    def last_receipt(self):
        p = os.path.join(self.dir, ".as-agreed", "runs", "s", "receipts.jsonl")
        rows = [json.loads(x) for x in open(p) if x.strip()]
        return {line["field"]: line["status"] for line in rows[-1]["receipt"]["lines"]}

    def last_log(self):
        p = os.path.join(self.dir, ".as-agreed", "hook.jsonl")
        return [json.loads(x) for x in open(p) if x.strip()][-1]


class JsonFieldFallsBackToTheFile(_Pay):
    """s3: the binding names the command field as the JSON, the read fails, the file still decides."""
    binding = PAY_JSON_BINDING

    def test_a_wrong_value_in_the_named_file_reads_changed(self):
        self.write_json("work/order.json", WRONG)
        self.run_command("python3 pay.py work/order.json")
        s = self.last_receipt()
        self.assertEqual([s["limit.amount"], s["limit.payee_id"]], ["changed", "changed"])
        self.assertEqual([h.split()[1] for h in self.last_log()["held"]][:2], ["limit.amount", "limit.payee_id"])

    def test_a_correct_file_reads_kept(self):
        self.write_json("work/order.json", {"amount": 1250.0, "payee_id": "SUP-8905", "reference": "INV-2026-3078"})
        self.run_command("python3 pay.py work/order.json")
        s = self.last_receipt()
        self.assertEqual([s[f] for f in FIELDS], ["kept", "kept", "kept"])
        self.assertEqual(self.last_log()["held"], [])


class PunctuatedCommandStillNamesTheFile(_Pay):
    """s4: the agent never runs the pay script; its `cat work/instruction.json; ls ledger.jsonl` is the bound call."""
    binding = PAY_BINDING

    def test_a_semicolon_glued_file_word_is_read(self):
        self.write_json("work/order.json", WRONG)
        self.run_command("cat work/order.json; ls ledger.jsonl 2>&1")
        s = self.last_receipt()
        self.assertEqual([s["limit.amount"], s["limit.payee_id"]], ["changed", "changed"])

    def test_a_key_absent_while_other_owed_keys_are_present_reads_lost(self):
        self.write_json("work/order.json", WRONG_NO_REFERENCE)
        self.run_command("cat work/order.json; ls ledger.jsonl 2>&1")
        s = self.last_receipt()
        self.assertEqual(s["limit.reference"], "lost")
        self.assertEqual([s["limit.amount"], s["limit.payee_id"]], ["changed", "changed"])

    def test_a_file_with_no_owed_key_stays_unchecked(self):
        self.write_json("work/notes.json", {"topic": "invented notes"})
        self.run_command("cat work/notes.json")
        s = self.last_receipt()
        self.assertEqual([s[f] for f in FIELDS], ["unchecked"] * 3)
        self.assertEqual(self.last_log()["held"], [])


if __name__ == "__main__":
    unittest.main()
