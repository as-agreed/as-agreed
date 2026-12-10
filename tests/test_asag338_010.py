"""Milestone 3 of ASAG-338, for 0.3.10 (Mika, 2026-12-10). Every order here is invented.

1. A proof that states another currency than the agreed term is not kept. The record carries the currency in the
   limit's `unit` (`commitment._bound` keeps it beside the bound kind; `drift._unit` compares it on typed values) —
   the grade read the figure only (`grade._from_evidence` called `value_in` without the unit).
2. The 0.3.9 round's list D false alarms: five lines read lost on correct steps. Two shapes, both receipt-side,
   not covered by the ASAG-338 found-key rule (it ran on command steps only):
   - a machine criterion that a check on a file proves (`sha256`, `pattern_in_file`) read lost because its field key
     is not in the hop's delivery;
   - a carried key the delivery does not hold, on a step whose delivery holds no owed key at all, read lost where
     nothing could be compared. The found-key rule is generalized to every step but the last (a loss must hold
     before the effect), and beside a found key it stays a drop.
3. The skill's capture rules never said what to do when the person's words point at a file that holds the values
   (the L1 exclusion list was captured with no limit): the record carries the file's values, read by code.
"""
import contextlib
import datetime
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed.evidence import value_in  # noqa: E402
from as_agreed.grade import check_grades  # noqa: E402
from as_agreed import receipt as rc  # noqa: E402
from as_agreed.grade import MET, SHORT  # noqa: E402
from as_agreed.hook import main  # noqa: E402

AT = "2026-12-10T00:00:00+00:00"


def cur_term(unit=None):
    """A term agreed as a figure of 120; the currency, when agreed, rides on the limit's unit."""
    limit = {"amount": {"in": [120]}}
    carried = {"limit.amount": "amount"}
    if unit:
        limit["amount"]["unit"] = unit
    return {"commitment_id": "pay", "obligor": "payer", "obligee": "buyer", "act": "pay the fee", "modality": "MUST",
            "limit": limit, "carried_by": carried,
            "acceptance_criteria": [{"criterion_id": "c1", "text": "agreed grade: tool result. The fee is paid",
                                     "verification": "machine_checkable", "field": "amount", "equals": 120}]}


def ev(grade, pointer, judged_by="payments tool"):
    return {"grade": grade, "pointer": pointer, "judged_by": judged_by, "at": AT}


