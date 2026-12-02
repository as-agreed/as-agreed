"""The local Hold (0.2.0, design-ledger part 8; D-261), on the runner's machine, before the effect.

CORNERSTONE.md, Mechanism line 3: "A sure loss of a must term is always shown. It is stopped before it takes effect
when the person picks Ask me or Proactive. The default watches until stopping is shown not to stop correct work. By
default, proof below the agreed grade goes to a person only where the effect cannot be undone; everywhere else it is
written on the receipt as a grade, together with what could not be proven."

`hold_local(record, delivery, hop=..., irreversible=...)` reads the delivery itself, never a receipt file the agent can
write: the receipt (`receipt.read_hop`: the entry and the value), the grade (`grade.check_grades`: the evidence), the
decision per term (`setting.decide`: hold, ask or record), and the screen's code part (`screen.py`) over the hop's
own text, which writes on the receipt and never holds alone. The effect stops on hold or ask (`stopped`): ask waits
for a person's answer. Everything else passes, with each term's grade written.

It fails closed, and it narrows three things the parts below it leave to the caller:
- A delivery, record or text it cannot read holds, with the error as the reason, never a pass (ASAG-152 security
  review 2, limit 2: `read_hop` raises ValueError on an unknown key, bad evidence or a value JSON cannot hold).
- Before an irreversible effect, a criterion whose agreed grade is a tool result and which reached it only through a
  file under the root reads short: the agent may have written that file. A check in the record, re-measured by code,
  or a follower the caller registers for the evidence's grade still reaches it (ASAG-150 security review 4, limit 2).
- A command runner is passed on only when the record is unchanged since a confirmation the caller holds: the caller
  gives the hash it kept at confirm time (`confirmed_sha256=`, kept where the agent cannot write), `confirmed_by` is
  set, and both the record's own `confirmed_sha256` and its hash now (`capture.record_sha256`) equal it. An agent
  that can write the record can also re-hash it, so a hash read from the record alone never wires a runner. With no
  pin, no command runs, and a `command_exit` check reads short (limit 3; security review 1, finding 1). A list of
  terms has no confirmation, so it never runs a command.
The 0.1.x Hold (`hold.py`) is unchanged. Standard library only; no network.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .capture import record_sha256
from .grade import MET, SHORT, TOOL_RESULT, GradeLine, check_grades
from .grades import OWN_WORDS
from .mode import DEFAULT
from .receipt import Receipt, load_terms, read_hop
from .screen import on_receipt, screen
from .setting import ASK, HOLD, RECORD, Decision, decide, outcome

__all__ = ["HoldResult", "hold_local", "held", "confirmation_verifies", "SCREEN"]

SCREEN = "screen:"  # a screened line's decision field starts with this; it is never an owed line
STOPS = (HOLD, ASK)


def confirmation_verifies(record: Any, pinned: Optional[str]) -> bool:
    """Whether the record is unchanged since the confirmation whose hash the caller holds (`pinned`). It shows that
    the content is the content confirmed, not who confirmed it: the caller's pin carries that."""
    if not isinstance(record, Mapping) or not isinstance(pinned, str) or not pinned:
        return False
    by, sha = record.get("confirmed_by"), record.get("confirmed_sha256")
    if not isinstance(by, str) or not by.strip() or sha != pinned:
        return False
    try:
        return record_sha256(dict(record)) == pinned
    except (TypeError, ValueError):
        return False


@dataclass(frozen=True)
class HoldResult:
    """What the Hold decided for one hand-off, and everything the Statement shows of it."""
    order: Optional[str]
    hop: str
    irreversible: bool
    action: str
    stopped: bool
    receipt: Optional[Receipt]
    grades: Tuple[GradeLine, ...]
    decisions: Tuple[Decision, ...]
    error: Optional[str]
    runner_wired: bool
    notes: Tuple[str, ...]
    owed_terms: int
    acts: Tuple[Tuple[str, str], ...] = ()

    @property
    def rows(self) -> List[Dict[str, Any]]:
        """One row per owed line (the screened lines are not owed): what was owed, what arrived, the grade, the
        action."""
        lines = {(x.commitment_id, x.field): x for x in (self.receipt.lines if self.receipt else ())}
        grades = {(g.commitment_id, g.field): g for g in self.grades}
        acts = dict(self.acts)
        out = []
        for d in self.decisions:
            if d.field.startswith(SCREEN):
                continue
            x, g = lines.get((d.commitment_id, d.field)), grades.get((d.commitment_id, d.field))
            out.append({"commitment_id": d.commitment_id, "field": d.field, "act": acts.get(d.commitment_id),
                        "owed": x.owed if x else None, "value": x.value if x else None,
                        "status": x.status if x else None, "line_reason": x.reason if x else None,
                        "agreed": g.agreed if g else None, "found": g.found if g else None,
                        "grade": g.status if g else None, "grade_reason": g.reason if g else None,
                        "action": d.action, "setting": d.setting, "reason": d.reason})
        return out

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "hold", "order": self.order, "hop": self.hop, "irreversible": self.irreversible,
                "action": self.action, "stopped": self.stopped, "error": self.error,
                "runner_wired": self.runner_wired, "notes": list(self.notes), "owed_terms": self.owed_terms,
                "receipt": self.receipt.to_dict() if self.receipt else None,
                "grades": [g.to_dict() for g in self.grades], "decisions": [d.to_dict() for d in self.decisions],
                "terms": self.rows}


