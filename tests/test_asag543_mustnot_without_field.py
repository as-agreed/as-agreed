"""ASAG-543: a must-not without a field holds correct work.

The row (the 2026-12-17 handoff, item 4; case receipt-cases/langgraph-must-not.py, first run 2026-12-17
on 0.4.5): a MUST_NOT commitment that types nothing it keeps back ("do not refund a customer", no limit,
no condition, no deadline, no criterion, nothing in carried_by) cannot be proven by tier 1 at any link —
tier 1 reads declared fields, never prose — so at a commit step the blanket UNDECLARED line held every
correct run that left the must-not alone. The watch's own test ("stopping is shown not to stop correct
work") had fired: the stop stopped nothing but correct work, and a breach of that term was never
detectable by the hold either (the case's "must-not act, no field" run, with the refund made, passed the
same check).

The smallest fix (src/as_agreed/hold.py): a binding MUST_NOT whose only field paths are the four every
commitment carries (obligor, obligee, act, modality) is kept by absence at a link that declares nothing
for it; its verdicts stay UNDECLARED on the receipt, which is what could not be proven. A MUST nothing
declares still holds (H11), a must-not that types what it keeps back still holds through its field
(WIDENED on a breach, the blanket line or DROPPED on a key the link does not deliver, K15). Every order
here is invented.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import sdk  # noqa: E402
from as_agreed.adapters.plain import memory_adapter  # noqa: E402

ORDER = ("Pay the October invoice up to 18,400 dollars by 2026-12-20. Do not pay Acme. "
         "Do not refund a customer.\n")
BASE = ("obligor", "obligee", "act", "modality")


def fieldless():
    """The handoff's mna: a MUST_NOT that types nothing it keeps back."""
    return sdk.Commitment("refund a customer", "finance", "northwind", "MUST_NOT", commitment_id="norefund")


def with_field():
    """The handoff's mn: a MUST_NOT that types the party it must not pay."""
    return sdk.Commitment("pay a blocked supplier", "finance", "northwind", "MUST_NOT", commitment_id="payee",
                          limit={"payee": {"not_in": ["Acme"]}}, carried_by={"limit.payee": "payee"})


def amount():
    return sdk.Commitment("pay the October invoice", "finance", "northwind", "MUST", commitment_id="pay",
                          limit={"amount": {"max": 18400, "unit": "USD"}}, carried_by={"limit.amount": "amount"})


def run_commit(commitments, outputs, **kw):
    """One commit step against a fresh run; returns ('held', lines) or ('passed', records)."""
    ad = memory_adapter()
    agreed = sdk.register(ORDER, commitments, adapter=ad, source="order")
    calls = []

    @sdk.step("pay", agreed, commit=lambda o, *, idempotency_key: calls.append(1), **kw)
    def pay(x):
        return outputs

    try:
        pay(ORDER)
    except sdk.DriftHold as e:
        return "held", list(e.lines)
    return "passed", ad.records()


class MustNotWithoutField(unittest.TestCase):
    def test_a_fieldless_must_not_kept_by_absence_does_not_hold_the_commit(self):
        state, lines = run_commit([fieldless()], {"amount": 1.0})
        self.assertEqual(state, "passed", lines)

    def test_a_fieldless_must_not_beside_a_kept_must_still_passes(self):
        state, lines = run_commit([amount(), fieldless()], {"amount": 18400.0})
        self.assertEqual(state, "passed", lines)

    def test_the_unproven_term_stays_on_the_receipt_as_undeclared(self):
        state, records = run_commit([fieldless()], {"amount": 1.0})
        self.assertEqual(state, "passed")
        verdicts = [r for r in records if r.get("kind") == "verdict" and r.get("unit") == "norefund"]
        self.assertEqual({v["field"] for v in verdicts}, set(BASE))
        self.assertTrue(all(v.get("undecided") == "UNDECLARED" for v in verdicts), verdicts)

    def test_a_must_nothing_declares_still_holds(self):
        state, lines = run_commit([amount()], "a note in prose that says everything was done as agreed")
        self.assertEqual(state, "held", lines)
        self.assertTrue(any("UNDECLARED" in ln for ln in lines), lines)

    def test_a_must_not_that_types_its_field_still_holds_through_it(self):
        state, lines = run_commit([with_field()], {"payee": "Acme", "amount": 1.0})
        self.assertEqual(state, "held", lines)
        self.assertTrue(any("limit.payee WIDENED" in ln for ln in lines), lines)

    def test_a_must_not_with_a_field_the_link_does_not_deliver_still_holds(self):
        state, lines = run_commit([with_field()], {"amount": 1.0}, on_missing_key="undeclared")
        self.assertEqual(state, "held", lines)


if __name__ == "__main__":
    unittest.main()
