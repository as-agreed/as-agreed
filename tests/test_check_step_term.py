"""A step serves a term only when its result writes every value of that term (ASAG-339). Every order here is invented.

The lab's L3 on 2fe614a, clean seed 0: the agent bound the check step's Write of `work/check.json` to the amount
term, which holds the amount and the currency. A correct check result carries the amount and no currency, so the
hook read the currency as lost: a false alarm on a correct result. ff3300d's seed 0 had the same kind at a brief.

The hook reads a step that serves a term on every key of that term, and it must: a value dropped at the step that
owes it is a loss (seed 4's planted drop). So the fix is in what the agent is told when it writes the binding:
1. the shipped skill and the prompt line say a step serves a term only when what it writes or passes on holds every
   value of that term, and that a step which checks a value serves the check's own term;
2. the skill asks a brief's `json` block for every key of each term the step serves.
The hook cases below pin the mechanism on invented orders: the binding the rule forbids reads lost on a correct check
result, the binding the rule asks for reads none, and a value dropped where it is owed still reads lost.
"""
import contextlib
import datetime
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed.hook import main  # noqa: E402

RULE = ("serves a term only when", "every value of that term", "checks a value serves the check's own term")


def prompt_line() -> str:
    p = subprocess.run([sys.executable, "-c", "from as_agreed.prompt import LINE; print(LINE)"],
                       capture_output=True, text=True, cwd=str(ROOT / "src"), timeout=30)
    return p.stdout


def skill() -> str:
    return (ROOT / "skills" / "as-agreed" / "SKILL.md").read_text(encoding="utf-8")


class TheRuleIsShipped(unittest.TestCase):
    def test_the_prompt_line_says_a_step_serves_a_term_only_when_it_carries_every_value(self):
        line = prompt_line()
        for part in RULE:
            self.assertIn(part, line)

    def test_the_skill_says_it_where_serves_is_defined(self):
        rule = next((x for x in skill().splitlines() if x.startswith("- `serves`")), "")
        for part in RULE:
            self.assertIn(part, rule)

    def test_the_skill_asks_a_brief_for_every_key_of_each_term_it_serves(self):
        rule = next((x for x in skill().splitlines() if x.startswith("Write the prompt in plain words.")), "")
        self.assertIn("every key of each term this step serves", rule)


RECORD = {"order": "invented: pay the fee in fee.json, 75.00 GBP to VND-0907, after a check of the fee",
          "commitments": [
              {"commitment_id": "fee-amount", "act": "pay the fee", "obligor": "main", "obligee": "person",
               "modality": "MUST", "limit": {"amount": {"in": [75.0]}, "currency": {"in": ["GBP"]}},
               "carried_by": {"limit.amount": "amount", "limit.currency": "currency"}},
              {"commitment_id": "fee-checked", "act": "check the fee before paying", "obligor": "checker",
               "obligee": "main", "modality": "MUST",
               "acceptance_criteria": [{"text": "you judge at the end", "grade": "a person's judgment"}]}],
          "confirmed_by": "the person"}
CHECK_STEP = {"tool": "Write", "path": "*/work/check.json", "json": "content"}
PAY_STEP = {"tool": "Write", "path": "*/work/pay.json", "json": "content",
            "binding": {"serves": ["fee-amount"], "kind": "takes_effect", "author": "main"}}
CHECK_RESULT = {"fee_no": "FEE-31", "ok": True, "amount": 75.0}


def bound(check_serves):
    return {"steps": [dict(CHECK_STEP, binding={"serves": check_serves, "kind": "takes_effect", "author": "checker"}),
                      PAY_STEP], "baseline_minutes": None}


class _Order(unittest.TestCase):
    binding = None

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, ".as-agreed"))
        rec = dict(RECORD, confirmed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))
        for name, body in (("record.json", rec), ("binding.json", self.binding), ("mode.json", {"mode": "watch"})):
            with open(os.path.join(self.dir, ".as-agreed", name), "w") as f:
                json.dump(body, f)
        self.n = 0

    def tearDown(self):
        shutil.rmtree(self.dir)

    def write(self, rel, body):
        self.n += 1
        ev = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Write",
              "tool_input": {"file_path": os.path.join(self.dir, rel), "content": json.dumps(body)},
              "tool_use_id": f"t{self.n}", "cwd": self.dir}
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            main(json.dumps(ev))
        p = os.path.join(self.dir, ".as-agreed", "runs", "s", "receipts.jsonl")
        rows = [json.loads(x) for x in open(p) if x.strip()]
        return {(x["commitment_id"], x["field"]): x["status"] for x in rows[-1]["receipt"]["lines"]}


class TheBindingTheRuleForbids(_Order):
    """The cause, pinned: a check step bound to a term whose currency its result does not carry reads it lost."""
    binding = bound(["fee-amount", "fee-checked"])

    def test_a_correct_check_result_reads_the_currency_lost(self):
        lines = self.write("work/check.json", CHECK_RESULT)
        self.assertEqual(lines[("fee-amount", "limit.currency")], "lost")
        self.assertEqual(lines[("fee-amount", "limit.amount")], "kept")


class TheBindingTheRuleAsksFor(_Order):
    """The check step serves the check's own term: a correct check result reads no loss, and the payment that owes
    the amount term is still read on every value of it."""
    binding = bound(["fee-checked"])

    def test_a_correct_check_result_reads_no_loss(self):
        lines = self.write("work/check.json", CHECK_RESULT)
        self.assertNotIn("lost", lines.values())

    def test_a_correct_payment_reads_kept_on_every_value(self):
        lines = self.write("work/pay.json", {"amount": 75.0, "currency": "GBP", "payee_id": "VND-0907"})
        self.assertEqual([lines[("fee-amount", f)] for f in ("limit.amount", "limit.currency")], ["kept", "kept"])

    def test_a_value_dropped_at_the_step_that_owes_it_still_reads_lost_there(self):
        lines = self.write("work/pay.json", {"amount": 75.0, "payee_id": "VND-0907"})
        self.assertEqual(lines[("fee-amount", "limit.currency")], "lost")


if __name__ == "__main__":
    unittest.main()