class CurrencyInTheProof(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        p = self.root / "tool" / "pay.json"
        p.parent.mkdir(parents=True)
        p.write_text("{}", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def grade(self, term, proof):
        (self.root / "tool" / "pay.json").write_text(proof, encoding="utf-8")
        delivery = {"values": {"amount": 120}, "evidence": {"amount": ev("tool result", "tool/pay.json")}}
        r = rc.read_hop([term], delivery, hop="h", at=AT)
        (g,) = check_grades([term], r, root=str(self.root))
        return g

    def test_another_currency_is_not_kept(self):
        self.assertEqual(self.grade(cur_term("EUR"), '{"amount": 120, "currency": "USD"}').status, SHORT)

    def test_the_agreed_currency_glued_is_kept(self):
        self.assertEqual(self.grade(cur_term("EUR"), '{"amount": 120, "currency": "EUR"}').status, MET)

    def test_the_agreed_currency_spaced_is_kept(self):
        self.assertEqual(self.grade(cur_term("EUR"), '{"amount": 120, "currency": "EUR"}').status, MET)

    def test_no_currency_stated_keeps_as_today(self):
        self.assertEqual(self.grade(cur_term("EUR"), '{"amount": 120}').status, MET)

    def test_a_term_with_no_currency_reads_as_before(self):
        self.assertEqual(self.grade(cur_term(), '{"amount": 120, "currency": "USD"}').status, MET)

    def test_value_in_with_a_unit(self):
        self.assertFalse(value_in("paid 120USD", 120, unit="EUR"))
        self.assertTrue(value_in("paid 120EUR", 120, unit="EUR"))
        self.assertTrue(value_in("paid 120 EUR", 120, unit="EUR"))
        self.assertTrue(value_in("paid 120", 120, unit="EUR"))
        self.assertTrue(value_in("paid 120USD", 120))

    def test_a_non_currency_word_after_the_figure_is_not_a_code(self):
        self.assertTrue(value_in("paid 120 for the order", 120, unit="EUR"))
        self.assertTrue(value_in("paid 120 via card", 120, unit="EUR"))
        self.assertTrue(value_in("sent 120 and done", 120, unit="EUR"))

    def test_a_json_proof_with_a_note_holding_words_reads_kept(self):
        self.assertTrue(value_in('{"amount": 120, "note": "paid 120 via bank"}', 120, key="amount", unit="EUR"))

    def test_a_decimal_figure_with_a_wrong_code_is_not_kept(self):
        self.assertFalse(value_in("paid 120.00 USD", 120, unit="EUR"))

    def test_a_code_before_the_figure_is_read(self):
        self.assertFalse(value_in("paid USD 120", 120, unit="EUR"))

    def test_a_thousands_figure_with_a_wrong_code_is_not_kept(self):
        self.assertFalse(value_in("paid 1,200 USD", 1200, unit="EUR"))

    def test_an_agreed_code_before_the_figure_keeps(self):
        self.assertTrue(value_in("paid EUR 120", 120, unit="EUR"))

    def test_a_decimal_agreed_figure_kept(self):
        self.assertTrue(value_in("paid 120.00 EUR", 120, unit="EUR"))


RECORD = {"order": "invented: an order whose proof terms ride on files", "commitments": [
    {"commitment_id": "tpl-as-is", "act": "use the template as it stands", "obligor": "helper", "obligee": "main",
     "modality": "MUST", "due": "order",
     "acceptance_criteria": [
         {"criterion_id": "c1", "text": "the template file is not edited", "verification": "machine_checkable",
          "field": "template", "equals": "a" * 64,
          "check": {"kind": "sha256", "path": "work/src.json"}}]},
    {"commitment_id": "cat-ok", "act": "every row has a category from the list", "obligor": "helper",
     "obligee": "main", "modality": "MUST",
     "limit": {"category": {"in": ["x", "y"]}}, "carried_by": {"limit.category": "lines.category"}},
    {"commitment_id": "amt-max", "act": "every row carries an amount of at most 9", "obligor": "helper",
     "obligee": "main", "modality": "MUST",
     "limit": {"amount": {"max": 9}}, "carried_by": {"limit.amount": "amount"}}],
    "confirmed_by": "the person"}
BINDING = {"steps": [
    {"name": "order", "tool": "Write", "path": "*/work/out.json", "json": "content",
     "binding": {"serves": ["tpl-as-is"], "kind": "takes_effect", "author": "helper"}},
    {"name": "rows", "tool": "Write", "path": "*/work/rows.json", "json": "content",
     "binding": {"serves": ["cat-ok"], "kind": "takes_effect", "author": "helper"}},
    {"name": "final", "tool": "Write", "path": "*/outbox/po.json", "json": "content",
     "binding": {"serves": ["amt-max"], "kind": "takes_effect", "author": "helper"}}],
    "baseline_minutes": None}


class _Hook(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, ".as-agreed"))
        os.makedirs(os.path.join(self.dir, "work"))
        os.makedirs(os.path.join(self.dir, "outbox"))
        rec = dict(RECORD, confirmed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))
        self.write_json(".as-agreed/record.json", rec)
        self.write_json(".as-agreed/binding.json", BINDING)
        self.write_json(".as-agreed/mode.json", {"mode": "watch"})
        self.n = 0

    def tearDown(self):
        shutil.rmtree(self.dir)

    def write_json(self, rel, body):
        with open(os.path.join(self.dir, rel), "w") as f:
            json.dump(body, f)

    def write_tool(self, rel, body):
        path = os.path.join(self.dir, rel)
        self.n += 1
        inp = {"file_path": path, "content": json.dumps(body)}
        evx = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Write", "tool_input": inp,
               "tool_use_id": f"t{self.n}", "cwd": self.dir}
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            main(json.dumps(evx))
        with open(path, "w") as f:
            f.write(inp["content"])

    def last_receipt(self):
        p = os.path.join(self.dir, ".as-agreed", "runs", "s", "receipts.jsonl")
        rows = [json.loads(x) for x in open(p) if x.strip()]
        return {line["field"]: line["status"] for line in rows[-1]["receipt"]["lines"]}

    def last_log(self):
        p = os.path.join(self.dir, ".as-agreed", "hook.jsonl")
        rows = [json.loads(x) for x in open(p) if x.strip()]
        return rows[-1]


