"""The agreed grade per acceptance criterion, checked by code (0.2.0, design-ledger part 6).

CORNERSTONE.md line 17: "For every owed term at a hand-off, code checks three things: there is an entry, the value
matches the record, the evidence reaches the agreed grade. Where the agreed evidence is a tool result or a system
entry, code also checks that the value is in it." The receipt (`receipt.read_hop`) checks the entry and the value;
this module checks the grade, over a receipt, against the record the receipt was read against.

The agreed grade sits on each criterion: its text opens `agreed grade: <grade>.`, or its `grade` field names it.
The grade found is what code can stand behind, never what the evidence says of itself (security review 1):
    a check in the record (`evidence.run_check`) that ran and agrees with the record    -> tool result
    an evidence entry whose pointer a file under `root` holds, with the value in it     -> tool result, at most:
        the agent may have written that file, whatever grade the entry names
    an evidence entry followed through the follower the caller registers for its grade
    (`followers={"system of record": fn}`), holding the value, or for a person's
    judgment naming the judge, judged by someone other than the agent and the obligor  -> the grade it names
    a declared value with nothing code can follow                                       -> the agent's own words
    nothing                                                                             -> none
A measure that disagrees with the record reads `differs`: a loss code measured, whatever the delivery declared. A
check the record carries that did not run (no root, no runner) reads `short`: the delivery's own evidence never
stands in for the agreed check. A caller that wires a command runner runs checks only from a record whose
confirmation verifies: an agent can write a record found by a path.
The ladder for machine evidence, weakest first: the agent's own words, tool result, system entry, system of record.
A person's judgment is its own kind: only a person's judgment reaches it, and it reaches no machine grade.
Standard library only; no network.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from .commitment import Commitment, Criterion
from .drift import FAITHFUL, decide_value
from .evidence import follow_file, run_check, same, value_in
from .grades import GRADES, JUDGMENT, OWN_WORDS, grade_in_text
from .receipt import WHOLE_TERM, Evidence, Receipt, TermLine, load_terms

__all__ = ["GRADES", "LADDER", "JUDGMENT", "OWN_WORDS", "MET", "SHORT", "DIFFERS", "UNGRADED", "AFTER", "GradeLine",
           "agreed_grade", "reaches", "check_grades"]

LADDER = (OWN_WORDS, "tool result", "system entry", "system of record")
TOOL_RESULT = "tool result"
MET, SHORT, DIFFERS, UNGRADED = "met", "short", "differs", "no agreed grade"
AFTER = "measured after this write"  # the hook's: a check on the file the call writes is read after it (ASAG-341)

Follower = Callable[[Evidence], Optional[str]]


@dataclass(frozen=True)
class GradeLine:
    """One criterion at one hop: the grade agreed, the grade code found, and what that makes it."""
    commitment_id: str
    field: str
    agreed: Optional[str]
    found: Optional[str]
    status: str
    reason: str
    measured: Any = None

    def to_dict(self) -> Dict[str, Any]:
        return {"commitment_id": self.commitment_id, "field": self.field, "agreed": self.agreed,
                "found": self.found, "status": self.status, "reason": self.reason, "measured": self.measured}


def agreed_grade(criterion: Criterion) -> Optional[str]:
    """The criterion's agreed grade: its `grade` field, or the grade its text opens with; None when neither."""
    return criterion.grade or grade_in_text(criterion.text)


def reaches(found: Optional[str], agreed: str) -> bool:
    """Whether evidence of grade `found` reaches the agreed grade."""
    if found is None:
        return False
    if agreed == OWN_WORDS:
        return True
    if agreed == JUDGMENT or found == JUDGMENT:
        return found == agreed
    return LADDER.index(found) >= LADDER.index(agreed)


def _norm(text: Any) -> str:
    return " ".join(str(text).split()).casefold()




def _follow(ev: Evidence, followers: Dict[str, Follower], root: Optional[str]) -> Tuple[Optional[str], Optional[str], str]:
    """The text a pointer leads to, the highest grade that route can stand behind, and a note."""
    fn = followers.get(ev.grade)
    if fn is not None:
        try:
            text = fn(ev)
        except Exception as e:  # the caller's follower: a failure is a pointer that cannot be followed
            return None, None, f"the follower for {ev.grade} failed ({type(e).__name__})"
        return (text if isinstance(text, str) else None), ev.grade, ""
    if ev.grade == JUDGMENT:
        return None, None, "a person's judgment is followed only through a follower the caller registers for it"
    text = follow_file(root, ev.pointer)
    note = "" if ev.grade == TOOL_RESULT else \
        f"; a file under the root reaches at most a tool result (register a follower for {ev.grade})"
    return text, TOOL_RESULT, note


def _agreed_unit(c: Commitment, field: Optional[str]) -> Optional[str]:
    """The currency the record carries for this field: the `unit` of the limit whose carried key is the field
    (`commitment._bound` keeps a unit beside the bound; `drift._unit` compares it on typed values). None when the
    record carries none for the field, so the grade reads as before (ASAG-338 milestone 3, finding of 2026-12-09)."""
    limit = c.limit if isinstance(c.limit, dict) else {}
    carried = c.carried_by if isinstance(c.carried_by, dict) else {}
    for dim, bound in limit.items():
        if isinstance(bound, dict) and bound.get("unit") and carried.get(f"limit.{dim}") == field:
            return str(bound["unit"])
    return None


