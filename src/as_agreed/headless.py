"""Headless sessions (ASAG-397): a session that cannot ask a person runs the order as Watch.

Claude Code exposes no in-band marker for print mode (`-p`, CI, schedulers), so the signal is explicit:
`AS_AGREED_HEADLESS` set to a truthy value by the program that starts the session (the local runner, CI, a
scheduler), and the one permission mode that cannot ask (`dontAsk` in the hook's event). In such a session nobody can
answer the person's dialog, so on an unconfirmed record the hook never returns `confirm` or `ask`: the check runs as
Watch (a sure loss of a must term is still shown — the ledger, the band and the receipt keep it; nothing is hidden),
the receipt reads unconfirmed with what could not be proven (CORNERSTONE.md, Mechanism line 3), and the record is
never confirmed by the hook itself. A term's own `ask` setting records instead of asking; a `hold` still stops the
step, which is a standing deny, not a wait. Stdlib only; nothing here opens a network connection.
"""
from __future__ import annotations

import os
from typing import Any, Mapping, Optional

__all__ = ["TRUTHY", "WHY", "PROMPT_LINE", "SHORT_NOTE", "SHOW_LINE", "is_headless"]

TRUTHY = ("1", "true", "yes", "on")

WHY = ("unconfirmed: the session cannot ask a person, so the record was not confirmed and the order ran as Watch; "
       "the grades below show what could not be proven")

PROMPT_LINE = ("As-Agreed: this session cannot ask a person (headless), so no record can be confirmed here and none "
               "is drafted: run the order as Watch; the hook grades every bound step against any record it finds, "
               "never blocks on a confirm, and the receipt reads unconfirmed with what could not be proven.")

SHORT_NOTE = ("as-agreed: the proof for this step could not be established, and its effect cannot be undone; the "
              "session cannot ask a person, so it is written on the receipt as unconfirmed and the step runs (Watch).")

SHOW_LINE = ("Not confirmed. This session cannot ask a person, so no record can be confirmed here and none is "
             "drafted: the order runs as Watch, and the receipt reads unconfirmed with what could not be proven. "
             "The record is confirmed in a session that can ask.")  # ASAG-423 fix run 4c: `show` offers no confirm


def is_headless(event: Optional[Mapping[str, Any]], env: Optional[Mapping[str, str]] = None) -> bool:
    """True when this session cannot ask a person: the explicit signal, the host's own unattended mark
    (`CLAUDE_CODE_SESSION_ATTENDED=0`, how `claude -p` runs — ASAG-423 fix run 2, item 3), or a mode that never
    asks.

    With no env passed the ambient environment is read, exactly as it would be in any process — the library never
    branches on whether a test runner happens to be in it (ASAG-443, review round 3 finding 1): a test process
    inherits whatever session started it, so the suite scrubs the marks itself and the tests that exercise them
    pass their own env (`test_headless.Detection` owns them)."""
    env = os.environ if env is None else env
    if str(env.get("AS_AGREED_HEADLESS") or "").strip().lower() in TRUTHY:
        return True
    if str(env.get("CLAUDE_CODE_SESSION_ATTENDED") or "").strip() == "0":
        return True
    return str((event or {}).get("permission_mode") or "") == "dontAsk"
