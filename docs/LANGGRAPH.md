# As-Agreed with LangGraph

As-Agreed checks each step of a LangGraph run against what was agreed. At the node that takes effect, a must term that changed stops the step before its effect. The graph goes to the node you name instead.

You need As-Agreed 0.4.3 or later, with LangGraph:

```text
python3 -m pip install "as-agreed[langgraph]>=0.4.3"
```

## An example you can run

The order: pay the October invoice, up to 18,400 dollars. The graph runs twice: once with a quote of 18,400 dollars, once with 19,800.

```python
from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from as_agreed.adapters.langgraph import LangGraphAdapter, merge

ORDER = "Pay the October invoice from Northwind Freight, up to 18,400 dollars."
TERMS = [{"commitment_id": "pay", "act": "pay the October invoice", "obligor": "finance",
          "obligee": "northwind-freight", "modality": "MUST",
          "limit": {"amount": {"max": 18400, "unit": "USD"}},
          "carried_by": {"limit.amount": "amount"}}]


class State(TypedDict, total=False):
    quote: float
    invoice: str
    amount: float
    reviewed: bool
    as_agreed: Annotated[dict, merge]  # the one key where As-Agreed keeps its records


lg = LangGraphAdapter()
paid = []


def start(state):  # the entry node registers what was agreed for this run
    return lg.register(state, ORDER, TERMS)


@lg.step("read")
def read(state):  # a middle node returns only the keys it changes
    return {"invoice": "Northwind Freight, October"}


def pay(outputs, *, idempotency_key):  # the effect: here, a list instead of a payment system
    paid.append(outputs["amount"])


@lg.step("pay", commit=pay, schema={"amount": float}, hold_to="review")
def prepare(state):
    return {"amount": state["quote"]}


def review(state):  # where a held step goes: a person, a queue, a retry
    return {"reviewed": True}


b = StateGraph(State)
for name, fn in (("start", start), ("read", read), ("pay", prepare), ("review", review)):
    b.add_node(name, fn)
b.add_edge(START, "start")
b.add_edge("start", "read")
b.add_edge("read", "pay")
b.add_edge("review", END)
graph = lg.attach(b.compile(checkpointer=InMemorySaver()))

ok = graph.invoke({"quote": 18400.0}, {"configurable": {"thread_id": "october-1"}})
bad = graph.invoke({"quote": 19800.0}, {"configurable": {"thread_id": "october-2"}})
print(paid)                          # [18400.0]: the second payment never ran
print(bad["as_agreed"]["held"])      # True
print(bad["as_agreed"]["reason"][0])  # the term, what was agreed, what arrived
```

It prints:

```text
[18400.0]
True
DANGER commitment pay limit.amount WIDENED (tier 1) at pay#1@2 against 3c64169831a5 v1.1: 19800 where at most 18400 USD was agreed; finance to northwind-freight, MUST: pay the October invoice
```

The first payment ran. The second one was held: `pay` was not called, and the graph went to `review`.

## What each part does

- `as_agreed: Annotated[dict, merge]` is the one state key where As-Agreed keeps the run's records. Your checkpointer keeps them with the rest of the state.
- `lg.register(state, ORDER, TERMS)` in the entry node records what was agreed for this run.
- `@lg.step("read")` marks a middle node. A node returns only the keys it changes. A carried key it leaves out is not addressed there, and it is not read as lost (0.4.3).
- `@lg.step("pay", commit=pay, hold_to="review")` marks the node that takes effect. Code compares its output with the terms. When a must term changed, `pay` is not called, `held` is `True` under `as_agreed`, and the graph goes to `review`.
- `lg.attach(...)` checks the compiled graph once. The state must have the `as_agreed` key. The commit node must have no fixed outgoing edge, so that a hold can route.

## Check your install

```text
as-agreed conformance langgraph
```

On 0.4.3 it prints `81 of 82 pass, 1 skipped (named above), 0 failed`. The skipped check is for Temporal only.

## Its limits

- It checks only the fields that you declare in the terms, under `carried_by`. It does not read a value from prose.
- A middle node is not checked for a carried key it leaves out. To read a missing key as lost there, pass `on_missing_key="dropped"` to `@lg.step`.
- Decorate a node function. A prebuilt `Runnable` is refused.
- The commit callable is a plain function. An async one is refused.

For traces you already have from LangSmith or Langfuse, see `WITH-YOUR-STACK.md`.
