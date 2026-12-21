"""ASAG-510: the step body may run twice before a hold, and the two side faults of the row.

The row (rows-inbox 168, from ASAG-387's Check session, case receipt-cases/body-runs-twice.py): on 0.4.5
- when a must term changes at a commit step, the library runs the step body a second time before it holds,
  so an effect left inside the body (a payment, an e-mail) happens twice — in plain Python and in LangGraph;
- a marked step with no `commit=` lets a changed value through and prints nothing;
- a correct "$18,400" is held as "not a number".

What this slice fixes (the card's smallest fix, plus the two side faults):
1. both guides and their agent prompts warn: move every effect into `commit=`; the step body may run twice;
2. a marked step with no `commit=` that carries a changed must value prints a warning that says so;
3. "$18,400" reads as 18400 against a money bound (leading currency symbol, thousands separators).

The retry itself (the body running again with the reason) is the library's design: the retry gives the
step a chance to correct itself, and the hold stops the commit. The fix is that nobody can miss that an
effect left inside the body runs on every attempt. Every order here is invented.
"""
import contextlib
import io
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import sdk  # noqa: E402
from as_agreed.adapters.plain import memory_adapter  # noqa: E402


def terms():
    return [sdk.Commitment("pay the invoice", "finance", "vendor", "MUST", commitment_id="pay",
                           limit={"amount": {"max": 18400, "unit": "USD"}},
                           carried_by={"limit.amount": "amount"})]


def stderr_of(call):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        call()
    return err.getvalue()


WARNING = "the step body may run twice"
MOVE = "move every effect into"


class GuidesNameTheDoubleRun(unittest.TestCase):
    """The card's output 1: both guides and their agent prompts carry the warning line."""

    def test_python_guide_and_prompt_warn(self):
        text = (ROOT / "docs" / "PYTHON.md").read_text(encoding="utf-8")
        self.assertIn(MOVE, text)
        self.assertIn(WARNING, text)
        # the prompt the page hands to an agent carries it too (the fenced block after "The prompt for your agent")
        prompt = text.split("The prompt for your agent", 1)[1]
        self.assertIn("`commit=`", prompt)
        self.assertRegex(prompt, re.escape("the step body may run twice"))

    def test_langgraph_guide_and_prompt_warn(self):
        text = (ROOT / "docs" / "LANGGRAPH.md").read_text(encoding="utf-8")
        self.assertIn(MOVE, text)
        self.assertIn(WARNING, text)
        prompt = text.split("The prompt for your agent", 1)[1]
        self.assertIn("`commit=`", prompt)
        self.assertRegex(prompt, re.escape("the step body may run twice"))


class MarkedStepWithoutCommitWarns(unittest.TestCase):
    """The card's side fault 1: a marked step with no `commit=` that carries a changed must value
    lets it through; before this slice it printed nothing. It still lets it through (a middle step
    only records a loss, by design), but it now says so on stderr, naming the effect rule."""

    def test_changed_must_value_prints_the_warning(self):
        log = []
        ag = sdk.register("Pay up to 18,400.", terms(), adapter=memory_adapter())
        @sdk.step("pay", agreed=ag)
        def own(q):
            log.append(f"PAID {q}")
            return {"amount": q}
        err = stderr_of(lambda: own(19800.0))
        self.assertEqual(log, ["PAID 19800.0"])  # the step still runs and the value still passes: only recorded
        self.assertRegex(err, re.escape("commit="))
        self.assertRegex(err, re.escape("the step body may run twice"))
        self.assertIn("pay", err)

    def test_kept_value_prints_no_warning(self):
        ag = sdk.register("Pay up to 18,400.", terms(), adapter=memory_adapter())
        @sdk.step("pay", agreed=ag)
        def own(q):
            return {"amount": q}
        err = stderr_of(lambda: own(18400.0))
        self.assertNotIn("commit=", err)

    def test_unchanged_step_without_must_terms_prints_no_warning(self):
        ag = sdk.register("Say the invoice number.", [sdk.Commitment(
            "say the invoice number", "finance", "vendor", "SHOULD", commitment_id="say",
            carried_by={"act": "invoice"})], adapter=memory_adapter())
        @sdk.step("say", agreed=ag)
        def own():
            return {"invoice": "INV-9"}
        err = stderr_of(own)
        self.assertNotIn("commit=", err)


class TextMoneyReads(unittest.TestCase):
    """The card's side fault 2: a correct "$18,400" is held as "not a number". A money bound names its
    unit, so a delivered value that spells the amount in the agreed currency's usual shapes reads as its
    number. The library reads it for the check; it does not rewrite what the body returned, so the commit
    callable still receives the text the body produced."""

    def _committed(self, text):
        log = []
        ag = sdk.register("Pay up to 18,400.", terms(), adapter=memory_adapter())
        @sdk.step("pay", agreed=ag, commit=lambda o, *, idempotency_key: log.append(o["amount"]))
        def pay(q):
            return {"amount": q}
        pay(text)  # no DriftHold: the value reads as inside the bound
        return log

    def test_money_text_against_a_money_bound(self):
        for text in ("$18,400", "$ 18,400", "18 400 USD", "USD 18,400.00", "18,400 USD"):
            with self.subTest(text=text):
                self.assertEqual(self._committed(text), [text])

    def test_plain_number_shapes_the_base_already_reads(self):
        # a thousands separator needs no money fix: number() reads "18,400" and "18'400" with or without a unit
        for text in ("18,400", "18'400"):
            with self.subTest(text=text):
                self.assertEqual(self._committed(text), [text])

    def test_a_different_currency_is_never_converted(self):
        # "EUR 18,400" against a USD bound is still refused, never read as 18400 by a rate nobody agreed
        ag = sdk.register("Pay up to 18,400.", terms(), adapter=memory_adapter())
        verdicts = sdk.check({"amount": "EUR 18,400"}, ag, link="pay#1@1")
        v = next(v for v in verdicts if v.field == "limit.amount")
        self.assertIn("is not a number", v.reason)

    def test_a_changed_text_money_amount_still_holds(self):
        # reading money text does not open the bound: "$19,800" against 18,400 widens and holds
        ag = sdk.register("Pay up to 18,400.", terms(), adapter=memory_adapter())
        c = []
        @sdk.step("pay", agreed=ag, commit=lambda o, *, idempotency_key: c.append(o["amount"]))
        def pay(q):
            return {"amount": q}
        with self.assertRaises(sdk.DriftHold) as held:
            pay("$19,800")
        self.assertEqual(c, [])
        self.assertIn("WIDENED", held.exception.args[0])

    def test_record_bound_still_refuses_words(self):
        # the registration path is unchanged: a bound in prose words is still not a number
        with self.assertRaises(ValueError):
            sdk.Commitment("pay", "finance", "vendor", "MUST", commitment_id="pay",
                            limit={"amount": {"max": "eighteen thousand", "unit": "USD"}},
                            carried_by={"limit.amount": "amount"})


if __name__ == "__main__":
    unittest.main()
