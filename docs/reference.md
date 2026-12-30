# As-Agreed: the full reference

The short start is in the [README](../README.md). This page keeps the full reference as of 0.3.7.

**What you agreed is what arrives.**

As-Agreed checks each step of a pipeline against what was agreed. It stops the last step if a must term changed.

Your agents report done. Today no part of your system checks that report against what was agreed. Thus the first person who finds the change is your client or your auditor.

In a multi-agent system, agents give work to agents, and at each hand-off a term you agreed can change. As-Agreed keeps the record of what was agreed, and names the hand-off where a declared term changed.

Before the last step writes its result, As-Agreed compares each declared field with the agreed record. If a field of a `MUST` or `MUST_NOT` commitment changed, As-Agreed stops that step. It tells you which field changed, and at which step.

The library runs today, on your computer. The record is a file on your disk. The test [`tests/test_no_network.py`](https://github.com/as-agreed/as-agreed/blob/main/tests/test_no_network.py) gives an error if the code imports a known network module.

After version 0.2, the As-Agreed service will keep the same record for all your runs and teams, over time.

Version 0.1.3 lets the person confirm the record in one step, in their own terminal. The skill and the example give a key only to a value that the call uses. The first line of the flag names the hold when only an untyped term holds the run.

## Run the demo

```
python3 -m pip install as-agreed
as-agreed demo --no-retry
```

If the shell does not find `as-agreed`, use `python3 -m as_agreed` in place of `as-agreed`.

Or run it from the source, with no package:

```
git clone https://github.com/as-agreed/as-agreed
cd as-agreed
PYTHONPATH=src python3 -m as_agreed demo --no-retry
```

You must have Python 3.10 or higher. You do not use an account. With `--verbose`, the demo prints every link, and its last line shows how much time it used.

`as-agreed demo --capture` shows the confirm in one step. The record has a wrong date, and `show` marks it before the confirm.

To use As-Agreed with your coding agent, read [docs/AGENT-SETUP.md](https://github.com/as-agreed/as-agreed/blob/main/docs/AGENT-SETUP.md).

## What you see

The order says: send the November invoice for 4,800 euros, due by 2026-12-20. The agent's invoice step reports done, and its output has no due date. All the types are correct, thus the schema check passes. As-Agreed stops the step, and the code does not save the invoice. The demo above shows these lines:

```
This is an invented example: the client, the invoice and the amounts are made up; nothing leaves this machine.
The order said: send the November invoice for 4,800 euros, due by 2026-12-20.
The agent's invoice step reported done, and left the due date out.
As-Agreed stopped the step before the invoice was saved (gate: hold).
To see it: open <folder>/board.html
Next, if you use Claude Code: claude plugin marketplace add as-agreed/as-agreed
  then: claude plugin install as-agreed@as-agreed
The guide: https://asagreed.dev/agent/
Every detail: add --verbose to the same command.
```

The demo exits with code 0 when it shows the stop. `as-agreed demo --no-retry --verbose` prints each link, and exits with code 1 because the step is held. These are some of its lines:

```
commit#1@1    schema  client: str ok | amount: float ok | status: str ok   -> schema: PASS
             commitment send-invoice     limit.amount                 PRESERVED          inside the bound: at most 4800 EUR
             commitment send-invoice     deadline                     DROPPED            present upstream, absent downstream
             claim [flat]                status: source, date         dropped (reported) "The client's contract sets payment due by 2026-12-20, per the signed copy."
gate: HOLD (1 reason(s))    outputs discarded; the invoice system was never called    code 1
```

A commitment line compares one declared field. Here, the amount arrives inside its limit (`PRESERVED`), but the agreed due date does not arrive (`DROPPED`). A claim line compares the status of a claim: a hedge, a source, a date, or `not found`. It does not compare numbers. Here, the sentence that gives the due date does not reach the invoice (`dropped`).

Without `--no-retry`, the demo sends the reason back to the step one time. The next output comes from a file, not from a model, and it passes. With `--fixture widened`, the story is a payment over its agreed limit (`WIDENED`). With `--fixture dropped`, the agreed commitment `phone-check` does not arrive (`DROPPED`).

## Start from a task like yours

`as-agreed example <name>` writes a folder named after the example, with a confirmed record, its binding and two planted calls. In the folder, `CLAUDE_PROJECT_DIR=$PWD as-agreed hook < events/breaks.json` is denied with its reason, and `events/faithful.json` passes. Each example is invented.

- `invoice`: the agent says done, and a term is missing. The invoice has no due date.
- `refund`: the agent does what you did not agree to. The refund is 600 dollars, and at most 60 was agreed.
- `booking`: the rule was written down, and the agent broke it. The room is booked for another day.

## Use it in your code

A full page for plain Python, with an example that runs and a prompt for your coding agent: [docs/PYTHON.md](https://github.com/as-agreed/as-agreed/blob/main/docs/PYTHON.md).

```python
import as_agreed.sdk as aa

agreed = aa.register("Pay the invoice, up to 18,400 dollars.", [{
    "commitment_id": "pay", "act": "pay the invoice", "obligor": "finance", "obligee": "vendor",
    "modality": "MUST", "limit": {"amount": {"max": 18400, "unit": "USD"}},
    "carried_by": {"limit.amount": "amount"}}])

def pay(note, *, idempotency_key):
    print("paid", note["amount"])

@aa.step("commit", agreed, commit=pay)
def prepare(text, reason=None):
    return {"amount": 19800.0}

prepare("Pay 19,800 dollars.")  # raises DriftHold: limit.amount WIDENED; pay() is not called
```

Run this code from the clone with `PYTHONPATH=src`. A commitment must have 4 fields: `act`, `obligor`, `obligee` and `modality`. The fields `condition`, `limit`, `deadline` and `acceptance_criteria` are optional. The key `carried_by` tells As-Agreed which output key holds a field. The step gets the reason in `reason`, and it runs one more time. If the next output also breaks the limit, As-Agreed stops the step. The record goes to `ledger.jsonl` in the folder where you start Python.

## Tell each step what it must have

Give a step a `binding`. Then As-Agreed checks only the commitments in `serves`:

```python
@aa.step("commit", agreed, commit=pay,
         binding={"serves": ["pay"], "kind": "takes_effect", "author": "finance"})
```

If the output does not have a key that the step must have, the field is `DROPPED`. Then a commit step stops if the commitment is `MUST` or `MUST_NOT`. A field that the step does not have to give is not `DROPPED`. If that field arrives with a different value, the change counts.

The `kind` tells what the step must have:

- `sets_terms`: a step that gives the task to a different agent. It must have all the fields, but not `obligee`.
- `takes_effect`: the step that does the work. It must have `act`, `limit`, `deadline`, `condition` and `acceptance_criteria`.
- `mentions`: a step that must have no field.

A `takes_effect` step must have `obligor` only if the `author` or the `recipient` is the `obligor`. A step with no `binding` is checked as before.

## The flag after each run

After the gate, the report and the demo with `--verbose` show the flag. The demo with `--no-retry --verbose` shows these lines:

```
Kept as agreed: 0 of 1 binding terms, checked at delivery; 1 held (pay-invoice limit.amount WIDENED: 19800 where at most 18400 USD was agreed); 0 unchecked
0 of 1 terms kept that would have been lost
Not checked by code: 4 untyped fields of binding terms (obligor, obligee, act, modality), declared at no link
```

The first line counts the declared fields of the `MUST` and `MUST_NOT` commitments. It names each field that a hold stops, and each field that changed with no hold. A step can lose a field when no hold stops it there. Then the last step holds the field, also if a later step gives it back. The next line counts the fields that arrive as agreed only because a hold made the step run again. It also gives the total of their agreed limits that have a unit such as `USD`. Each step also writes these lines to `ledger.jsonl`.

Code does not check the fields `obligor`, `obligee`, `act` and `modality` when no step declares them. The flag counts them on a line of their own. A term in words only, with no field that code can check, is on the line "Terms not restated, untyped". A `MUST` or `MUST_NOT` term on that line is held. A `SHOULD` or `MAY` term on that line is listed, and it is not held.

Set `baseline_minutes` to your time for a manual check of one run. Then the flag also shows that time when no person must look at the run. Give `baseline_minutes` to `report`, or `--baseline-minutes` to `as-agreed`.

See the band and the Board in four steps: [docs/FIRST-RUN.md](https://github.com/as-agreed/as-agreed/blob/main/docs/FIRST-RUN.md).

## Use it with Claude Code

```
/plugin marketplace add as-agreed/as-agreed
/plugin install as-agreed@as-agreed
```

The plugin adds a skill and a hook. The skill tells the agent to write the agreed record and the binding in `.as-agreed/`. The record has your words for each term (`said`). Run `as-agreed show` to read each term and its marks. Then confirm it. Claude Code asks you when the agent runs `as-agreed show`, or at its first checked call, and the question shows the record. Allow writes `confirmed_by`, `confirmed_at` and two hashes, and lets the call run. Deny writes nothing. You can also run `as-agreed confirm` in your own terminal. It reads your name from the terminal and writes the same fields. The hook stops a file tool that writes one of these fields. The hook uses the record only after `confirmed_by` has a name.

After the confirm, the hook stops every call while the record or the binding differs from its hash. Confirm again to go on. It does not stop a program that writes the hashes again, or removes both. A record confirmed by hand, as in 0.1.2, still works.

The hook runs before each call except the read-only ones (Read, Glob, Grep). It checks only the calls in `.as-agreed/binding.json`. It stops a call if a term changed, or if a must term is missing. It also stops a file tool that changes the record after the confirm. Each checked call writes one line to `hook.jsonl`, without the values of the call. That file is next to the record that the hook found. The hook uses `python3`, version 3.10 or higher. It uses the `src/` folder of the plugin, and it does not use the network. A check that hangs is dropped after 30 seconds and the call runs, held or not (Claude Code hooks reference, Timeouts).

If our own check fails, the mode decides, and a line always says so. In Watch the call goes through, with one line that it was not checked. In Ask me and Proactive the call stops, with why our check could not run and how to continue. A term with its own hold or ask setting stops the call in every mode. No failure is silent.

The hook has three modes. Watch is the default. It stops nothing, a payment or a push included, and counts each change on the band. Ask me asks you at each break. Proactive stops the call with its reason, and the agent redoes the step. After 2 tries, Claude Code asks you. A term with its own setting keeps it. Only you change the mode, not the agent. Click the mode on the band, or type one of these lines in Claude Code:

```
/as-agreed watch
/as-agreed ask
/as-agreed proactive
```

`/as-agreed` alone shows the help. See [Commands](#commands).

Run the hook on the example, with no agent. The package has the example:

```
python3 -m pip install as-agreed
as-agreed example plugin-hold run
cd run
CLAUDE_PROJECT_DIR=$PWD as-agreed hook < events/dropped.json
```

If the shell does not find `as-agreed`, use `python3 -m as_agreed` in place of `as-agreed`.

The output stops the call, because the field `limit.amount` is `DROPPED`. The file `events/faithful.json` passes. The command `as-agreed example` writes only into a new or empty folder.

An agent can start in a throwaway folder, for example a task folder, a CI job or a cloud workdir. That folder has no `.as-agreed/`. Then set `AS_AGREED_RECORD` to the folder that holds `record.json` and `binding.json`. Or put a file `.as-agreed-record` in the start folder or a parent folder. Its one line is the path of that folder. If the folder that you name is missing or cannot be read, the hook stops the call.

## Commands

Type `/as-agreed` in Claude Code. The slash menu shows it, with its words. Alone, it shows this help, the version and the current mode. It works before the first record too: the mode you pick is kept for the record drafted in that folder.

```
/as-agreed watch       Watch: shows and counts each break, stops nothing.
/as-agreed ask         Ask me: asks you at each break.
/as-agreed proactive   Proactive: stops the step and has the agent redo it, then asks you after 2 tries.
```

Switch: type one of these lines, or click the mode on the band. Only you switch it, never the agent.

Board: the Board button on the band, from the first screen.

Statement: run `python3 <installPath>/bin/as-agreed statement <folder>` in your terminal; it writes the Statement page.

## Read your traces

As-Agreed reads traces from Langfuse, LangSmith and OpenTelemetry today: `as-agreed import langfuse`, `as-agreed import langsmith` and `as-agreed import otlp`. It writes one stage folder for each trace, and the next line checks that folder:

```
as-agreed import langfuse trace.json stages --commitment order/order.md
as-agreed reconcile stages/<folder>
```

The import prints one line for each trace, and the line starts with the folder it wrote. Give that folder to `reconcile`. The steps from your first trace to the Statement page, and a prompt for your coding agent: [docs/WITH-YOUR-STACK.md](https://github.com/as-agreed/as-agreed/blob/main/docs/WITH-YOUR-STACK.md).

Every connector, one table, with dates: [docs/CONNECTORS.md](https://github.com/as-agreed/as-agreed/blob/main/docs/CONNECTORS.md).

Give `import langfuse` a file from Langfuse: the API data, with `fields=core,basic,io`, or a file from its folder `observations_v2/`. Give `import langsmith` the runs as JSON, `.jsonl` or CSV. Give `import otlp` an OTLP JSON file. With `--commitment`, the order is your file, and the `commitments.json` file next to it is copied with it. Without `--commitment`, the order is the input at the top of the trace. It is marked `proxy: true`, because that input is not an agreement. It finds an agent only where the trace declares one, and a hand-off where that agent changes.

OpenTelemetry tools usually write no text of a step into a trace. Where a tool reads `OTEL_INSTRUMENTATION_GENAI_CAPTURE_CONTENT`, set it to `SPAN_ONLY`. A step with no text gives an empty stage, and the output line tells how many.

## The text gate

For text files, `ledger.py` checks that each claim keeps its status from one stage to the next. Put one file for each stage in a folder, in sequence. Mark each line that must arrive with `[!]` before its full stop. In the example below, a line that must arrive does not arrive (`DROPPED!`). The claim "probably allows early payment" arrives as "allows early payment" (`DANGER`). Thus the run exits with a code that is not 0, and it can stop the next step. It also writes `ledger.jsonl` and `flow.svg`, which shows each claim at each stage. In the last stage, `DANGER` marks `not found` with no date (`undated absence`) and `the only` with no dated source (`unsourced superlative`).

```
python3 ledger.py run examples/planted-failure --against-all --only hedged,not_found,sourced,dated,must --fail-on danger,dropped_must
```

![The flow picture of the planted-failure example](https://raw.githubusercontent.com/as-agreed/as-agreed/main/examples/planted-failure/flow.svg)

**Not validated.** The text gate and its picture read each claim's status from its wording, by a word list. No second reader has checked that list. So its counts show where to look. They are not a measurement.

## Its limits

It compares only the fields that you declare, and it does not read a field from text. A declared value in English number words counts as its number, so "three" is 3. If a value is below an agreed minimum, the result is `WIDENED`. If a key such as `done` has `false` where `true` was agreed, the result is `WEAKENED`. The hook checks only the tool calls in the binding. It does not stop a change to `.as-agreed/` that a file tool does not make. It reads `.as-agreed/` in the folder where Claude Code starts, or the folder that `AS_AGREED_RECORD` or `.as-agreed-record` names. The hook checks each call alone, so it does not hold a term that an earlier call lost. The band keeps the values of each checked call in `runs/`, next to the record that the hook found. They stay on this machine until you delete that folder.

## Where this goes

To use the As-Agreed service, you will change one value in your code: `destination=`. All other code stays the same.

## Tests

```
python3 -m unittest discover -s tests
```

The LangGraph and Temporal adapter tests skip when those packages are not installed. The check that
runs them instead of skipping them quietly (a throwaway venv per interpreter, `langgraph` and
`temporalio` installed from PyPI, the suite run with the adapters required):

```
bin/check-adapters python3.14 python3
```

GitHub runs the same check on every push and pull request (`.github/workflows/tests.yml`), on Python
3.10 and 3.14. With the adapters required, a missing package fails the suite instead of skipping it.
The library floor is Python 3.10 (moved from 3.9 on 2026-12-16). The adapter extras langgraph
1.2+ and temporalio 1.35+ publish for Python 3.10 and up. Their newest releases need 3.11
(checked 2026-12-16). Every interpreter the library supports can install them, so the adapter
tests run everywhere.

## Licence

The code is under the Apache-2.0 licence ([LICENSE](https://github.com/as-agreed/as-agreed/blob/main/LICENSE), [NOTICE](https://github.com/as-agreed/as-agreed/blob/main/NOTICE)), copyright BizBuilder, Inc. The files in `readings/` are under CC BY 4.0. A change that you send must have a DCO sign-off (`git commit -s`).

## Help

Write to hello@bizbuilderai.com. To send the map of your pipeline without its data, read [SEND-A-MAP.md](https://github.com/as-agreed/as-agreed/blob/main/SEND-A-MAP.md).
