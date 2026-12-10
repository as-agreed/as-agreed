"""The last line a run ends with, by code (ASAG-367, after the Experience designer's verdict on ASAG-366).

A run that stops while the record still waits for the person's confirm says so in its last line: paused, what to
type, and, when a wakeup is set, when it resumes by itself. A failed run and a finished run keep their own endings,
and only the waiting one says "Paused" — a run that looks finished while it waits is the defect this answers. Code
renders; it never decides a hold, and nothing is sent anywhere. Standard library only; no network.
"""
from __future__ import annotations

from typing import Optional

__all__ = ["PAUSED", "paused", "failed", "finished"]

_PREFIX = "Paused — waiting for your answer"
PAUSED = f"{_PREFIX}. Nothing runs until you reply."
_TYPE = "Type `! as-agreed confirm` (or Allow when the hook asks) to start the work."


def paused(resume: Optional[str] = None, question: Optional[str] = None) -> str:
    """The waiting ending: the paused line with the one question (ASAG-371), what to type, and the wakeup's resume
    when there is one."""
    q = str(question).strip() if question and str(question).strip() else None
    core = f"{_PREFIX}: {q}. Nothing runs until you reply." if q else PAUSED
    line = f"{core} {_TYPE}"
    if resume and str(resume).strip():
        line += f" It resumes by itself: {' '.join(str(resume).split())}."
    return line


def failed(why: str) -> str:
    """A run that stopped on an error: what stopped it, that nothing runs past this line. Never says "paused"."""
    return (f"Stopped with an error: {' '.join(str(why).split())}. Nothing runs past this line, and nothing "
            f"was sent.")


def finished(kept: int, total: int, held: Optional[int] = None, through: int = 0) -> str:
    """A finished run: the kept count; a count of zero says what happened, never a naked "0 of N" (ASAG-371).
    A close with holds reads them in the band's own words, singular and plural right (ASAG-423 fix run 4b); and
    it says "nothing went through" only when nothing did — a change or a loss beside the holds is named with its
    count, never hidden (Reviewer finding 1 on `3a7900c`; the cornerstone: a sure loss is always shown)."""
    if kept == 0:
        if held:
            went = (f"; {through} term{'s' if through != 1 else ''} changed and went through" if through
                    else "; nothing went through")
            return (f"Done. Held {held} of {total} — the step{'s' if held != 1 else ''} stopped before the change "
                    f"took effect{went}.")
        return f"Done. Of {total} term{'s' if total != 1 else ''}, none finished kept."
    return f"Done. Kept as agreed {kept} of {total}."
