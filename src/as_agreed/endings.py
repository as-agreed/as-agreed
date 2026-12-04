"""The last line a run ends with, by code (ASAG-367, after the Experience designer's verdict on ASAG-366).

A run that stops while the record still waits for the person's confirm says so in its last line: paused, what to
type, and, when a wakeup is set, when it resumes by itself. A failed run and a finished run keep their own endings,
and only the waiting one says "Paused" — a run that looks finished while it waits is the defect this answers. Code
renders; it never decides a hold, and nothing is sent anywhere. Standard library only; no network.
"""
from __future__ import annotations

from typing import Optional

__all__ = ["PAUSED", "paused", "failed", "finished"]

PAUSED = "Paused — waiting for your answer. Nothing runs until you reply."
_TYPE = "Type `! as-agreed confirm` (or Allow when the hook asks) to start the work."


def paused(resume: Optional[str] = None) -> str:
    """The waiting ending: the paused line, what to type, and the wakeup's resume when there is one."""
    line = f"{PAUSED} {_TYPE}"
    if resume and str(resume).strip():
        line += f" It resumes by itself: {' '.join(str(resume).split())}."
    return line


def failed(why: str) -> str:
    """A run that stopped on an error: what stopped it, that nothing runs past this line. Never says "paused"."""
    return (f"Stopped with an error: {' '.join(str(why).split())}. Nothing runs past this line, and nothing "
            f"was sent.")


def finished(kept: int, total: int) -> str:
    """A finished run: the kept count. A different ending from both above."""
    return f"Done. Kept as agreed {kept} of {total}."
