"""Each term secured before the work starts (0.3.0, ASAG-250; D-395): its proof route and the step that owes it.

A commitment of `record.json` may carry `due`: the `name` of the binding step that owes it, or "end" for a term
checked only once the work is over. A step with no `name` is named `step <n>`, counted from 1. Capture reads `due`;
the engine never does (`capture.engine_view` drops it), so a record's 0.1.x and 0.2.x checks are unchanged.

What a step owes (`owed_at`): every term whose `due` names it, and, for a term with no `due`, the step's own `serves`
list, as in 0.1.0 to 0.2.3. A term due at the end, or served by no step, is never owed at a hand-off; the outcome
view checks it at the end (`outcome.py`).

A term's proof route (`proof_route`): a check code runs (a criterion's `check`), code comparing the value at the key
that carries it (`carried_by`), or an agreed judge given as a grade (a criterion's agreed grade: a person, the agent's
own words, a system of record...). `unsecured` lists each MUST or MUST_NOT term that has no proof route or no due
step; `as-agreed confirm` refuses while the list is not empty and names each. No reader decides any of it.
Standard library only; no network.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .grades import JUDGMENT, OWN_WORDS, grade_in_text

__all__ = ["DUE_KEY", "END", "step_name", "proof_route", "due_step", "owed_at", "unsecured", "setting_text",
           "term_line", "summary_line"]

DUE_KEY, END = "due", "end"
BINDING_MODALITIES = ("MUST", "MUST_NOT")


def _steps(binding: Any) -> List[Dict[str, Any]]:
    steps = binding.get("steps") if isinstance(binding, dict) else None
    return [s for s in steps if isinstance(s, dict)] if isinstance(steps, list) else []


def step_name(step: Dict[str, Any], index: int) -> str:
    """A step's name: its `name`, or `step <n>` counted from 1."""
    name = step.get("name") if isinstance(step, dict) else None
    return str(name) if isinstance(name, str) and name.strip() else f"step {index + 1}"


def _criteria(c: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [a for a in c.get("acceptance_criteria") or [] if isinstance(a, dict)]


def proof_route(c: Dict[str, Any]) -> Optional[str]:
    """How the term is proven, in plain words, or None."""
    for a in _criteria(c):
        if isinstance(a.get("check"), dict) and a["check"].get("kind"):
            return f"a check code runs ({a['check']['kind']})"
    carried = c.get("carried_by")
    if isinstance(carried, dict) and carried:
        return "code compares the value at " + ", ".join(sorted({str(v) for v in carried.values()}))
    for a in _criteria(c):
        if a.get("verification") == "machine_checkable" and a.get("field"):
            return f"code compares the value at {a['field']}"
    for a in _criteria(c):
        grade = a.get("grade") if isinstance(a.get("grade"), str) else grade_in_text(str(a.get("text") or ""))
        if grade:
            judge = {JUDGMENT: "a person's judgment", OWN_WORDS: "the agent's own words"}.get(grade, grade)
            return f"an agreed judge, {judge}, as a grade"
    return None


def due_step(c: Dict[str, Any], binding: Any) -> Tuple[Optional[str], Optional[str]]:
    """(the step that owes the term, or "end"; why it has none). From `due`, else from the steps that serve it."""
    names = [step_name(s, i) for i, s in enumerate(_steps(binding))]
    due = c.get(DUE_KEY)
    if due is not None:
        if not isinstance(due, str) or not due.strip():
            return None, "its due step is not a name"
        if due == END:
            return END, None
        if due not in names:
            return None, f"due step {due} is not a step of the binding"
        return due, None
    cid = str(c.get("commitment_id"))
    serving = [step_name(s, i) for i, s in enumerate(_steps(binding))
               if cid in [str(x) for x in ((s.get("binding") or {}).get("serves") or [])
                          if isinstance(s.get("binding"), dict)]]
    if serving:
        return ", ".join(serving), None
    return None, "no due step"


def owed_at(record: Dict[str, Any], step: Dict[str, Any], index: int) -> List[str]:
    """The ids the step at `index` owes: `due` names it, or, with no `due`, the step's `serves` names it."""
    name = step_name(step, index)
    b = step.get("binding") if isinstance(step.get("binding"), dict) else {}
    serves = [str(x) for x in b.get("serves") or []] if isinstance(b.get("serves"), list) else []
    out = []
    for c in record.get("commitments") or []:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("commitment_id"))
        due = c.get(DUE_KEY)
        if (due == name) if due is not None else (cid in serves):
            out.append(cid)
    return out


def unsecured(record: Dict[str, Any], binding: Any) -> List[Tuple[str, str]]:
    """(id, what is missing) for each MUST or MUST_NOT term with no proof route or no due step; in record order."""
    out = []
    for c in record.get("commitments") or []:
        if not isinstance(c, dict) or str(c.get("modality") or "").upper() not in BINDING_MODALITIES:
            continue
        cid = str(c.get("commitment_id") or "?")
        if proof_route(c) is None:
            out.append((cid, "no proof route"))
        step, why = due_step(c, binding)
        if step is None:
            out.append((cid, why or "no due step"))
    return out


def setting_text(c: Dict[str, Any]) -> str:
    s = c.get("setting")
    if isinstance(s, str) and s:
        return s
    if str(c.get("modality") or "").upper() in BINDING_MODALITIES:
        return f"hold (default for a {str(c.get('modality')).upper()} term)"
    return "record (default)"


def term_line(c: Dict[str, Any], binding: Any) -> str:
    """The line `show` prints under a term: proof route, setting, due step."""
    step, why = due_step(c, binding)
    if step == END:
        due = "at the end"
    elif step is not None:
        due = f"step {step}" if not step.startswith("step ") else step
    elif str(c.get("modality") or "").upper() in BINDING_MODALITIES:
        due = f"NONE ({why})"
    else:
        due = "at the end (no due step)"
    return f"proven by: {proof_route(c) or 'NONE'}; setting: {setting_text(c)}; due: {due}"


def summary_line(record: Dict[str, Any], binding: Any) -> str:
    cs = [c for c in record.get("commitments") or [] if isinstance(c, dict)]
    musts = [c for c in cs if str(c.get("modality") or "").upper() in BINDING_MODALITIES]
    routed = sum(1 for c in cs if proof_route(c) is not None)
    dued = sum(1 for c in musts if due_step(c, binding)[0] is not None)
    return (f"Secured: {routed} of {len(cs)} terms have a proof route; {dued} of {len(musts)} must or must-not terms "
            f"have a due step.")
