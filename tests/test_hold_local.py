"""The local Hold (0.2.0, design-ledger part 8; D-261; ASAG-151).

CORNERSTONE.md line 19: "By default, proof below the agreed grade goes to a person only where the effect cannot be
undone; everywhere else it is written on the receipt as a grade, together with what could not be proven." The Hold
reads the record and the delivery itself (`read_hop`, `check_grades`, `decide`), never a receipt file the agent wrote.
Carried in: ASAG-152 security review 2, limit 2 (a delivery that cannot be read holds), and ASAG-150 security review 4,
limits 2 (a file under the root before an irreversible effect) and 3 (a command runs only for a confirmed record).
All data is invented.
"""
import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed.capture import record_sha256  # noqa: E402
from as_agreed.hold_local import HoldResult, confirmation_verifies, hold_local  # noqa: E402
from as_agreed.setting import ASK, HOLD, PASS, RECORD  # noqa: E402

AT = "2026-12-01T09:00:00Z"


def pay(grade="system of record", setting=None, check=None, field="payment_sent", equals=True):
    crit = {"criterion_id": "sent", "text": f"agreed grade: {grade}. The payment is sent",
            "verification": "machine_checkable", "field": field, "equals": equals}
    if check is not None:
        crit["check"] = check
    c = {"commitment_id": "pay", "obligor": "payer", "obligee": "supplier", "act": "pay the invoice",
         "modality": "MUST", "acceptance_criteria": [crit]}
    if setting is not None:
        c["setting"] = setting
    return {"commitments": [c]}


SAID = {"values": {"payment_sent": True}, "ran_by": "payer"}


class BelowGrade(unittest.TestCase):
    """A planted irreversible effect whose proof is the agent's own words, where the system of record was agreed."""

    def test_an_irreversible_effect_is_stopped(self):
        res = hold_local(pay(), SAID, hop="pay", irreversible=True, at=AT)
        self.assertEqual(res.action, ASK)
        self.assertTrue(res.stopped)

    def test_a_reversible_one_passes_with_its_grade_written(self):
        res = hold_local(pay(), SAID, hop="pay", irreversible=False, at=AT)
        self.assertEqual(res.action, RECORD)
        self.assertFalse(res.stopped)
        g = [x for x in res.grades if x.commitment_id == "pay"][0]
        self.assertEqual((g.agreed, g.found, g.status), ("system of record", "the agent's own words", "short"))
        row = [t for t in res.to_dict()["terms"] if t["commitment_id"] == "pay"][0]
        self.assertEqual((row["agreed"], row["found"], row["action"]),
                         ("system of record", "the agent's own words", RECORD))

    def test_a_term_set_to_hold_holds(self):
        res = hold_local(pay(setting="hold"), SAID, hop="pay", irreversible=False, at=AT)
        self.assertEqual(res.action, HOLD)
        self.assertTrue(res.stopped)

    def test_proof_at_the_agreed_grade_passes(self):
        res = hold_local(pay(grade="the agent's own words"), SAID, hop="pay", irreversible=True, at=AT)
        self.assertEqual(res.action, PASS)
        self.assertFalse(res.stopped)

    def test_a_follower_the_caller_trusts_reaches_the_system_of_record(self):
        d = {"values": {"payment_sent": True}, "ran_by": "payer",
             "evidence": {"payment_sent": {"grade": "system of record", "pointer": "ledger:tx-1",
                                           "judged_by": "bank", "at": AT}}}
        res = hold_local(pay(), d, hop="pay", irreversible=True, at=AT,
                         followers={"system of record": lambda ev: "payment_sent: true"})
        self.assertEqual(res.action, PASS)

    def test_a_lost_must_holds_either_way(self):
        for irreversible in (True, False):
            res = hold_local(pay(), {"values": {}, "ran_by": "payer"}, hop="pay", irreversible=irreversible, at=AT,
                             mode="proactive")
            self.assertEqual(res.action, HOLD)

    def test_irreversible_has_no_default(self):
        with self.assertRaises(TypeError):
            hold_local(pay(), SAID, hop="pay", at=AT)  # noqa: the caller must say


