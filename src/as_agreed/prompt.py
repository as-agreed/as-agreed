"""The plugin's UserPromptSubmit hook (ASAG-306): the record is drafted at the order, even when other skills load.

In a folder with no confirmed record, it prints one line for the agent's context of this turn: if the order has must
terms, draft the record with the `as-agreed` skill before the work. With a confirmed record it prints nothing. Since
ASAG-316 it keeps the prompt in the project's ledger, outside the project (as_agreed/approved.py), so the confirm can
show what was approved and is not in the record. It opens no network connection and always exits 0.
"""
from __future__ import annotations

import json
import os
import sys

from . import headless
from .locate import locate

LINE = ("As-Agreed: this folder has no confirmed record. If this order has must terms (a limit, a date, an amount, "
        "a must-not), draft the record with the as-agreed skill, naming the step that owes each must term, before the "
        "first tool call that does the work. Draft one term for each item the person approved that must hold, in the "
        "order and in each answer, quote their words in `said`, and for an item that cannot be a value say \"not "
        "checkable by code, you judge at the end\". Other skills may run first; the record comes before the work. Ask about an "
        "unclear or missing term with the AskUserQuestion tool: at most 4 questions at a time, each with 2 to 4 options "
        "and room for the person's own words, the most important terms first. Get the person's confirm with one call, "
        "`as-agreed show`, before any parallel work: several calls at once are not asked one by one. Run `as-agreed "
        "show` first, complete each term it marks MISSING, and only then ask for the confirm: draft, show, complete "
        "every MISSING term, then ask once. Change the record or the binding never in the same call as `as-agreed "
        "show`, nor in the call that asks: make every change first, then run `as-agreed show` alone. Do not change the record or the binding after the person allowed it, "
        "unless the person asks. "
        "A brief only passes the terms on: bind each step whose result the next step uses, and the final deliverable, "
        "as the write of its result file, so each result is checked against the record. A step serves a term only "
        "when what it writes or passes on holds every value of that term; a step that checks a value serves the "
        "check's own term, not the term whose value it checks.")


def confirmed(start: str) -> bool:
    """A record found from `start` whose record.json names who confirmed it."""
    found = locate(start)
    if found.folder is None or found.error:
        return False
    try:
        with open(os.path.join(found.folder, "record.json"), encoding="utf-8") as f:
            rec = json.load(f)
    except (OSError, ValueError):
        return False
    return isinstance(rec, dict) and bool(str(rec.get("confirmed_by") or "").strip())


def main(stdin: str = "") -> int:
    try:
        from .approved import keep_prompt, project_dir
        keep_prompt(json.loads(stdin or "{}"), project_dir())
    except Exception:  # noqa: BLE001: keeping the person's words never stops a prompt
        pass
    try:
        if confirmed(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()):
            return 0
    except Exception:  # noqa: BLE001: a prompt is never stopped by this hook
        pass
    try:  # ASAG-397: a session that cannot ask a person is never told to draft a record and wait
        event = json.loads(stdin or "{}")
    except ValueError:
        event = {}
    if headless.is_headless(event if isinstance(event, dict) else {}):
        line = headless.PROMPT_LINE
    else:
        line = LINE
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": line}}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.stdin.read()))
