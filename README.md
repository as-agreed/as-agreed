<p align="center"><img src="https://asagreed.dev/drawings/band.svg" width="860" alt="Three agreed terms pass the hand-offs of a multi-agent system: an amount, a due date and a payee. The due date is lost at the formatter, and As-Agreed holds there."></p>

<h1 align="center">As-Agreed</h1>

<p align="center"><b>What you agreed is what arrives.</b></p>

<p align="center">
<a href="https://pypi.org/project/as-agreed/"><img src="https://img.shields.io/pypi/v/as-agreed" alt="PyPI version"></a>
<a href="https://github.com/as-agreed/as-agreed/actions/workflows/tests.yml"><img src="https://github.com/as-agreed/as-agreed/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/licence-Apache--2.0-blue" alt="Licence: Apache-2.0"></a>
<a href="https://asagreed.dev/changelog/"><img src="https://img.shields.io/badge/changelog-asagreed.dev-2D3A8C" alt="Changelog"></a>
</p>

As-Agreed records the terms you agreed for an AI agent's task before the run. It checks the agent steps you list against them, and writes a receipt. It runs on your machine.

In Claude Code, three modes, one switch. Watch (the default) shows a sure loss and lets the work go on. Ask me asks you first. Proactive stops a sure loss of a must term before the tool call runs.
In Python, LangGraph and Temporal, a changed must term stops the step by default.
Keep every effect in `commit=`: in 0.4.6 the step's body runs again before the hold.

Works with Claude Code (plugin), Python, LangGraph and Temporal. It imports LangSmith and OpenTelemetry trace exports. Langfuse follows once its import fix ships.

Try it: `pip install as-agreed && as-agreed demo --no-retry`

<p align="center"><img src="docs/demo-recording.svg" width="660" alt="A 19-second terminal recording of as-agreed demo --no-retry: an invoice step reports done without its agreed due date, and As-Agreed holds it before the invoice is saved."></p>

> For 15 years as a COO, I checked the results of work we had agreed with someone. Then I checked them again. I built As-Agreed so that I can stop rechecking, whether the work comes from people or from agents. What we agreed is what arrives, and if it does not, I see the step where it changed.
>
> — Yuri Motin, founder

## Try it in Claude Code

```
claude plugin marketplace add as-agreed/as-agreed
claude plugin install as-agreed@as-agreed
```

Open a new session and give your agent a task with a limit, such as "at most 60 dollars". The full guide, with three example tasks: [asagreed.dev/agent](https://asagreed.dev/agent/).

## Or see one stop in your terminal

```
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install as-agreed
as-agreed demo --no-retry
```

If the shell does not find `as-agreed`, use `python3 -m as_agreed` in place of `as-agreed`.

You need Python 3.10 or later. From 0.4.5 the package asks for it (before: 3.9), so upgrade Python before you update.

## Works with what you run

Your stack stays. As-Agreed adds one check it does not make: did each agreed term arrive? Every row was tested on the published version; [docs/CONNECTORS.md](docs/CONNECTORS.md) holds the table with dates.

| You run | As-Agreed there |
| --- | --- |
| Claude Code | As the plugin. The band counts each break, and the Board shows every term. [Set-up](docs/AGENT-SETUP.md) |
| Python | A decorator on each step. A changed must term stops the step before its effect. [Guide](docs/PYTHON.md) |
| LangGraph | An adapter in your graph. A held step routes to the node you name. [Guide](docs/LANGGRAPH.md) |
| Temporal | An adapter in your activity. A hold raises before the effect. [Guide](docs/TEMPORAL.md) |
| Langfuse, LangSmith, OpenTelemetry | Export one trace. The check names the step where a term changed. [How](docs/WITH-YOUR-STACK.md) |

LangChain agent middleware, CrewAI and the OpenAI Agents SDK have no adapter yet.

The record is a file on your disk. The test [`tests/test_no_network.py`](tests/test_no_network.py) fails the build if the code imports a known network module.

## Updating

- In a terminal: python3 -m pip install -U as-agreed
- In a terminal: claude plugin marketplace update as-agreed, then claude plugin update as-agreed
- In Claude Code: /reload-plugins, or close Claude Code and open a new session.
- Check: the first line of your next confirm reads "as-agreed" with the new version.
- In Claude Code, `/as-agreed:update` shows these steps. It also shows how to turn on auto-update, which is off by default.

Claude Code can update the plugin for you. Turn on auto-update for the `as-agreed` marketplace in `/plugin`, Marketplaces tab. It is off by default for marketplaces outside Anthropic's. [docs/UPDATING.md](docs/UPDATING.md) gives the settings line and the snippet a team admin applies to everyone.

## What you see

<p align="center"><img src="https://asagreed.dev/drawings/outcome-one.svg" width="760" alt="Four terms agreed for an invented supplier payment. Two arrived as agreed. The payment arrived as 19,800 where at most 18,400 USD was agreed, and was held before it took effect. One term is not proven: a person decides."></p>

What you agreed, the hand-off where each term was owed, and what arrived. Here, hand-off 2 asked to pay 19,800 where you agreed at most 18,400 USD. In Ask me, you choose: **Allow** lets the change through; **Deny** keeps the term, and the agent gets the reason.

## Three modes

| Mode | At a break |
|---|---|
| **Watch** (the default) | Nothing stops. The band counts each break, and the Board shows it. |
| **Ask me** | You decide. Allow lets the change through; Deny keeps the term. |
| **Proactive** | The step stops before it takes effect, names the term, and the agent fixes it. |

## Commands

In Claude Code, `/as-agreed` alone prints this help:

```
  /as-agreed watch       Watch: shows and counts each break, stops nothing.
  /as-agreed ask         Ask me: asks you at each break.
  /as-agreed proactive   Proactive: stops the step and has the agent redo it, then asks you after 2 tries.
Switch: type one of these lines, or click the mode on the band. Only you switch it, never the agent.
Board: the Board button on the band, from the first screen.
Statement: run `python3 <installPath>/bin/as-agreed statement <folder>` in your terminal; it writes the Statement page.
```

## How it works

1. **Say it once.** Give the task as you would to a person. As-Agreed writes the terms down, and you confirm them.
2. **Every agreed term gets a verdict.** Before a bound step takes effect, the hook checks the terms that step carries, by code. When the task closes, the receipt gives each term a verdict from the bound steps. Calls you did not bind are not checked, and the receipt does not list them.
3. **You see the result.** The band shows the mode and the count. The Board shows each term: kept, held or not checked.

Most tools check what your agents' words say. As-Agreed checks what they oblige: the must, the must-not, the limit and the date.

## For a team

One shared record across your repositories, agents and people, with approvals and the history of who changed which term. We set it up with your team as a pilot: [hello@bizbuilderai.com](mailto:hello@bizbuilderai.com?subject=Pilot%20request).

## Questions

<details><summary>Is this another model grading my agents?</summary>
No. A term code can check is checked by code. A term code cannot check, such as "keep the note polite", is left for a person.
</details>
<details><summary>Does my data leave my machine?</summary>
For one person, no account is needed. The library and the plugin run on your machine.
</details>
<details><summary>Where is the full reference?</summary>
The commands, the record format, the trace import and the limits: <a href="docs/reference.md">docs/reference.md</a>. Every release: <a href="CHANGELOG.md">CHANGELOG.md</a>.
</details>

## Licence

Apache-2.0. Open an issue or a pull request; the story and the research are at [asagreed.dev/why](https://asagreed.dev/why/).

If this record saved you a recheck, a star on GitHub helps others find it.
