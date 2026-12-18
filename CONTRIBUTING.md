# Contributing to As-Agreed

Thank you for reading this far. Small, self-contained changes are the easiest to accept: one topic per pull request.

## Set up

You need Python 3.10 or later.

```
git clone https://github.com/as-agreed/as-agreed.git
cd as-agreed
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -e .
```

## Run the tests

```
bin/check-adapters python3
```

This makes a throwaway virtual environment and installs the adapter extras from PyPI, its only network use. Then it runs the full suite. A missing adapter fails the suite instead of skipping it. Plain `python3 -m unittest discover -s tests` also runs, with the LangGraph and Temporal tests skipped.

## What a pull request includes

- **What changed, and why.** One topic. If a public sentence changed, say which one.
- **The checks you ran.** Name the command and its result. `bin/check-adapters python3` is the default.
- **A CHANGELOG line** under `## Unreleased`, in the words a user reads.
- **No new network calls** in `src/`, `hooks/` or `skills/`. A test fails the build if the code imports a known network module. The library runs on your machine; keep it that way.
- **Tests** for the behaviour you add or fix. Public text follows `docs/WORDLIST.md`: short sentences, approved words.

## Ways in

- The issues labelled [`good first issue`](https://github.com/as-agreed/as-agreed/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) are small and self-contained.
- A new framework adapter starts as a conversation: open an issue with the [`adapter`](https://github.com/as-agreed/as-agreed/labels/adapter) label first.

## Licence

Apache-2.0. By sending a pull request, you agree your changes are licensed under it.