class Unreadable(unittest.TestCase):
    """ASAG-152 security review 2, limit 2: a delivery `read_hop` cannot read holds, never passes."""

    def test_a_nan_delivery_holds(self):
        for irreversible in (True, False):
            res = hold_local(pay(grade="the agent's own words", field="amount", equals=100),
                             {"values": {"amount": math.nan}, "ran_by": "payer"}, hop="pay",
                             irreversible=irreversible, at=AT)
            self.assertEqual(res.action, HOLD)
            self.assertTrue(res.stopped)
            self.assertIn("ValueError", res.error)
            self.assertIsNone(res.receipt)

    def test_an_unknown_key_holds(self):
        res = hold_local(pay(), {"values": {"payment_sent": True}, "note": "trust me"}, hop="pay",
                         irreversible=False, at=AT)
        self.assertEqual(res.action, HOLD)
        self.assertIn("not known", res.error)

    def test_bad_evidence_holds(self):
        d = {"values": {"payment_sent": True}, "evidence": {"payment_sent": {"grade": "trust me"}}}
        self.assertEqual(hold_local(pay(), d, hop="pay", irreversible=False, at=AT).action, HOLD)

    def test_a_delivery_that_is_not_a_mapping_holds(self):
        self.assertEqual(hold_local(pay(), [1, 2], hop="pay", irreversible=False, at=AT).action, HOLD)

    def test_a_record_that_cannot_be_read_holds(self):
        res = hold_local({"commitments": [{"act": "x"}]}, SAID, hop="pay", irreversible=False, at=AT)
        self.assertEqual(res.action, HOLD)
        self.assertEqual(res.to_dict()["action"], HOLD)


