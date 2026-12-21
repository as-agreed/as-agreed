# As-Agreed with plain Python

As-Agreed checks each step of a Python pipeline against what was agreed. At the step that takes effect, a must term that changed stops the step before its effect. In plain Python the hold arrives as an exception your code catches.

Move every effect into `commit=`; the step body may run twice. When a must term changed, the library gives the body one retry with the reason before it holds, so an effect left inside the body (a payment, an e-mail) would run on every attempt.

You need As-Agreed 0.4.4 or later:

```text
python3 -m pip install "as-agreed>=0.4.4"
```

## An example you can run

The order: pay the October invoice, up to 18,400 dollars. The pipeline runs twice: once with a quote of 18,400 dollars, once with 19,800.

```python
from as_agreed import sdk
from as_agreed.errors import DriftHold

ORDER = "Pay the October invoice from Northwind Freight, up to 18,400 dollars."
TERMS = [sdk.Commitment("pay the October invoice", "finance", "northwind-freight", "MUST",
                        commitment_id="pay",
                        limit={"amount": {"max": 18400, "unit": "USD"}},
                        carried_by={"limit.amount": "amount"})]

agreed = sdk.register(ORDER, TERMS)
paid = []


def pay(outputs, *, idempotency_key):  # the effect: here, a list instead of a payment system
    paid.append(outputs["amount"])


@sdk.step("pay", agreed=agreed, commit=pay, schema={"amount": float})
def prepare(quote):
    return {"amount": quote}


for quote in (18400.0, 19800.0):
    try:
        prepare(quote)
    except DriftHold as hold:
        print(hold.lines[0])  # the term, what was agreed, what arrived
print(paid)                   # the payments that ran
```

It prints:

```text
DANGER commitment pay limit.amount WIDENED (tier 1) at pay#2@2 against 3c64169831a5 v1: 19800 where at most 18400 USD was agreed; finance to northwind-freight, MUST: pay the October invoice
[18400.0]
```

The first payment ran. The second was held: `pay` was not called, and the exception carries the reason.

## What each part does

- `sdk.register(ORDER, TERMS)` writes the record of what was agreed for this run, once, to `ledger.jsonl` beside your code.
- `@sdk.step("prepare", agreed=agreed)` without `commit=` marks a middle step. Its outputs are checked too, and a loss there is written down, not held. A carried key its outputs leave out is read as lost by default. Pass `on_missing_key="undeclared"` to read it as not addressed there.
- `@sdk.step("pay", commit=pay, schema={"amount": float})` marks the step that takes effect. Code compares its output with the terms. When a must term changed, `pay` is not called and a `DriftHold` is raised with the reason.
- The step body may run twice: when a must term changed, the library runs the body again once, with the reason, before it holds. Keep the body to preparing values, and move every effect into `commit=`; the commit runs only when the terms hold. A step marked without `commit=` records a loss instead of holding it.
- The commit callable receives `idempotency_key=`, so a retry cannot pay twice by silence.
- To go on past a hold, catch `DriftHold` and route: a person, a queue, a retry.

## Check your install

```text
as-agreed conformance plain
```

On 0.4.4 it prints `78 of 82 pass, 4 skipped (named above), 0 failed`. The skipped checks name Temporal or LangGraph, not plain Python.

## Its limits

- You need Python 3.10 or later. From 0.4.5 the package asks for it (before: 3.9), so upgrade Python before you update.
- It checks only the fields you declare in the terms, under `carried_by`. It does not read a value from prose.
- The record is a file on your disk. You use no account, and nothing leaves your machine. The test `tests/test_no_network.py` fails the build if the code imports a known network module.
- The commit callable is a plain function. An async one is refused.
- One process, one run: the record of a run is written by the run. For traces you already have from LangSmith, Langfuse or OTLP, see [WITH-YOUR-STACK.md](WITH-YOUR-STACK.md). For LangGraph and Temporal, see [LANGGRAPH.md](LANGGRAPH.md) and [TEMPORAL.md](TEMPORAL.md).

## The prompt for your agent

Copy this into Claude Code, Cursor or Codex, in your project folder. Write what was agreed where it says so.

```text
Add As-Agreed to my Python code, and show me one hold.
As-Agreed is an open library. It checks each step of my code against what was agreed,
and stops the step that takes effect when a must term changed. It runs on this machine and sends nothing.
Do these steps in this sequence. Do not skip a step.

WHAT WAS AGREED:
<the task as it was given, in its own words: limits, dates, recipients, must-nots>

MY CODE:
<the file or folder that does the work>

1. Install. Run `python3 -m pip install "as-agreed>=0.4.4"`, then `as-agreed --version`.
   Tell me the version.

2. Break WHAT WAS AGREED into terms.
- A term is one value that must hold: an amount, a date, a count, a recipient.
- Show me the terms, numbered, each in my words. If a term has no clear value, ask me.
  Do not add a value. Do not add a term I did not write.

3. Find where each value lives in my code.
- For each term, find the output key of the step that carries its value, for example `amount`.
- If no key carries a term, tell me. That term cannot be checked by code; I judge it myself.

4. Add the check with the smallest change. Follow the form of this page, "An example you can run".
- Register the terms once, with `from as_agreed import sdk` and `sdk.register(<my words>, <terms>)`.
- Mark the step that takes effect with `@sdk.step(..., commit=<the call that does the work>)`.
- Move every effect into `commit=`; the step body may run twice. The body only prepares values.
- Map each value to its key in `carried_by`, as in step 3.
- Change nothing else. Keep my names, my flow and my tests.

5. Show me the diff, and the terms as code. Wait for my yes.

6. Show me one hold, with no effect.
- If the commit call reaches a system outside this machine, use a copy of that call, or my test input.
  Ask me which. Do not call the real one for this show-me.
- Run the step twice: once with values that keep the terms, once with a value that breaks one must term.
- Tell me, in plain words: the kept run, and for the break: the term, the value agreed,
  the value that arrived, and that the commit call did not run.

7. Tell me where the record is written (`ledger.jsonl`), and read me its last line.

Do not change my pipeline beyond the check. Do not send anything anywhere.
```
