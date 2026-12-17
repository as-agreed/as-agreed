# As-Agreed with your stack

You already trace your agents in Langfuse or LangSmith, or you score them in Braintrust. Keep all of it. This page adds one check that those tools do not make. Did each agreed term arrive at the step that acted on it? A term is, for example, a limit of 240 euros, a date or a recipient.

Start with the traces you already have. You change nothing in your pipeline, your tracing or your evals. The check runs on your machine. In version 0.3.9, [`tests/test_no_network.py`](https://github.com/as-agreed/as-agreed/blob/main/tests/test_no_network.py) fails if the code imports a known network module.

## Works with what you run

Your stack stays. As-Agreed adds one check it does not make: did each agreed term arrive? Every row was tested on the published version; [CONNECTORS.md](CONNECTORS.md) holds the table with dates.

| You run | As-Agreed there | Page |
| --- | --- | --- |
| Claude Code | As the plugin. The band counts each break, and the Board shows every term. | [AGENT-SETUP.md](AGENT-SETUP.md) |
| Python | A decorator on each step. A changed must term stops the step before its effect. | [PYTHON.md](PYTHON.md) |
| LangGraph | An adapter in your graph. A held step routes to the node you name. | [LANGGRAPH.md](LANGGRAPH.md) |
| Temporal | An adapter in your activity. A hold raises before the effect. | [TEMPORAL.md](TEMPORAL.md) |
| Langfuse | Export one trace. The check names the step where a term changed. | this page |
| LangSmith | Export your runs. The same check, on every step. | this page |
| OpenTelemetry | Your OTLP file. The same check, on every step. | this page |

LangChain agent middleware, CrewAI and the OpenAI Agents SDK have no adapter yet.

## Where As-Agreed sits

| You run | What it checks against | As-Agreed beside it |
| --- | --- | --- |
| Langfuse, LangSmith | what each step did, as a trace | reads the trace after the run, and names the step where an agreed term changed |
| Braintrust and other evals | a score, a reference or a policy | checks each agreed term against the record of what was agreed. Keep both. |
| LangGraph, Temporal | the flow of your graph or workflow | an adapter inside the run stops the step before its effect |

## 1. Check traces you already have

You need Python 3.10 or later. From 0.4.5 the package asks for it (before: 3.9), so upgrade Python before you update.

```text
python3 -m pip install as-agreed
```

**Write down what was agreed.** Make a folder `order/` with two files:

- `order.md`: the task as it was given, in its own words.
- `commitments.json`: one entry for each term that must hold. For example:

```json
[{
  "commitment_id": "refund-5512",
  "act": "refund order 5512 to the original card",
  "obligor": "refund-desk",
  "obligee": "customer",
  "modality": "MUST",
  "limit": {"amount": {"max": 240, "unit": "EUR"}},
  "carried_by": {"limit.amount": "amount"}
}]
```

`carried_by` names the key in your trace that holds the value, here `amount`. You do not want to write this file by hand? Give the prompt below to your coding agent. It writes the file from your words and asks you before it runs anything.

**Export one trace.**

- Langfuse: the API data of the trace's observations, with `fields=core,basic,io`, or a file from the export folder `observations_v2/`.
- LangSmith: the runs as JSON, `.jsonl` or CSV.
- Another tool that writes OpenTelemetry: an OTLP JSON file. Set `OTEL_INSTRUMENTATION_GENAI_CAPTURE_CONTENT` to `SPAN_ONLY` where your tool reads it, or the steps carry no text.

**Import it, then check it.**

```text
as-agreed import langfuse trace.json stages --commitment order/order.md
as-agreed reconcile stages/<folder>
```

For LangSmith, write `import langsmith`; for OpenTelemetry, `import otlp`. The import prints one line for each trace. The line starts with the folder it wrote. Give that folder to `reconcile`.

## 2. Read the result

Read two lines at the end of the output.

```text
gate: HOLD (1 reasons)
Kept as agreed: 0 of 1 binding terms, checked at delivery; 1 held (refund-5512 limit.amount WIDENED: 260 where at most 240 EUR was agreed); 0 unchecked
```

- `gate:` is `HOLD` when a term that must hold did not arrive as agreed. The exit code is then 1, so a CI step can fail on it.
- `Kept as agreed:` counts the terms. It names each changed term, with the value agreed and the value that arrived.
- `drift first seen:` names the first step where the term went missing or changed.

On LangSmith, a HOLD that says a condition `was removed` at a step has two causes. The step dropped the term, or the step's outputs do not carry its key. Open that step's outputs. If the key is missing, add it to the step's outputs and run the check again.

**What the check reads (from 0.4.6).** For a tool step, the check reads what the tool was **asked** (its arguments, kept beside the step as a `.asked.json`) next to what it **returned**. An ask that breaks the agreed record holds the run whatever the answer said — a tool asked 9,900 under a limit of 240 does not pass by answering "ok". An ask that fits, with an answer that is silent, reads "asked as agreed; the effect is not proven" — never a pass on silence. A value the ask carries that code cannot read (a nested or renamed key, "9,900" as text, cents against euros) is named in the output, never guessed. A call the tool refused is an attempt, not an effect: it is named, not held. In the Claude Code plugin, a call through a tool no step lists is named on the Statement, the report and the Board, and the pages never say everything arrived while one ran; `Read`, `Glob` and `Grep` are counted apart, so a clean run reads as before.

**Who wrote the evidence (from 0.4.6).** When a term's proof is a file that records a check — a verification log — the check reads who wrote it. A log written inside the run by the session whose work it verifies reads "not proven": it is not independent evidence (`verification_not_evidenced`). A log that exists but is empty or says nothing reads "not proven", not "lost". A log that positively says the check did not happen still reads "lost". A count whose only evidence is the agent's own mark of its own conclusion — `"qualified": true` written by the agent that owes the term — reads "not proven" (`filed_without_independent_verification`). These two label texts were suggested by Aleksei Khvostov ([alekseikhvostov.com/research/semantic-conformance](https://alekseikhvostov.com/research/semantic-conformance)); both live in one place in the code (`as_agreed/outcome.py`) and can be renamed there.

The lines above come from the test trace `tests/fixtures/langfuse/handoff.api.json`. A LangSmith test trace gives the same kind of result: 230 euros, where at most 200 were agreed.

## 3. Give the result to the person who owns it

```text
as-agreed statement stages/<folder> --reversible
```

This writes `as-agreed/statement.html` in that folder. It is one page, and it needs no account. It shows each agreed term and where it ended up. Use `--irreversible` when the effect of the last step cannot be undone, such as a payment.

## 4. Then stop it before it happens

A trace shows a change after the run. To stop the step before its effect, put As-Agreed inside the run. Use the adapter for plain Python, for LangGraph (`pip install "as-agreed[langgraph]"`) or for Temporal (`pip install "as-agreed[temporal]"`). Or use the plugin for Claude Code. See [docs/reference.md](https://github.com/as-agreed/as-agreed/blob/main/docs/reference.md). For LangGraph, a graph you can run is in [docs/LANGGRAPH.md](https://github.com/as-agreed/as-agreed/blob/main/docs/LANGGRAPH.md).

## Its limits

- It checks only the fields that you declare in `commitments.json`. It does not read a value from prose.
- Without `--commitment`, it uses the input at the top of the trace as the order. It marks that order `proxy: true`, because that input is not an agreement. If no `commitments.json` exists, nothing is compared, and the output says so.
- It finds an agent only where the trace declares one.
- LangSmith: every step's outputs must carry the key named in `carried_by`. A step without that key reads as the term removed, so the check holds there.
- Braintrust: no importer. If your pipeline also writes OTLP JSON, `import otlp` reads it. We have tested no vendor's OTLP export.
- LangChain agent middleware, CrewAI, OpenAI Agents SDK: no adapter yet.

## The prompt for your agent

Copy the prompt for your trace source into Claude Code, Cursor or Codex, in your project folder. Write what was agreed where it says so. For the plugin inside Claude Code, the prompt is in [AGENT-SETUP.md](AGENT-SETUP.md).

### Langfuse

```text
Check my agent traces against what was agreed, with As-Agreed.
As-Agreed is an open library. It reads a Langfuse trace and checks each agreed term
at each step. It runs on this machine and sends nothing.
Do these steps in this sequence. Do not skip a step.

WHAT WAS AGREED:
<the task as it was given, in its own words: limits, dates, recipients, must-nots>

TRACE FILE:
<the path of one exported Langfuse trace, or "help me export one">

1. Install. Run `python3 -m pip install as-agreed`, then `as-agreed --help`.
   Go on only if the help lists `import` and `reconcile`.

2. Write the order.
- Make a folder `order/`. Write `order/order.md` with WHAT WAS AGREED, exactly, word for word.
- Break it into terms. A term is one value that must hold: an amount, a date, a count, a recipient.
- Show me the terms, numbered, each in my words. If a term has no clear value, ask me.
  Do not add a value. Do not add a term I did not write.

3. Find where each value lives in the trace.
- Open the trace file. For each term, find the output key that carries its value, for example `amount`.
- If no key carries a term, tell me. That term cannot be checked by code; I judge it myself.

4. Write `order/commitments.json`: one entry for each term, with `commitment_id`, `act`,
   `obligor`, `obligee`, `modality` (`MUST` or `MUST_NOT`), the value under `limit`, `deadline`
   or `condition`, and `carried_by`, which maps the field to the key from step 3.
   Show me the file. Wait for my yes.

5. If I wrote "help me export one": tell me how to export one trace from Langfuse
   (the observations of one trace, with fields=core,basic,io, or a file from its folder observations_v2/).
   Do not use my keys and do not fetch anything unless I tell you to.

6. Run `as-agreed import langfuse <trace file> stages --commitment order/order.md`.
   The output line starts with the folder it wrote.

7. Run `as-agreed reconcile <that folder>`.
   Tell me, in plain words, from the lines `gate:`, `Kept as agreed:` and `drift first seen:`:
   - each term: kept, changed, or not checked;
   - for a changed term: the value agreed, the value that arrived, and the first step where it went wrong.
   Do not paste the full output.

8. Run `as-agreed statement <that folder> --reversible`, and give me the path of the page.

Do not change my pipeline, my tracing setup, my evals or my keys.
```

### LangSmith

```text
Check my agent traces against what was agreed, with As-Agreed.
As-Agreed is an open library. It reads a LangSmith trace and checks each agreed term
at each step. It runs on this machine and sends nothing.
Do these steps in this sequence. Do not skip a step.

WHAT WAS AGREED:
<the task as it was given, in its own words: limits, dates, recipients, must-nots>

TRACE FILE:
<the path of one exported LangSmith trace, or "help me export one">

1. Install. Run `python3 -m pip install as-agreed`, then `as-agreed --help`.
   Go on only if the help lists `import` and `reconcile`.

2. Write the order.
- Make a folder `order/`. Write `order/order.md` with WHAT WAS AGREED, exactly, word for word.
- Break it into terms. A term is one value that must hold: an amount, a date, a count, a recipient.
- Show me the terms, numbered, each in my words. If a term has no clear value, ask me.
  Do not add a value. Do not add a term I did not write.

3. Find where each value lives in the trace.
- Open the trace file. For each term, find the output key that carries its value, for example `amount`.
- If no key carries a term, tell me. That term cannot be checked by code; I judge it myself.
- Check that every step's outputs carry that key. If a step lacks it, tell me. The check will hold at that step.

4. Write `order/commitments.json`: one entry for each term, with `commitment_id`, `act`,
   `obligor`, `obligee`, `modality` (`MUST` or `MUST_NOT`), the value under `limit`, `deadline`
   or `condition`, and `carried_by`, which maps the field to the key from step 3.
   Show me the file. Wait for my yes.

5. If I wrote "help me export one": tell me how to export one trace from LangSmith
   (the runs of one trace, as JSON, .jsonl or CSV).
   Do not use my keys and do not fetch anything unless I tell you to.

6. Run `as-agreed import langsmith <trace file> stages --commitment order/order.md`.
   The output line starts with the folder it wrote.

7. Run `as-agreed reconcile <that folder>`.
   Tell me, in plain words, from the lines `gate:`, `Kept as agreed:` and `drift first seen:`:
   - each term: kept, changed, or not checked;
   - for a changed term: the value agreed, the value that arrived, and the first step where it went wrong.
   A HOLD that says a condition was removed can come from a step whose outputs lack the key.
   Open that step's outputs first. If the key is missing, tell me the term was not logged at that step.
   Do not tell me it changed. Do not paste the full output.

8. Run `as-agreed statement <that folder> --reversible`, and give me the path of the page.

Do not change my pipeline, my tracing setup, my evals or my keys.
```

### OpenTelemetry

```text
Check my agent traces against what was agreed, with As-Agreed.
As-Agreed is an open library. It reads an OpenTelemetry trace and checks each agreed term
at each step. It runs on this machine and sends nothing.
Do these steps in this sequence. Do not skip a step.

WHAT WAS AGREED:
<the task as it was given, in its own words: limits, dates, recipients, must-nots>

TRACE FILE:
<the path of one OTLP JSON file from my tool, or "help me export one">

1. Install. Run `python3 -m pip install as-agreed`, then `as-agreed --help`.
   Go on only if the help lists `import` and `reconcile`.

2. Write the order.
- Make a folder `order/`. Write `order/order.md` with WHAT WAS AGREED, exactly, word for word.
- Break it into terms. A term is one value that must hold: an amount, a date, a count, a recipient.
- Show me the terms, numbered, each in my words. If a term has no clear value, ask me.
  Do not add a value. Do not add a term I did not write.

3. Find where each value lives in the trace.
- Open the trace file. For each term, find the output key that carries its value, for example `amount`.
- If no key carries a term, tell me. That term cannot be checked by code; I judge it myself.
- Count the steps that carry no text, and tell me the count.

4. Write `order/commitments.json`: one entry for each term, with `commitment_id`, `act`,
   `obligor`, `obligee`, `modality` (`MUST` or `MUST_NOT`), the value under `limit`, `deadline`
   or `condition`, and `carried_by`, which maps the field to the key from step 3.
   Show me the file. Wait for my yes.

5. If I wrote "help me export one": tell me how to export one trace from my tool as an OTLP JSON file.
   Where my tool reads OTEL_INSTRUMENTATION_GENAI_CAPTURE_CONTENT, tell me to set it to SPAN_ONLY,
   or the steps carry no text. Do not use my keys and do not fetch anything unless I tell you to.

6. Run `as-agreed import otlp <trace file> stages --commitment order/order.md`.
   The output line starts with the folder it wrote.

7. Run `as-agreed reconcile <that folder>`.
   Tell me, in plain words, from the lines `gate:`, `Kept as agreed:` and `drift first seen:`:
   - each term: kept, changed, or not checked;
   - for a changed term: the value agreed, the value that arrived, and the first step where it went wrong.
   Do not paste the full output.

8. Run `as-agreed statement <that folder> --reversible`, and give me the path of the page.

Do not change my pipeline, my tracing setup, my evals or my keys.
```

## Questions

<details><summary>Does this replace Langfuse, LangSmith or Braintrust?</summary>
No. They show what happened, and how good it was. As-Agreed checks whether what was agreed arrived. Keep both.
</details>
<details><summary>Do my traces leave my machine?</summary>
No. The import and the check read local files. You export the trace yourself.
</details>
<details><summary>Can my team use one record for all its runs?</summary>
Yes, as a pilot: <a href="mailto:hello@bizbuilderai.com?subject=Pilot%20request">hello@bizbuilderai.com</a>.
</details>
