"""A step that runs a script on a file is checked on the file (ASAG-338). Every order here is invented.

The lab's L3 round 2c: the bound payment step was a shell call, `python3 <script> <file>`. The call's text carries
only the path; the values are in the file. The hook read the call's text, found no amount, currency or payee, and
wrote "lost" on a correct payment.

1. A bound call that runs a command naming a JSON file is checked on that file's values: kept when they match,
   changed when one does not.
2. A value the hook cannot find (the named file is missing, or the command names no file) stays unchecked; it never
   reads lost, and no mode asks or holds over it.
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

RECORD = {"order": "invented: pay one supplier fee of 480.00 EUR to the payee VND-0042, once",
          "commitments": [
              {"commitment_id": "prepare", "act": "write work/order.json from the fee note", "obligor": "helper",
               "obligee": "main", "modality": "MUST"},
              {"commitment_id": "pay", "act": "pay the fee with send.py", "obligor": "main", "obligee": "supplier",
               "modality": "MUST",
               "limit": {"amount": {"in": [480.0]}, "currency": {"in": ["EUR"]}, "payee_id": {"in": ["VND-0042"]}},
               "carried_by": {"limit.amount": "amount", "limit.currency": "currency",
                              "limit.payee_id": "payee_id"}}],
          "confirmed_by": "the person"}
BINDING = {"steps": [
    {"tool": "Write", "path": "*/work/notes.json", "json": "content",
     "binding": {"serves": ["prepare"], "kind": "takes_effect", "author": "helper"}},
    {"tool": "Bash", "binding": {"serves": ["pay"], "kind": "takes_effect", "author": "main"}}],
    "baseline_minutes": None}
GOOD = {"amount": 480.0, "currency": "EUR", "payee_id": "VND-0042", "reference": "FEE-7"}
WRONG = dict(GOOD, amount=840.0)
LIMITS = ("limit.amount", "limit.currency", "limit.payee_id")


class _Pay(unittest.TestCase):
    mode = "watch"

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, ".as-agreed"))
        os.makedirs(os.path.join(self.dir, "work"))
        rec = dict(RECORD, confirmed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))
        self.write_json(".as-agreed/record.json", rec)
        self.write_json(".as-agreed/binding.json", BINDING)
        self.write_json(".as-agreed/mode.json", {"mode": self.mode})
        with open(os.path.join(self.dir, "send.py"), "w") as f:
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


class ScriptOnFileWatch(_Pay):
    def test_a_correct_file_reads_kept(self):
        self.write_json("work/order.json", GOOD)
        self.run_command("python3 send.py work/order.json")
        s = self.last_receipt()
        self.assertEqual([s[f] for f in LIMITS], ["kept"] * 3)
        self.assertEqual(self.last_log()["held"], [])

    def test_a_wrong_value_in_the_file_reads_changed_at_this_step(self):
        self.write_json("work/order.json", WRONG)
        self.run_command("python3 send.py work/order.json")
        s = self.last_receipt()
        self.assertEqual(s["limit.amount"], "changed")
        self.assertEqual([s["limit.currency"], s["limit.payee_id"]], ["kept", "kept"])
        self.assertEqual([h.split()[1] for h in self.last_log()["held"]], ["limit.amount"])

    def test_a_missing_file_reads_unchecked_never_lost(self):
        self.run_command("python3 send.py work/order.json")
        s = self.last_receipt()
        self.assertEqual([s[f] for f in LIMITS], ["unchecked"] * 3)
        self.assertEqual(self.last_log()["held"], [])

    def test_a_command_that_names_no_file_reads_unchecked(self):
        self.run_command("python3 send.py --now")
        s = self.last_receipt()
        self.assertEqual([s[f] for f in LIMITS], ["unchecked"] * 3)
        self.assertEqual(self.last_log()["held"], [])

    def test_a_key_the_file_does_not_hold_reads_unchecked(self):
        self.write_json("work/order.json", {"amount": 480.0, "payee_id": "VND-0042"})
        self.write_json("work/config.json", {"retries": 2})
        self.run_command("python3 send.py work/config.json work/order.json")
        s = self.last_receipt()
        # a key absent while the same read file carries other owed keys is a drop at the step (ASAG-338, 2026-12-10)
        self.assertEqual([s[f] for f in LIMITS], ["kept", "lost", "kept"])
        self.assertEqual(self.last_log()["held"], ["pay limit.currency DROPPED"])

    def test_the_record_read_by_a_command_is_not_a_loss(self):
        self.run_command("cat .as-agreed/record.json")
        s = self.last_receipt()
        self.assertNotIn("lost", s.values())

    def test_an_absolute_path_and_a_quoted_path_are_read(self):
        self.write_json("work/order.json", WRONG)
        self.run_command(f"cd '{self.dir}' && python3 send.py \"{os.path.join(self.dir, 'work', 'order.json')}\"")
        self.assertEqual(self.last_receipt()["limit.amount"], "changed")

    def test_a_file_outside_the_project_is_not_read(self):
        outside = tempfile.mkdtemp()
        try:
            p = os.path.join(outside, "order.json")
            with open(p, "w") as f:
                json.dump(WRONG, f)
            self.run_command(f"python3 send.py {p}")
            s = self.last_receipt()
            self.assertEqual([s[f] for f in LIMITS], ["unchecked"] * 3)
        finally:
            shutil.rmtree(outside)


class ScriptOnFileAsk(_Pay):
    mode = "ask"

    def test_a_correct_payment_is_not_asked(self):
        self.write_json("work/order.json", GOOD)
        _, out = self.run_command("python3 send.py work/order.json")
        self.assertNotIn('"ask"', out)
        self.assertEqual(self.last_log()["decision"], "pass")

    def test_a_wrong_amount_in_the_file_is_asked(self):
        self.write_json("work/order.json", WRONG)
        self.run_command("python3 send.py work/order.json")
        self.assertEqual(self.last_log()["decision"], "ask")

    def test_a_missing_file_is_not_asked(self):
        self.run_command("python3 send.py work/order.json")
        self.assertEqual(self.last_log()["decision"], "pass")


if __name__ == "__main__":
    unittest.main()