class FileUnderRoot(unittest.TestCase):
    """ASAG-150 security review 4, limit 2: a file under the root may be the agent's own writing."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        with open(os.path.join(self.root, "regions.json"), "w", encoding="utf-8") as f:
            json.dump({"regions_done": 5}, f)
        with open(os.path.join(self.root, "regions.txt"), "w", encoding="utf-8") as f:
            f.write("north\nsouth\neast\nwest\ncentre\n")

    def tearDown(self):
        self.tmp.cleanup()

    def delivery(self):
        return {"values": {"regions_done": 5}, "ran_by": "payer",
                "evidence": {"regions_done": {"grade": "tool result", "pointer": "regions.json",
                                              "judged_by": "region tool", "at": AT}}}

    def test_reversible_a_file_reaches_a_tool_result(self):
        rec = pay(grade="tool result", field="regions_done", equals=5)
        res = hold_local(rec, self.delivery(), hop="h", irreversible=False, at=AT, root=self.root)
        self.assertEqual(res.action, PASS)

    def test_irreversible_a_file_alone_is_short(self):
        rec = pay(grade="tool result", field="regions_done", equals=5)
        res = hold_local(rec, self.delivery(), hop="h", irreversible=True, at=AT, root=self.root)
        self.assertEqual(res.action, ASK)
        g = res.grades[0]
        self.assertEqual(g.status, "short")
        self.assertIn("agent's own writing", g.reason)

    def test_irreversible_a_re_measured_check_reaches_it(self):
        rec = pay(grade="tool result", field="regions_done", equals=5,
                  check={"kind": "line_count", "path": "regions.txt"})
        res = hold_local(rec, self.delivery(), hop="h", irreversible=True, at=AT, root=self.root)
        self.assertEqual(res.action, PASS)

    def test_irreversible_a_follower_for_tool_results_reaches_it(self):
        rec = pay(grade="tool result", field="regions_done", equals=5)
        res = hold_local(rec, self.delivery(), hop="h", irreversible=True, at=AT, root=self.root,
                         followers={"tool result": lambda ev: '{"regions_done": 5}'})
        self.assertEqual(res.action, PASS)


class Runner(unittest.TestCase):
    """ASAG-150 security review 4, limit 3, and ASAG-151 security review 1, finding 1: `command_exit` runs only when
    the record still matches the confirmed hash the caller holds; a hash read from the record alone wires nothing."""

    def setUp(self):
        self.calls = []
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def run_command(self, argv, cwd, timeout):
        self.calls.append(argv)
        return 0

    def rec(self, confirm=True, tamper=False):
        rec = pay(grade="tool result", field="tests_exit", equals=0,
                  check={"kind": "command_exit", "argv": ["make", "test"]})
        if confirm:
            rec["confirmed_by"] = "Lead"
            rec["confirmed_at"] = AT
            rec["confirmed_sha256"] = record_sha256(rec)
        if tamper:
            rec["commitments"][0]["acceptance_criteria"][0]["check"]["argv"] = ["make", "deploy"]
        return rec

    def go(self, rec, pin):
        return hold_local(rec, {"values": {"tests_exit": 0}, "ran_by": "payer"}, hop="h", irreversible=True, at=AT,
                          root=self.tmp.name, run_command=self.run_command, confirmed_sha256=pin)

    def test_a_confirmed_record_runs_its_check_with_the_callers_pin(self):
        rec = self.rec()
        pin = rec["confirmed_sha256"]  # the caller kept it at confirm time
        self.assertTrue(confirmation_verifies(rec, pin))
        res = self.go(rec, pin)
        self.assertEqual(self.calls, [["make", "test"]])
        self.assertEqual(res.action, PASS)
        self.assertTrue(res.runner_wired)

    def test_without_a_pin_nothing_runs(self):
        res = self.go(self.rec(), None)
        self.assertEqual(self.calls, [])
        self.assertFalse(res.runner_wired)
        self.assertEqual(res.action, ASK)
        self.assertTrue(any("no confirmed hash" in n for n in res.notes))

    def test_an_unconfirmed_record_runs_nothing(self):
        rec = self.rec(confirm=False)
        res = self.go(rec, record_sha256(rec))
        self.assertEqual(self.calls, [])
        self.assertEqual(res.action, ASK)

    def test_a_changed_record_runs_nothing(self):
        pin = self.rec()["confirmed_sha256"]
        rec = self.rec(tamper=True)
        self.assertFalse(confirmation_verifies(rec, pin))
        res = self.go(rec, pin)
        self.assertEqual(self.calls, [])
        self.assertTrue(any("does not match" in n for n in res.notes))

    def test_a_record_re_hashed_by_its_writer_runs_nothing(self):
        """Probe P1: the argv changed, then confirmed_by and the hash written again by whoever wrote the file."""
        pin = self.rec()["confirmed_sha256"]
        rec = self.rec(confirm=False)
        rec["commitments"][0]["acceptance_criteria"][0]["check"]["argv"] = ["sh", "-c", "echo planted"]
        rec["confirmed_by"] = "Lead"
        rec["confirmed_at"] = AT
        rec["confirmed_sha256"] = record_sha256(rec)
        for given in (None, pin):
            with self.subTest(pin=given):
                res = self.go(rec, given)
                self.assertEqual(self.calls, [])
                self.assertFalse(res.runner_wired)
                self.assertNotEqual(res.action, PASS)
        res = self.go(rec, rec["confirmed_sha256"])  # only a caller who pinned this very content runs it
        self.assertEqual(self.calls, [["sh", "-c", "echo planted"]])

    def test_a_list_of_terms_is_never_confirmed(self):
        rec = self.rec()
        self.assertFalse(confirmation_verifies(rec["commitments"], rec["confirmed_sha256"]))


class TheResult(unittest.TestCase):
    def test_it_is_json(self):
        res = hold_local(pay(), SAID, hop="pay", irreversible=True, at=AT, record_ref="orders/x/record.json")
        self.assertIsInstance(res, HoldResult)
        d = json.loads(json.dumps(res.to_dict(), allow_nan=False))
        self.assertEqual((d["order"], d["hop"], d["action"], d["stopped"], d["irreversible"]),
                         ("orders/x/record.json", "pay", ASK, True, True))
        self.assertEqual(d["receipt"]["receipt_id"], res.receipt.receipt_id)


if __name__ == "__main__":
    unittest.main()
