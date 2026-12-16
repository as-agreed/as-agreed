# As-Agreed with plain Python

As-Agreed checks each step of a Python pipeline against what was agreed. At the step that takes effect, a must term that changed stops the step before its effect. In plain Python the hold arrives as an exception your code catches.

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
- The commit callable receives `idempotency_key=`, so a retry cannot pay twice by silence.
- To go on past a hold, catch `DriftHold` and route: a person, a queue, a retry.

## Check your install

```text
as-agreed conformance plain
```

On 0.4.4 it prints `78 of 82 pass, 4 skipped (named above), 0 failed`. The skipped checks name Temporal or LangGraph, not plain Python.

## Its limits

- It checks only the fields you declare in the terms, under `carried_by`. It does not read a value from prose.
- The record is a file on your disk. You use no account, and nothing leaves your machine. The test `tests/test_no_network.py` fails the build if the code imports a known network module.
- The commit callable is a plain function. An async one is refused.
- One process, one run: the record of a run is written by the run. For traces you already have from LangSmith, Langfuse or OTLP, see [WITH-YOUR-STACK.md](WITH-YOUR-STACK.md). For LangGraph and Temporal, see [LANGGRAPH.md](LANGGRAPH.md) and [TEMPORAL.md](TEMPORAL.md).