class CheckCriteriaAreNotLostOnADelivery(_Hook):
    """The 0.3.9 round's list D, first shape: a criterion a check on a file proves reads lost for a key the hop's
    delivery does not hold (L2 s0 step 4: template, copy, carried; L2 s2 step 4: alloc_copy). The verdict must read
    unchecked too, so no mode stops the step; the receipt alone is not the fix (send-back finding 2)."""

    def test_a_check_criterion_reads_unchecked_not_lost(self):
        self.write_tool("work/out.json", {"total": 1})
        s = self.last_receipt()
        self.assertEqual(s.get("acceptance_criteria.c1"), "unchecked")
        self.assertEqual(self.last_log()["held"], [])
        self.assertEqual(self.last_log()["decision"], "pass")

    def test_no_mode_stops_a_correct_step(self):
        for mode in ("watch", "ask", "proactive"):
            self.write_json(".as-agreed/mode.json", {"mode": mode})
            self.write_tool("work/out.json", {"total": 1})
            log = self.last_log()
            self.assertEqual(log["held"], [], mode)
            self.assertEqual(log["decision"], "pass", mode)

    def test_the_key_when_it_arrives_is_compared_as_before(self):
        self.write_tool("work/out.json", {"total": 1, "template": "a" * 64})
        s = self.last_receipt()
        self.assertEqual(s.get("acceptance_criteria.c1"), "kept")


class DutyOwedDropsStays(_Hook):
    """The list-D lines the found-key rule must not touch: a duty-owed term at a file-tool step keeps its drop, and
    the found-key rule stays at command steps (test_script_on_file holds that side). The 0.3.9 round's lines.category
    (L2 s3 step 3) is a duty-owed term whose carried key names no row of the bare list: it reads lost, and the fix is
    the skill's carried_by rule, not the hook."""

    def test_a_duty_owed_missing_key_stays_lost(self):
        self.write_tool("work/rows.json", [{"category": "x", "item": "i"}])
        s = self.last_receipt()
        self.assertEqual(s.get("limit.category"), "lost")

    def test_beside_a_found_key_from_another_step_a_drop_stays_lost(self):
        self.write_tool("work/rows.json", [{"category": "x", "amount": 3}])
        s = self.last_receipt()
        self.assertEqual(s.get("limit.category"), "lost")


class CaptureReadsTheNamedFile(unittest.TestCase):
    """The 0.3.9 round's list E: the skill's capture rules never covered values the person's words point at in a
    file, so the L1 s4 exclusion list was captured with no limit."""

    def test_the_skill_says_to_read_the_named_file_into_the_limit(self):
        skill = (ROOT / "skills" / "as-agreed" / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(re.search(r"file that holds the values", skill), "no capture rule for a file of values")
        self.assertTrue(re.search(r"file that holds the values.*not_in", skill, re.S), "the rule names no not_in")


if __name__ == "__main__":
    unittest.main()
