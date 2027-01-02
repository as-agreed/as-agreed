# Contributing to As Agreed

Fork the repository, clone your fork and open a terminal at the repository root.
Use Python 3.10 or later. In a POSIX shell, create a local environment and
install the checkout in editable mode so changes take effect immediately.

```sh
python3 --version
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests
```

## Check both adapters

The local suite can skip adapter tests when their dependencies are missing.
Before opening a pull request, run the adapter check from the same directory.
On Windows, use WSL for this step because the runner uses POSIX virtual
environment paths.

```sh
bin/check-adapters python3
```

The runner creates a temporary environment, downloads the LangGraph and
Temporal dependencies from PyPI and runs the suite with both adapters required.
Look for `PASS  python3` and exit status 0. If installation fails, check the
interpreter version and PyPI access before rerunning the command.

## Open a pull request

Keep the branch focused on one change. Link the issue, describe the previous
and expected behavior, and include a regression test for a bug fix. List the
commands you ran, the Python version and the results, including any skipped
tests or checks you could not run.
