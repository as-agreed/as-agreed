"""The per-term setting hold, ask or record (0.2.0, design-ledger part 7; D-263, D-273), and the mode (D-402, D-403).

CORNERSTONE.md, Mechanism line 3: "A sure loss of a must term is always shown. It is stopped before it takes effect when
the person picks Ask me or Proactive. The default watches until stopping is shown not to stop correct work. By default,
proof below the agreed grade goes to a person only where the effect cannot be undone; everywhere else it is written on
the receipt as a grade, together with what could not be proven. Each term's setting (hold, ask, record) travels in the
record and can be changed."

A term's `setting` is a field of its commitment, written into the record only when set. `decide` reads a receipt
(the entry and the value) and its grade lines (the evidence) and gives one action per line:
    a shortfall       a loss (a line changed or lost, or a value code measured that differs from the record) or
                      proof below the agreed grade
    setting set       the shortfall does what the setting says: hold, ask or record
    no setting        a loss of a must or must-not term follows the mode (`mode.py`): Watch, the default, records it,
                      Ask me asks, Proactive holds; any other loss is recorded; proof below the agreed grade asks a
                      person where the effect cannot be undone (`irreversible`), and is recorded everywhere else, in
                      every mode
    no shortfall      pass when kept, or met at its agreed grade; record what could not be checked
No reader decides any of it. The 0.1.x Hold (`hold.py`) is unchanged.
Standard library only; no network.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .grade import DIFFERS, MET, SHORT, GradeLine
from .grades import SETTINGS
from .mode import DEFAULT, MODES
from .receipt import CARRIED_BY_OTHER, HELD, KEPT, WHOLE_TERM, Receipt, load_terms

__all__ = ["SETTINGS", "HOLD", "ASK", "RECORD", "PASS", "Decision", "decide", "outcome"]

HOLD, ASK, RECORD, PASS = "hold", "ask", "record", "pass"
STRENGTH = (PASS, RECORD, ASK, HOLD)  # weakest first


@dataclass(frozen=True)
class Decision:
    """What one line's shortfall does, by the term's setting or by the default."""
    commitment_id: str
    field: str
    action: str
    setting: Optional[str]
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return {"commitment_id": self.commitment_id, "field": self.field, "action": self.action,
                "setting": self.setting, "reason": self.reason}


BY_MODE = {"watch": RECORD, "ask": ASK, "proactive": HOLD}  # a loss of a binding term with no setting of its own
DONE = {RECORD: "recorded", ASK: "asked", HOLD: "held"}


def _one(c: Any, field: str, loss: Optional[str], short: Optional[str], passed: bool, irreversible: bool,
         mode: str) -> Decision:
    s = c.setting
    if loss is None and short is None:
        return Decision(c.commitment_id, field, PASS if passed else RECORD, s,
                        "kept" if passed else "not checked at this hop; written on the receipt")
    what = loss or short
    if s is not None:
        return Decision(c.commitment_id, field, s, s, f"{what}; the term's setting is {s}")
    if loss is not None:
        if c.binding:
            act = BY_MODE[mode]
            return Decision(c.commitment_id, field, act, None,
                            f"{loss}; a {c.modality} term under {mode}, so it is {DONE[act]} (D-403)")
        return Decision(c.commitment_id, field, RECORD, None, f"{loss}; a {c.modality} term, so it is recorded (D-263)")
    if irreversible:
        return Decision(c.commitment_id, field, ASK, None,
                        f"{short}; the effect cannot be undone, so a person is asked (CORNERSTONE.md Mechanism line 3)")
    return Decision(c.commitment_id, field, RECORD, None,
                    f"{short}; the effect can be undone, so the grade is written on the receipt")


def decide(record: Any, receipt: Receipt, grades: Iterable[GradeLine] = (), *,
           irreversible: bool, mode: str = DEFAULT) -> Tuple[Decision, ...]:
    """One decision per receipt line, and one per graded criterion of a term the hop never named. `irreversible`:
    whether the effect this hand-off leads to cannot be undone. It has no default: a caller that does not say would
    otherwise never ask a person before a payment (security review 1, finding 6). `mode`: watch (the default), ask or
    proactive; it decides a loss of a binding term with no setting; an unknown mode raises ValueError."""
    if mode not in MODES:
        raise ValueError(f"the mode is one of {', '.join(MODES)}, not {mode!r}")
    terms = {c.commitment_id: c for c in load_terms(record)}
    by_field: Dict[Tuple[str, str], GradeLine] = {(g.commitment_id, g.field): g for g in grades}
    out: List[Decision] = []
    used = set()
    for x in receipt.lines:
        c = terms.get(x.commitment_id)
        if c is None:
            raise ValueError(f"the receipt names {x.commitment_id}, which the record does not hold")
        g = by_field.get((x.commitment_id, x.field))
        used.add((x.commitment_id, x.field))
        loss = f"{x.status}: {x.reason}" if x.status in HELD else None
        if g is not None and g.status == DIFFERS:
            loss = f"differs: {g.reason}"
        short = f"short of the agreed grade: {g.reason}" if g is not None and g.status == SHORT else None
        passed = x.status in (KEPT, CARRIED_BY_OTHER) or (g is not None and g.status == MET)
        out.append(_one(c, x.field, loss, short, passed, irreversible, mode))
    for key, g in by_field.items():  # the criteria of a term the hop never named ("*")
        if key in used or g.commitment_id not in terms:
            continue
        loss = f"differs: {g.reason}" if g.status == DIFFERS else None
        short = f"short of the agreed grade: {g.reason}" if g.status == SHORT else None
        out.append(_one(terms[g.commitment_id], g.field, loss, short, g.status == MET, irreversible, mode))
    return tuple(out)


def outcome(decisions: Sequence[Decision]) -> str:
    """The strongest action: hold, then ask, then record, then pass."""
    return max((d.action for d in decisions), key=STRENGTH.index, default=PASS)