def _from_evidence(c: Commitment, crit: Criterion, line: Optional[TermLine], followers: Dict[str, Follower],
                   root: Optional[str]) -> Tuple[Optional[str], str]:
    """The grade code can stand behind from the hop's own entry and its evidence, with the reason."""
    machine = crit.verification == "machine_checkable"
    value = line.value if line is not None else None
    ev = line.evidence if line is not None else None
    if line is None or (machine and value is None):
        return None, "no entry for this criterion at this hop"
    if ev is None:
        if machine:
            return OWN_WORDS, "the delivery declares the value, with no evidence code can follow"
        return None, "no evidence of who judged it, where and when"
    self_judged = _norm(ev.judged_by) in {_norm(c.obligor)} | ({_norm(line.ran_by)} if line.ran_by else set())
    if ev.grade == OWN_WORDS:
        return OWN_WORDS, f"the evidence is the agent's own words ({ev.pointer})"
    if self_judged:
        return OWN_WORDS, f"judged by the agent that ran it or owes it ({ev.judged_by}), so it counts as its own words"
    text, cap, note = _follow(ev, followers, root)
    if text is None:
        return OWN_WORDS, (f"the pointer {ev.pointer} cannot be followed by code" + (f": {note}" if note else "")
                           + ", so it counts as the agent's own words")
    if ev.grade == JUDGMENT:
        if _norm(ev.judged_by) not in _norm(text):
            return OWN_WORDS, f"{ev.pointer} does not name the judge {ev.judged_by}, so it counts as the agent's own words"
        return JUDGMENT, f"judged by {ev.judged_by}, named at {ev.pointer}"
    if machine:
        if not value_in(text, value, key=crit.field, unit=_agreed_unit(c, crit.field)):
            return OWN_WORDS, f"the value {value!r} is not in the evidence at {ev.pointer}, so it counts as the agent's own words"
    return cap, f"{ev.grade} at {ev.pointer}, followed by code" + (", the value in it" if machine else "") + note


def _grade(c: Commitment, crit: Criterion, line: Optional[TermLine], *, root: Optional[str],
           followers: Dict[str, Follower], run_command: Any) -> GradeLine:
    path = f"acceptance_criteria.{crit.criterion_id}"
    agreed = agreed_grade(crit)
    if agreed is None:
        return GradeLine(c.commitment_id, path, None, None, UNGRADED,
                         "the record agrees no grade for this criterion, so code checks none")
    if crit.check is not None:
        m = run_check(crit.check, root=root, run_command=run_command)
        if m.ran:
            f = decide_value(c, path, m.value)
            if f.drift_class in FAITHFUL:
                declared = line.value if line is not None else None
                said = "" if declared is None or same(declared, m.value) else \
                    f"; the delivery declared {declared!r}, and code measured {m.value!r}"
                status = MET if reaches(TOOL_RESULT, agreed) else SHORT
                return GradeLine(c.commitment_id, path, agreed, TOOL_RESULT, status,
                                 f"re-measured by code: {m.reason}{said}", m.value)
            if f.drift_class is not None:
                return GradeLine(c.commitment_id, path, agreed, TOOL_RESULT, DIFFERS,
                                 f"re-measured by code: {m.reason}; {f.drift_class}: {f.reason}", m.value)
            why = f"the record's check measured {m.value!r} and tier 1 left it undecided: {f.reason}"
        else:
            why = f"the record's check did not run: {m.reason}"
        found, _ = _from_evidence(c, crit, line, followers, root)
        found = OWN_WORDS if found is not None else None
        return GradeLine(c.commitment_id, path, agreed, found, SHORT,
                         f"{why}; the delivery's own evidence does not stand in for the agreed check")
    found, why = _from_evidence(c, crit, line, followers, root)
    status = MET if reaches(found, agreed) else SHORT
    if status == SHORT:
        why = f"{why}; below the agreed grade ({agreed})"
    return GradeLine(c.commitment_id, path, agreed, found, status, why)


def check_grades(record: Any, receipt: Receipt, *, root: Optional[str] = None,
                 followers: Optional[Mapping[str, Follower]] = None, run_command: Any = None) -> Tuple[GradeLine, ...]:
    """One grade line per owed criterion on the receipt, read against `record` (the record the receipt was read
    against). `root`: the folder a check's paths and an evidence pointer are read under (none: nothing is read).
    `followers`: grade -> `follow(evidence) -> text or None`, the caller's route to a system it trusts for that
    grade; the only way to reach a system entry, a system of record or a person's judgment. Without one, a pointer is
    read as a file under root and reaches at most a tool result. `run_command(argv, cwd, timeout) -> exit code`: the
    caller's runner for `command_exit`."""
    terms = {c.commitment_id: c for c in load_terms(record)}
    routes: Dict[str, Follower] = dict(followers or {})
    bad = sorted(str(g) for g in routes if g not in GRADES or g == OWN_WORDS)
    if bad:
        raise ValueError(f"followers for grades not known or not followable: {', '.join(bad)}")
    by_field = {(x.commitment_id, x.field): x for x in receipt.lines}
    out: List[GradeLine] = []
    seen = set()
    for x in receipt.lines:
        c = terms.get(x.commitment_id)
        if c is None or x.commitment_id in seen and x.field == WHOLE_TERM:
            continue
        if x.field == WHOLE_TERM:  # a term the hop never named: each of its criteria has no entry
            seen.add(x.commitment_id)
            for crit in c.acceptance_criteria:
                out.append(_grade(c, crit, None, root=root, followers=routes, run_command=run_command))
            continue
        head, _, tail = x.field.partition(".")
        crit = c.criterion(tail) if head == "acceptance_criteria" else None
        if crit is not None:
            out.append(_grade(c, crit, by_field[(x.commitment_id, x.field)], root=root, followers=routes,
                              run_command=run_command))
    return tuple(out)
