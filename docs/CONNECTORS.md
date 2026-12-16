# Every connector, one table

As-Agreed connects where your work already runs. It is a library inside your pipeline, or a plugin for your coding agent. It also reads the traces you already keep. Each row below was installed from PyPI and run on the published version named by the date of its test.

Status says one of three things. **works**: a changed must term is caught before the effect. **imports traces**: a trace you already hold can be imported, and a changed must term in it is caught. **not yet**: no connection today.

<!-- Status and date cells hold the test of 2026-12-16 on as-agreed 0.4.4 from PyPI; a row changes only when a newer public version is tested. -->

| Connector | Status | Install | Page | Date tested |
| --- | --- | --- | --- | --- |
| Plain Python functions | works | `python3 -m pip install "as-agreed"` | [PYTHON.md](PYTHON.md) | 2026-12-16 |
| LangGraph | works | `python3 -m pip install "as-agreed[langgraph]"` | [LANGGRAPH.md](LANGGRAPH.md) | 2026-12-16 |
| Temporal | works | `python3 -m pip install "as-agreed[temporal]"` | [TEMPORAL.md](TEMPORAL.md) | 2026-12-16 |
| Claude Code plugin | works | `claude plugin marketplace add as-agreed/as-agreed`, then `claude plugin install as-agreed@as-agreed` | [AGENT-SETUP.md](AGENT-SETUP.md) | 2026-12-16 |
| Langfuse traces | imports traces | `as-agreed import langfuse <file> <out> --commitment order.md` | [WITH-YOUR-STACK.md](WITH-YOUR-STACK.md) | 2026-12-16 |
| LangSmith traces | imports traces | `as-agreed import langsmith <file> <out> --commitment order.md` | [WITH-YOUR-STACK.md](WITH-YOUR-STACK.md) | 2026-12-16 |
| OTLP traces | imports traces | `as-agreed import otlp <file> <out> --commitment order.md` | [WITH-YOUR-STACK.md](WITH-YOUR-STACK.md) | 2026-12-16 |

Every row above was tested on as-agreed 0.4.4 installed from PyPI. Each connector got one run that keeps the terms and one run that changes a must term. The changed term was caught in every break run.

You need Python 3.10 or later. From 0.4.5 the package asks for it (before: 3.9), so upgrade Python before you update.

One known behaviour on LangSmith: its runs declare their fields link by link. A link whose outputs lack the field reads the condition as removed. A clean trace is held until every link's outputs carry the field.

A connector you do not see here: [WITH-YOUR-STACK.md](WITH-YOUR-STACK.md) says what connects today and what does not. The plain-Python library checks any pipeline you can write a step for.
