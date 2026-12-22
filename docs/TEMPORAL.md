# As-Agreed with Temporal

As-Agreed checks each activity of a Temporal workflow against what was agreed. At the activity that takes effect, a must term that changed stops it before its effect. The outcome says held, and `raise_if_held` turns that into a non-retryable `ApplicationError`; the workflow handles it (Temporal's retry policy does not run the activity again).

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

The kept run called `pay`. The changed run did not: `passed` is `False`, the code is 1. `raise_if_held` raised, so the activity fails the way Temporal expects: the error is non-retryable, and the workflow handles it. The adapter's own retries, when you ask for them, come before that, inside the activity.

## What each part does

- `ta.register(ORDER, TERMS, run=[])` records what was agreed for this run. Run it through `ActivityEnvironment` as here, so the adapter sees the activity's context.
- `@ta.step("commit", commit=pay, schema=...)` marks the activity that takes effect. Code compares its output with the terms. When a must term changed, `pay` is not called and the outcome carries the hold.
- `raise_if_held(out)` turns a held outcome into `temporalio.exceptions.ApplicationError`, non-retryable: your retry policy never re-runs the activity on a hold. Without it, the outcome object reaches your workflow and you decide.
- The commit callable receives `idempotency_key=`, so a retry cannot pay twice by silence. After a worker dies, the commit may be called again with the same `idempotency_key`; your payment system must honour it: treat a repeated key as already done, not as a second payment.

## Check your install

The example above is the check: it runs with no server. The Temporal adapter's own suite runs from the repository's `tests/test_adapter_temporal.py` on a Temporal test server.

## Its limits

- You need Python 3.10 or later. From 0.4.5 the package asks for it (before: 3.9), so upgrade Python before you update.
- The example runs an activity, not a whole workflow on a worker. A workflow on a worker needs the Temporal test server, which is a download.
- It checks only the fields you declare in the terms, under `carried_by`. It does not read a value from prose.
- The commit callable is a plain function. An async one is refused; wrap the await in a plain function.
- The record is a file on your disk. You use no account, and nothing leaves your machine.

For traces you already have from LangSmith, Langfuse or OTLP, see [WITH-YOUR-STACK.md](WITH-YOUR-STACK.md). For LangGraph and plain Python, see [LANGGRAPH.md](LANGGRAPH.md) and [PYTHON.md](PYTHON.md).

## The prompt for your agent

Copy this into Claude Code, Cursor or Codex, in your project folder. Write what was agreed where it says so.

```text
Add As-Agreed to my Temporal activity, and show me one hold.
As-Agreed is an open library. Its adapter checks the output of my activity against what was agreed.
When a must term changed, the commit does not run, and the hold raises before the effect.
It runs on this machine and sends nothing.
Do these steps in this sequence. Do not skip a step.

WHAT WAS AGREED:
<the task as it was given, in its own words: limits, dates, recipients, must-nots>

MY WORKFLOW:
<the file that defines my activity>

1. Install. Run `python3 -m pip install "as-agreed[temporal]"`, then `as-agreed --version`.
   Tell me the version.

2. Break WHAT WAS AGREED into terms.
- A term is one value that must hold: an amount, a date, a count, a recipient.
- Show me the terms, numbered, each in my words. If a term has no clear value, ask me.
  Do not add a value. Do not add a term I did not write.

3. Find where each value lives in my activity.
- For each term, find the output key that carries its value, for example `amount`.
- If no key carries a term, tell me. That term cannot be checked by code; I judge it myself.

4. Add the check with the smallest change, in the form of this page, "An example you can run".
- Register the terms once, mark the step that takes effect with `commit=<the call that does the work>`,
  and give the step a `schema` for its output keys.
- Change nothing else. Keep my workflow, my worker and my task queue.

5. Show me the diff, and the terms as code. Wait for my yes.

6. Show me one hold, with no effect, inside `temporalio.testing.ActivityEnvironment`
   (it needs no Temporal server).
- If the commit call reaches a system outside this machine, use a copy of that call, or my test input.
  Ask me which. Do not call the real one for this show-me.
- Run the activity twice: once with values that keep the terms, once with a value that breaks one must term.
- Tell me, in plain words: the kept run, and for the break: the term, the value agreed,
  the value that arrived, and that the commit call did not run.

Do not change my workflow beyond the check. Do not send anything anywhere.
```
