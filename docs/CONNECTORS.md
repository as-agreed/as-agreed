# Every connector, one table

As-Agreed connects where your work already runs. It is a library inside your pipeline, or a plugin for your coding agent. It also reads the traces you already keep. Each row below was installed from PyPI and run on the published version named by the date of its test.

Status says one of three things. **works**: a changed must term is caught before the effect. **imports traces**: a trace you already hold can be imported, and a changed must term in it is caught. **not yet**: no connection today.

<!-- Status and date cells fill from the test table on the published 0.4.4 before this page ships; empty means untested on that version, and no row is named as working until its test ran. -->

| Connector | Status | Install | Page | Date tested |
| --- | --- | --- | --- | --- |
| Plain Python functions | | `python3 -m pip install "as-agreed"` | [PYTHON.md](PYTHON.md) | |
| LangGraph | | `python3 -m pip install "as-agreed[langgraph]"` | [LANGGRAPH.md](LANGGRAPH.md) | |
| Temporal | | `python3 -m pip install "as-agreed[temporal]"` | [TEMPORAL.md](TEMPORAL.md) | |
| Claude Code plugin | | `claude plugin marketplace add as-agreed/as-agreed`, then `claude plugin install as-agreed@as-agreed` | [AGENT-SETUP.md](AGENT-SETUP.md) | |
| Langfuse traces | | `as-agreed import langfuse <file> <out> --commitment order.md` | [WITH-YOUR-STACK.md](WITH-YOUR-STACK.md) | |
| LangSmith traces | | `as-agreed import langsmith <file> <out> --commitment order.md` | [WITH-YOUR-STACK.md](WITH-YOUR-STACK.md) | |
| OTLP traces | | `as-agreed import otlp <file> <out> --commitment order.md` | [WITH-YOUR-STACK.md](WITH-YOUR-STACK.md) | |

A connector you do not see here: [WITH-YOUR-STACK.md](WITH-YOUR-STACK.md) says what connects today and what does not. The plain-Python library checks any pipeline you can write a step for.
