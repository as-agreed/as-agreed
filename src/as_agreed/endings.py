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


def finished(kept: int, total: int, held: Optional[int] = None, changed: int = 0, lost: int = 0,
             not_proven: int = 0, after_hold: int = 0) -> str:
    """A finished run: the kept count; a count of zero says what happened, never a naked "0 of N" (ASAG-371).
    A close with holds reads them in the band's own words (ASAG-423 fix run 4b), and says "nothing went through"
    only when every term is held or kept — a changed, lost or not-proven term beside the holds is named with its
    count in the Board's own words (review rounds 1 and 2; the cornerstone: a sure loss is always shown, and a
    not-proven step's effect is unknown, so no claim stands in for it). `after_hold`: kept terms that kept only
    because a hold stopped a step (ASAG-441); the close names the hold with its count, as the Board does
    (ASAG-443 item 8: after a refusal, every surface names the hold)."""
    if kept == 0:
        if held:
            rest = [f"{n} term{'s' if n != 1 else ''} changed and went through" for n in (changed,) if n]
            rest += [f"{n} term{'s' if n != 1 else ''} lost" for n in (lost,) if n]
            rest += [f"{n} term{'s' if n != 1 else ''} not proven" for n in (not_proven,) if n]
            went = ("; " + "; ".join(rest)) if rest else "; nothing went through"
            return (f"Done. Held {held} of {total} — the step{'s' if held != 1 else ''} stopped before the change "
                    f"took effect{went}.")
        return f"Done. Of {total} term{'s' if total != 1 else ''}, none finished kept."
    hold = f", {after_hold} after a hold" if after_hold else ""
    return f"Done. Kept as agreed {kept} of {total}{hold}."
