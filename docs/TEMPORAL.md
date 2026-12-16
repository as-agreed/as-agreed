# As-Agreed with Temporal

As-Agreed checks each activity of a Temporal workflow against what was agreed. At the activity that takes effect, a must term that changed stops it before its effect. The outcome says held, and `raise_if_held` turns that into Temporal's own `ApplicationError`. Your worker retries, or the workflow handles it.

You need As-Agreed 0.4.4 or later, with Temporal:

```text
python3 -m pip install "as-agreed[temporal]>=0.4.4"
```

## An example you can run

The order: pay the October invoice, up to 18,400 dollars, only if it matches purchase order 4471. The activity runs twice: once with a quote of 18,400 dollars, once with 19,800. It runs inside `temporalio.testing.ActivityEnvironment`, so you need no Temporal server.

```python
from as_agreed import sdk
from as_agreed.adapters.temporal import TemporalAdapter, raise_if_held

ORDER = ("Pay the October invoice from Northwind Freight, up to 18,400 dollars, "
         "only if it matches purchase order 4471.")
TERMS = [sdk.Commitment("pay the October invoice", "finance", "northwind-freight", "MUST",
                        commitment_id="pay",
                        condition={"po": "4471"},
                        limit={"amount": {"max": 18400, "unit": "USD"}},
                        carried_by={"condition.po": "po", "limit.amount": "amount"})]

ta = TemporalAdapter()
paid = []


def pay(outputs, *, idempotency_key):  # the effect: here, a list instead of a payment system
    paid.append(outputs["amount"])


def make_commit(amount):
    @ta.step("commit", commit=pay, schema={"amount": float, "po": str, "approved": bool})
    def commit(note):  # the activity that takes effect
        return {"amount": amount, "po": "4471", "approved": True}
    return commit


from temporalio.testing import ActivityEnvironment

for label, amount in (("kept", 18400.0), ("changed", 19800.0)):
    reg = ActivityEnvironment().run(lambda: ta.register(ORDER, TERMS, run=[]))
    out = ActivityEnvironment().run(make_commit(amount), "note", reg["records"])
    print(label, "passed=", out.passed, "code=", out.code, "pay_calls=", len(paid))
    try:
        raise_if_held(out)  # on the changed run this raises ApplicationError
    except Exception as e:
        print(label, "raised", type(e).__name__)
```

It prints:

```text
kept passed= True code= 0 pay_calls= 1
changed passed= False code= 1 pay_calls= 1
changed raised ApplicationError
```

The kept run called `pay`. The changed run did not: `passed` is `False`, the code is 1. `raise_if_held` raised, so the activity fails the way Temporal expects. Your retry policy or the workflow takes over.

## What each part does

- `ta.register(ORDER, TERMS, run=[])` records what was agreed for this run. Run it through `ActivityEnvironment` as here, so the adapter sees the activity's context.
- `@ta.step("commit", commit=pay, schema=...)` marks the activity that takes effect. Code compares its output with the terms. When a must term changed, `pay` is not called and the outcome carries the hold.
- `raise_if_held(out)` turns a held outcome into `temporalio.worker.ApplicationError`. Without it, the outcome object reaches your workflow and you decide.
- The commit callable receives `idempotency_key=`, so a retry cannot pay twice by silence.

## Check your install

The example above is the check: it runs with no server. The Temporal adapter's own suite runs from the repository's `tests/test_adapter_temporal.py` on a Temporal test server.

## Its limits

- The example runs an activity, not a whole workflow on a worker. A workflow on a worker needs the Temporal test server, which is a download.
- It checks only the fields you declare in the terms, under `carried_by`. It does not read a value from prose.
- The commit callable is a plain function. An async one is refused; wrap the await in a plain function.
- The record is a file on your disk. You use no account, and nothing leaves your machine.

For traces you already have from LangSmith, Langfuse or OTLP, see [WITH-YOUR-STACK.md](WITH-YOUR-STACK.md). For LangGraph and plain Python, see [LANGGRAPH.md](LANGGRAPH.md) and [PYTHON.md](PYTHON.md).