def _binding_count(record: Any, owed: Optional[Sequence[str]]) -> int:
    try:
        terms = load_terms(record)
    except Exception:  # an unreadable record: nothing can be counted as owed
        return 0
    return len(list(owed)) if owed is not None else sum(1 for c in terms if c.binding)


def _file_route(record: Any, receipt: Receipt, grades: Sequence[GradeLine],
                followers: Mapping[str, Any]) -> Tuple[GradeLine, ...]:
    """Before an irreversible effect: a tool result reached only through a file under the root reads short."""
    terms = {c.commitment_id: c for c in load_terms(record)}
    lines = {(x.commitment_id, x.field): x for x in receipt.lines}
    out = []
    for g in grades:
        if g.status == MET and g.found == TOOL_RESULT and g.agreed == TOOL_RESULT:
            c = terms[g.commitment_id]
            crit = c.criterion(g.field.partition(".")[2])
            line = lines.get((g.commitment_id, g.field))
            ev = line.evidence if line is not None else None
            if crit is not None and crit.check is None and not (ev is not None and ev.grade in followers):
                g = GradeLine(g.commitment_id, g.field, g.agreed, OWN_WORDS, SHORT,
                              f"{g.reason}; before an effect that cannot be undone, a file under the root may be the "
                              f"agent's own writing, so only a check in the record, re-measured by code, or a "
                              f"follower the caller registers reaches a tool result here")
        out.append(g)
    return tuple(out)


def held(error: Exception, *, hop: str, irreversible: bool, record_ref: Optional[str] = None,
         notes: Sequence[str] = (), runner_wired: bool = False, owed_terms: int = 0) -> HoldResult:
    """The Hold's result for what could not be read: it holds, with the error as the reason, never a pass."""
    why = f"{type(error).__name__}: {' '.join(str(error).split())}"
    return HoldResult(record_ref, hop, irreversible, HOLD, True, None, (), (), why, runner_wired,
                      tuple(notes) + ("the delivery could not be read, so the Hold holds; it never passes what it "
                                      "cannot read",), owed_terms)


def hold_local(record: Any, delivery: Any, *, hop: str, irreversible: bool, owed: Optional[Sequence[str]] = None,
               record_ref: Optional[str] = None, at: Optional[str] = None, root: Optional[str] = None,
               followers: Optional[Mapping[str, Any]] = None, run_command: Any = None,
               texts: Optional[Mapping[str, Any]] = None, confirmed_sha256: Optional[str] = None,
               mode: str = DEFAULT) -> HoldResult:
    """The Hold for one hand-off. `irreversible` has no default: whether the effect this hand-off leads to cannot be
    undone. `texts`: name -> the hop's own text, for the screen's code part. `confirmed_sha256`: the record's hash the
    caller kept when the record was confirmed; a `run_command` is used only when the record still matches it. `mode`:
    the person's mode (`mode.py`; Watch by default), passed to `setting.decide`. The rest is as `read_hop` and
    `check_grades` take it."""
    if not isinstance(irreversible, bool):
        raise TypeError("irreversible is True or False: whether the effect can be undone")
    routes = dict(followers or {})
    wired = run_command is not None and confirmation_verifies(record, confirmed_sha256)
    notes: List[str] = []
    if run_command is not None and not wired:
        why = ("no confirmed hash was given by the caller" if not confirmed_sha256 else
               "the record does not match the confirmed hash the caller gave")
        notes.append(f"{why}, so no command was run, and a command check reads short")

    def failed(e: Exception) -> HoldResult:
        return held(e, hop=hop, irreversible=irreversible, record_ref=record_ref, notes=notes, runner_wired=wired,
                    owed_terms=_binding_count(record, owed))

    try:
        terms = load_terms(record)
        receipt = read_hop(record, delivery, hop=hop, owed=owed, record_ref=record_ref, at=at)
        grades = check_grades(record, receipt, root=root, followers=routes, run_command=run_command if wired else None)
        if irreversible:
            grades = _file_route(record, receipt, grades, routes)
        decisions = list(decide(record, receipt, grades, irreversible=irreversible, mode=mode))
        if texts:
            lines = screen(record, texts, owed=owed)
            receipt = on_receipt(receipt, lines)
            decisions += [Decision(s.commitment_id, f"{SCREEN}{s.field}@{s.where}", RECORD, None, s.reason)
                          for s in lines]
    except Exception as e:  # fail closed: whatever could not be read holds (security review 2, limit 2)
        return failed(e)
    action = outcome(decisions)
    return HoldResult(record_ref, hop, irreversible, action, action in STOPS, receipt, tuple(grades), tuple(decisions),
                      None, wired, tuple(notes), len({c for c in receipt.obligors}),
                      tuple((c.commitment_id, c.act) for c in terms))
