"""Each term secured before the work starts (0.3.0, ASAG-250; D-395): its proof route and the step that owes it.

A commitment of `record.json` may carry `due`: the `name` of the binding step that owes it, or "end" for a term
checked only once the work is over. A step with no `name` is named `step <n>`, counted from 1. Capture reads `due`;
the engine never does (`capture.engine_view` drops it), so a record's 0.1.x and 0.2.x checks are unchanged.

What a step owes (`owed_at`): every term whose `due` names it, and, for a term with no `due`, the step's own `serves`
list, as in 0.1.0 to 0.2.3. A term due at the end, or served by no step, is compared by value at the end, the same
compare as at a named step (D-398, ASAG-262): when it has a key that carries its value (`carried_by`), it is owed at
each hand-off whose delivery holds that key, and at the binding's last step when no hand-off delivered it yet, so a
lost must term holds before the effect. A hand-off that does not carry the key does not owe it. A term due at the end
with no carried key is checked at the end by its criterion's `check` (`outcome.py`).

A term's proof route (`proof_route`): a check code runs (a criterion's `check`), code comparing the value at the key
that carries it (`carried_by`), or an agreed judge given as a grade (a criterion's agreed grade: a person, the agent's
own words, a system of record...). `unsecured` lists each MUST or MUST_NOT term that has no proof route or no due
step; `as-agreed confirm` refuses while the list is not empty and names each. No reader decides any of it.
Standard library only; no network.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import os

from .grades import JUDGMENT, OWN_WORDS, grade_in_text

__all__ = ["complete", "missing_lines", "filled_lines", "JUDGE_AT_END", "DUE_KEY", "END", "step_name", "carried_keys", "field_keys", "hop_view", "STICKY", "proof_route", "plain_route", "ROWS_ON_FILE", "ROW_CHECKS", "due_step", "owed_at", "unsecured",
           "setting_text", "term_lines", "summary_line", "refusal_text", "LABELS",
           "HANDOFF_TOOLS", "tool_matches", "anchored", "STEP_KEYS", "STEP_BINDING_KEYS", "BINDING_KEYS", "shadows"]

DUE_KEY, END = "due", "end"
BINDING_MODALITIES = ("MUST", "MUST_NOT")

# Claude Code's tool that hands work to a subagent: named Task before, Agent now; a step names either (ASAG-301).
# Here so `show` can prove shadowing against the same match the hook makes (ASAG-443); hook.py reads this tuple.
HANDOFF_TOOLS = ("Task", "Agent")


def tool_matches(tool: str, pattern: str) -> bool:
    """Whether a call's tool name is a step's `tool` pattern (hook.py's finder; ASAG-443): shell-style on the name,
    and the hand-off tools match each other — a call of either is a hand-off whatever the step names."""
    import fnmatch
    if tool in HANDOFF_TOOLS and pattern in HANDOFF_TOOLS:
        return True
    return fnmatch.fnmatchcase(tool, pattern)


def anchored(pattern: str, root: str) -> str:
    """A binding path as the hook compares it (ASAG-438; moved here from hook.py, ASAG-443, so `show` proves
    shadowing against the same comparison): an absolute or */-led pattern as written, any other relative pattern read
    from the project folder, the way the hook reads a call's file path. The root joins in escaped (ASAG-438, review
    1): a folder named on fnmatch's own account (`app [v2]`) matches literally."""
    import glob
    if os.path.isabs(pattern) or pattern.startswith(("*/", "**/")):
        return pattern
    return os.path.normpath(os.path.join(glob.escape(root), pattern))


# The keys the engine reads on each part of the binding (ASAG-443); a key outside these gives it no effect, and
# `show` says so. A step's keys hook.py reads (the finder, the delivery, the end-of-turn finder) and step_name
# names; the step's own binding's keys are the ones due.Due checks (KEYS); the binding's own keys hook.py reads
# (the finder, the baseline).
STEP_KEYS = ("name", "tool", "path", "json", "binding")
STEP_BINDING_KEYS = ("serves", "kind", "author", "recipient")
BINDING_KEYS = ("steps", "baseline_minutes")


def shadows(steps: List[Dict[str, Any]], root: Optional[str] = None) -> List[Tuple[int, int]]:
    """(earlier, later), counted from 0, for each step an earlier step provably shadows (ASAG-443): the hook's finder
    reads the steps in order and the first match takes the call, so a shadowed step's check never runs. Proved only
    where it is sure: the same tool — equal patterns, the hand-off pair, or the catch-all `*` — and a path the
    earlier step covers: no path at all (it takes every call of its tool), or the very same pattern, anchored when
    the root is known. Two wildcards are not compared: which fnmatch pattern covers which is not proved here, so no
    step is marked on it. A step whose path can never match a project file (`dead_path_why`) neither shadows nor is
    marked: it keeps its dead mark, and it takes no call for another step to lose."""
    out: List[Tuple[int, int]] = []
    takers: List[Tuple[int, str, Optional[str]]] = []  # (index, tool pattern, path pattern; None takes every call)
    for i, s in enumerate(steps):
        if not isinstance(s, dict):
            continue
        tool = str(s.get("tool", ""))
        raw = s.get("path")
        if not tool or dead_path_why(raw, root):  # no tool pattern matches no call; a dead step takes no call
            continue
        mine = None if not raw else (anchored(str(raw), root) if root else str(raw))  # the finder's own test: no path
        for j, ttool, theirs in takers:
            same_tool = ttool == tool or ttool == "*" or (ttool in HANDOFF_TOOLS and tool in HANDOFF_TOOLS)
            if same_tool and (theirs is None or (mine is not None and mine == theirs)):
                out.append((j, i))
                break
        takers.append((i, tool, mine))
    return out


def _steps(binding: Any) -> List[Dict[str, Any]]:
    steps = binding.get("steps") if isinstance(binding, dict) else None
    return [s for s in steps if isinstance(s, dict)] if isinstance(steps, list) else []


def step_name(step: Dict[str, Any], index: int) -> str:
    """A step's name: its `name`, or `step <n>` counted from 1."""
    name = step.get("name") if isinstance(step, dict) else None
    return str(name) if isinstance(name, str) and name.strip() else f"step {index + 1}"


def _criteria(c: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [a for a in c.get("acceptance_criteria") or [] if isinstance(a, dict)]


def carried_keys(c: Dict[str, Any]) -> List[str]:
    """The output keys that carry the term's value: `carried_by` as a mapping of field to key, or as the list of
    `{field, key}` that `commitment.py` writes (ASAG-261)."""
    carried = c.get("carried_by")
    if isinstance(carried, dict):
        keys = [str(v) for v in carried.values() if v]
    elif isinstance(carried, list):
        keys = [str(e["key"]) for e in carried if isinstance(e, dict) and e.get("key")]
    else:
        keys = []
    return sorted(set(keys))


def proof_route(c: Dict[str, Any]) -> Optional[str]:
    """How the term is proven, in plain words, or None."""
    for a in _criteria(c):
        if isinstance(a.get("check"), dict) and a["check"].get("kind"):
            return f"a check code runs ({a['check']['kind']})"
    if carried_keys(c):
        return "code compares the value at " + ", ".join(carried_keys(c))
    for a in _criteria(c):
        if a.get("verification") == "machine_checkable" and a.get("field"):
            return f"code compares the value at {a['field']}"
    for a in _criteria(c):
        grade = a.get("grade") if isinstance(a.get("grade"), str) else grade_in_text(str(a.get("text") or ""))
        if grade:
            judge = {JUDGMENT: "a person's judgment", OWN_WORDS: "the agent's own words"}.get(grade, grade)
            return f"an agreed judge, {judge}, as a grade"
    return None


ROW_CHECKS = ("row_count", "line_count", "count_matches")
ROWS_ON_FILE = "a count of rows is proven on the file you deliver: add a row_count check on it"


def _counts_rows(c: Dict[str, Any]) -> bool:
    """The term has a limit whose `unit` is "rows" (ASAG-344)."""
    limit = c.get("limit") if isinstance(c.get("limit"), dict) else {}
    return any(isinstance(v, dict) and v.get("unit") == "rows" for v in limit.values())


def _counted_on_file(c: Dict[str, Any]) -> bool:
    return any(isinstance(a.get("check"), dict) and a["check"].get("kind") in ROW_CHECKS for a in _criteria(c))


def _written_by(c: Dict[str, Any], binding: Any) -> List[str]:
    """The paths the binding's steps that serve the term write, as the person reads them (`*/` dropped)."""
    cid = str(c.get("commitment_id"))
    out = []
    for s in _steps(binding):
        b = s.get("binding") if isinstance(s.get("binding"), dict) else {}
        if cid in [str(x) for x in (b.get("serves") or []) if isinstance(b.get("serves"), list)] \
                and isinstance(s.get("path"), str) and s["path"].strip():
            p = s["path"].strip()
            p = p[2:] if p.startswith("*/") else p
            if p not in out:
                out.append(p)
    return out


def plain_route(c: Dict[str, Any], binding: Any = None) -> Optional[str]:
    """The proof route as the person reads it (ASAG-251, section 0). With the binding, a carried route names the
    file the step that serves the term writes (ASAG-344)."""
    for a in _criteria(c):
        chk = a.get("check")
        if isinstance(chk, dict) and chk.get("kind"):
            if chk["kind"] == "path_exists" and chk.get("path"):
                return f"code checks that {chk['path']} exists"
            if chk["kind"] == "row_count" and chk.get("path"):
                return f"code counts the rows of {chk['path']}"
            if chk["kind"] in ("line_count", "count_matches") and chk.get("path"):
                return f"code counts the lines in {chk['path']}"
            return f"a check code runs ({chk['kind']})"
    paths = _written_by(c, binding) if carried_keys(c) else []
    if paths:
        where = f"{paths[0]}, a file" if len(paths) == 1 else f"{', '.join(paths[:-1])} or {paths[-1]}, files"
        return f"code compares the value of {', '.join(carried_keys(c))} in {where} the agent writes, with the agreed one"
    if carried_keys(c) or any(a.get("verification") == "machine_checkable" and a.get("field")
                                                       for a in _criteria(c)):
        return "code compares the value the step delivers with the agreed one"
    for a in _criteria(c):
        grade = a.get("grade") if isinstance(a.get("grade"), str) else grade_in_text(str(a.get("text") or ""))
        if grade == JUDGMENT:
            return "you decide, at the end; the page will ask you"
        if grade == OWN_WORDS:
            return "the agent's own words (stated, not checked by code)"
        if grade:
            return grade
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


def _served(record: Dict[str, Any], binding: Any) -> set:
    return {str(x) for s in _steps(binding) if isinstance(s.get("binding"), dict)
            and isinstance(s["binding"].get("serves"), list) for x in s["binding"]["serves"]}


NOTED = "noted_only"  # the hop view's ids owed only because their key arrives at a step that does not serve them (ASAG-323)
STICKY = False  # arm B of ASAG-262 (D-400): a key that arrived at an earlier hand-off and is missing now is a loss


def field_keys(c: Dict[str, Any]) -> Dict[str, str]:
    """Each field the engine compares by a key, mapped to that key: `carried_by` in either form, and each
    machine-checkable criterion with no `check` by its `field`."""
    carried = c.get("carried_by")
    out: Dict[str, str] = {}
    if isinstance(carried, dict):
        out.update({str(f): str(k) for f, k in carried.items() if k})
    elif isinstance(carried, list):
        out.update({str(e["field"]): str(e["key"]) for e in carried
                    if isinstance(e, dict) and e.get("field") and e.get("key")})
    for a in _criteria(c):
        if (a.get("verification") == "machine_checkable" and a.get("field") and a.get("criterion_id")
                and not isinstance(a.get("check"), dict)):  # a criterion with a check is proven by it, at the end
            out[f"acceptance_criteria.{a['criterion_id']}"] = str(a["field"])
    return out


def _only(c: Dict[str, Any], keys: set) -> Dict[str, Any]:
    """The term as the engine reads it at one hand-off: compared only on `keys`."""
    v = dict(c)
    if c.get("carried_by"):
        carried = {f: k for f, k in field_keys(c).items() if not f.startswith("acceptance_criteria.")}
        v["carried_by"] = {f: k for f, k in carried.items() if k in keys}
        for f in (f for f, k in carried.items() if k not in keys):  # a field whose key did not arrive: not read here
            head, _, tail = f.partition(".")
            if tail and isinstance(v.get(head), dict):
                v[head] = {x: y for x, y in v[head].items() if x != tail} or None
            elif not tail:
                v.pop(head, None)
    v["acceptance_criteria"] = [a for a in _criteria(c) if a.get("verification") != "machine_checkable"
                                or str(a.get("field")) in keys]
    return v


def _arrives(outputs: Any, key: str) -> bool:
    """The key holds a value in the delivery: in a mapping, or in at least one row of a list result (ASAG-310)."""
    from .drift import MISSING, Rows, get_rows
    v = get_rows(outputs, key)
    return any(x is not MISSING for x in v) if isinstance(v, Rows) else v is not MISSING


def hop_view(record: Dict[str, Any], step: Dict[str, Any], index: int, *, outputs: Optional[Dict[str, Any]] = None,
             last: bool = False, arrived: Any = (), binding: Any = None) -> Tuple[List[str], Dict[str, Any]]:
    """(the ids the step at `index` owes, the record as this hand-off is checked against it).

    A step owes each term whose `due` names it, or, with no `due`, that its `serves` names: in full, as in 0.3.0.
    With `outputs` (the step's delivery), a term due at the end, or served by no step of `binding`, or, at a result
    step (`takes_effect`), served by another step, that has a key (D-398, D-400; ASAG-323; such a term is listed in
    the view's `NOTED`: its break is written on the receipt, never asked or held, as the step's own value under the
    key, a subtotal, may be correct):
    - at a hand-off whose delivery holds some of its keys, it is owed and compared on those keys only (ASAG-269);
    - with `STICKY`, also on each key an earlier hand-off delivered that is missing now: a loss;
    - at the binding's `last` step, a term no hand-off delivered yet is owed in full, so a lost must term holds
      before the effect.
    `arrived`: what earlier hand-offs of this task delivered, as ids or (id, key) pairs."""
    from .drift import MISSING, get_path
    name = step_name(step, index)
    b = step.get("binding") if isinstance(step.get("binding"), dict) else {}
    serves = [str(x) for x in b.get("serves") or []] if isinstance(b.get("serves"), list) else []
    served = _served(record, binding) | set(serves)
    # ASAG-323: a result (`takes_effect`) that carries the key of a term a later step serves is compared on that key
    # where it is written, so a break shows at the step that made it, not at the step its result feeds
    result = b.get("kind") == "takes_effect"
    seen = {x if isinstance(x, str) else str(x[0]) for x in arrived}
    seen_keys = {(str(x[0]), str(x[1])) for x in arrived if not isinstance(x, str)}
    owed, view = [], dict(record)
    noted: List[str] = []
    terms = []
    for c in record.get("commitments") or []:
        if not isinstance(c, dict):
            terms.append(c)
            continue
        cid = str(c.get("commitment_id"))
        due = c.get(DUE_KEY)
        keys = set(field_keys(c).values())
        if (due == name) if due is not None else (cid in serves):
            owed.append(cid)
        elif outputs is not None and (due == END or (due is None and cid not in served)) and keys:
            here = {k for k in keys if _arrives(outputs, k)}
            gone = {k for k in keys - here if (cid, k) in seen_keys} if STICKY else set()
            if here or gone:
                owed.append(cid)
                c = _only(c, here | gone)
            elif last and cid not in seen:
                owed.append(cid)
        elif outputs is not None and result and due is None and keys:  # served by another step: its keys that arrive
            here = {k for k in keys if _arrives(outputs, k)}
            if here:
                owed.append(cid)
                noted.append(cid)
                c = _only(c, here)
        terms.append(c)
    view["commitments"] = terms
    if noted:  # written on the receipt only: never asked or held at this step (review of ASAG-323, finding 1)
        view[NOTED] = noted
    return owed, view


def owed_at(record: Dict[str, Any], step: Dict[str, Any], index: int, *, outputs: Optional[Dict[str, Any]] = None,
            last: bool = False, arrived: Any = (), binding: Any = None) -> List[str]:
    """The ids the step at `index` owes (`hop_view`)."""
    return hop_view(record, step, index, outputs=outputs, last=last, arrived=arrived, binding=binding)[0]


UNREADABLE = "code cannot read it"


def unreadable(c: Dict[str, Any]) -> Optional[str]:
    """Why the engine cannot read the term, or None (ASAG-317: a record confirmed is a record the hook can check)."""
    from .commitment import Commitment
    try:
        Commitment.from_mapping({k: v for k, v in c.items() if k not in ("said", DUE_KEY)})
    except (ValueError, TypeError, KeyError) as e:
        return " ".join(str(e).split())
    return None


DEAD_STEP = "its step's path can never match a project file, so no call is checked there"  # ASAG-438
DEAD_STEP_OUTSIDE = "its step's path lies outside the project, so no file written in the project can match it"


def dead_path_why(pattern: Any, root: Optional[str] = None) -> Optional[str]:
    """Why a binding step's path can never match a project file (ASAG-438), or None: `"..."` — the pattern holds
    `...`, which fnmatch reads as a literal name no project file carries, and no call ever matches; `"outside"` —
    with the project root known, the pattern resolves outside the root (ASAG-443): an absolute path outside it, or a
    relative one that climbs out (`../elsewhere/…`), read from the root the way the hook reads it. There the hook
    still matches a call that names that exact path, but no file written inside the project can ever prove the term
    (review 3). A `*/`-led pattern is not judged here: it can still match files in the project, and files outside it
    too; with no root an absolute or climbing path is not judged either."""
    p = str(pattern or "").strip()
    if not p:
        return None
    if "..." in p:
        return "..."
    if not root:
        return None
    base = os.path.normpath(os.path.abspath(root))
    if os.path.isabs(p):
        resolved = os.path.normpath(p)
    elif p.startswith(("*/", "**/")):
        return None
    else:
        resolved = os.path.normpath(os.path.join(base, p))
    try:
        outside = os.path.commonpath([base, resolved]) != base
    except ValueError:  # different drives: never the same tree
        outside = True
    return "outside" if outside else None


def _owing_steps(c: Dict[str, Any], binding: Any) -> List[Dict[str, Any]]:
    """The steps that owe the term: the one its `due` names, else every step that serves it (ASAG-438)."""
    steps = _steps(binding)
    due = c.get(DUE_KEY)
    if due is not None:
        name = due if isinstance(due, str) else ""
        return [s for i, s in enumerate(steps) if step_name(s, i) == name]
    cid = str(c.get("commitment_id"))
    return [s for s in steps
            if cid in [str(x) for x in ((s.get("binding") or {}).get("serves") or [])
                       if isinstance(s.get("binding"), dict)]]


def unsecured(record: Dict[str, Any], binding: Any, root: Optional[str] = None) -> List[Tuple[str, str]]:
    """(id, what is missing) for each term the engine cannot read, and each MUST or MUST_NOT term with no proof
    route, no due step, or only steps whose path can never match a project file (ASAG-438); in record order."""
    out = []
    for c in record.get("commitments") or []:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("commitment_id") or "?")
        why = unreadable(c)
        if why:
            out.append((cid, f"{UNREADABLE}: {why}"))
        if str(c.get("modality") or "").upper() not in BINDING_MODALITIES:
            continue
        if proof_route(c) is None:
            out.append((cid, "no proof route"))
        elif _counts_rows(c) and not _counted_on_file(c):  # a carried key restates a count; the file proves it
            out.append((cid, ROWS_ON_FILE))
        step, why = due_step(c, binding)
        if step is None:
            out.append((cid, why or "no due step"))
        elif step != END:
            owing = _owing_steps(c, binding)
            whys = [dead_path_why(s.get("path"), root) for s in owing]
            if owing and all(whys):
                out.append((cid, DEAD_STEP_OUTSIDE if "outside" in whys else DEAD_STEP))
    return out


SETTING_WORDS = {"hold": "stop before the act", "ask": "ask you first", "record": "write it down and go on"}
LABELS = ("Proven by:", "Owed by:", "If lost:")


def setting_text(c: Dict[str, Any]) -> str:
    """The term's setting as the person reads it; the default named as such (D-263)."""
    s = c.get("setting")
    if isinstance(s, str) and s in SETTING_WORDS:
        return SETTING_WORDS[s]
    return "the mode decides (Watch by default: write it down and go on)"


def _modality(c: Dict[str, Any]) -> str:
    return str(c.get("modality") or "").upper().replace("_", " ")


def owed_text(c: Dict[str, Any], binding: Any) -> str:
    step, why = due_step(c, binding)
    if step == END or (step is None and str(c.get("modality") or "").upper() not in BINDING_MODALITIES):
        if carried_keys(c):
            return "the end: compared where a step delivers it, and at the last step at the latest"
        return "checked once, at the end (not at each hand-off)"
    if step is None:
        return f"NONE: {why}"
    return step if step.startswith("step ") else f"the step {step}"


def term_lines(c: Dict[str, Any], binding: Any, esc: Any = str) -> List[str]:
    """The three lines `show` prints under a term (ASAG-251, section 1.2): proof route, due step, setting. `esc` is
    applied to the record's text only, never to the layout."""
    parts = (plain_route(c, binding) or "NONE: no proof route", owed_text(c, binding), setting_text(c))
    return [f"        {label:<11} {esc(text)}" for label, text in zip(LABELS, parts)]


def summary_line(record: Dict[str, Any], binding: Any, root: Optional[str] = None) -> str:
    cs = [c for c in record.get("commitments") or [] if isinstance(c, dict)]
    u = len({cid for cid, _ in unsecured(record, binding, root=root)})
    if u:
        return f"{u} of {len(cs)} terms are not secured yet, so the list cannot be confirmed."
    return f"All {len(cs)} terms are secured: each one says how it is proven and which step owes it."


def refusal_text(record: Dict[str, Any], binding: Any, esc: Any = str, root: Optional[str] = None) -> str:
    """What `confirm` says in place of the question when a must or must-not term is not secured (section 1.4)."""
    missing: Dict[str, List[str]] = {}
    for cid, what in unsecured(record, binding, root=root):
        missing.setdefault(cid, []).append(what)
    cs = [c for c in record.get("commitments") or [] if isinstance(c, dict)]
    out = [summary_line(record, binding, root=root), ""]  # root: a dead step reads not secured here too (ASAG-438, review 2)
    for i, c in enumerate(cs, 1):
        cid = str(c.get("commitment_id") or "?")
        if cid not in missing:
            continue
        out.append(f" {i}. {esc(_modality(c))}  {esc(c.get('act') or cid)} ({esc(cid)})")
        for what in missing[cid]:
            if what.startswith(UNREADABLE):
                out += [f"        Missing: a form code can read ({esc(what)}).",
                        "        " + ONE_BOUND]
            elif what == ROWS_ON_FILE:
                out += [f"        Missing: {ROWS_ON_FILE}.",
                        '        For example: "check": {"kind": "row_count", "path": "results/feeds.csv"}, due at the end.']
            elif what == "no proof route":
                out += ["        Missing: how it is proven.",
                        "        Add one: a check code can run (for example, \"every row has a date\"),",
                        "        or who judges it (\"I decide at the end\", or \"the agent's own words\")."]
            elif what in (DEAD_STEP, DEAD_STEP_OUTSIDE):
                out += [f"        Missing: a step whose path can match the file ({esc(what)}).",
                        '        Write the path relative to the project folder ("results/feeds.csv"),',
                        '        or with "*/" before it, which matches at any depth.']
            else:
                out += [f"        Missing: the step that owes it ({esc(what)}).",
                        "        Name the step that must deliver it, or say \"at the end\":",
                        "        then it is checked when the work is done, or where a step delivers its value."]
        out.append("")
    out.append(f"Nothing is confirmed. Fix the {len(missing)} terms above, then run as-agreed confirm again.")
    return "\n".join(out)


JUDGE_AT_END = "you judge at the end"
TYPED_REFUSED = ("the confirm refuses it: it has a value code can compare. Give the limit's field a key in "
                 "`carried_by`, or add a line_count or count_matches check")
ONE_BOUND = 'One bound per limit: write a window as two terms, one with "from" and one with "until".'


def _derived(c: Dict[str, Any], carried: set) -> Tuple[Optional[Dict[str, Any]], str]:
    """(the term with its proof route filled in, what was filled), or (None, "") when it has a route already."""
    if proof_route(c) is not None:
        return None, ""
    limit = c.get("limit") if isinstance(c.get("limit"), dict) else {}
    keys = sorted(str(f) for f in limit if str(f) in carried)
    out = dict(c)
    if keys:
        old = c.get("carried_by") if isinstance(c.get("carried_by"), dict) else {}
        out["carried_by"] = dict(old, **{f"limit.{k}": k for k in keys})
        return out, f"proven by code at the key {', '.join(keys)}, which the result already carries"
    if limit or c.get("deadline"):  # a value code can compare is never made a judgment (Reviewer round 1)
        return None, TYPED_REFUSED
    out["acceptance_criteria"] = _criteria(c) + [{"text": JUDGE_AT_END, "verification": "human_judged",
                                                  "grade": JUDGMENT}]
    return out, f"{JUDGE_AT_END} (code has no check for it)"


def complete(record: Dict[str, Any], binding: Any) -> Tuple[Dict[str, Any], List[Tuple[str, str]]]:
    """(the record with each must or must-not term's missing proof route filled in, [(id, what was filled)]).
    The route filled: a key the result already carries for another term, when the term's limit is on that key; else,
    only for a term with no value code can compare (no limit, no deadline), "you judge at the end", the person's own
    check. A term with a limit or a deadline and no route is left as it is, so the confirm refuses it.
    The owing step is never filled: with no `due`, it is already the steps that serve the term (`due_step`), and a
    term no step serves stays unsecured. The record passed in is not changed. A confirmed record is left as it is."""
    if not isinstance(record, dict) or str(record.get("confirmed_by") or "").strip():
        return record, []
    cs = record.get("commitments") if isinstance(record.get("commitments"), list) else []
    carried = {k for c in cs if isinstance(c, dict) for k in carried_keys(c)}
    terms, filled = [], []
    for c in cs:
        if isinstance(c, dict) and str(c.get("modality") or "").upper() in BINDING_MODALITIES:
            new, what = _derived(c, carried)
            if new is not None:
                terms.append(new)
                filled.append((str(c.get("commitment_id") or "?"), what))
                continue
        terms.append(c)
    if not filled:
        return record, []
    return dict(record, commitments=terms), filled


def filled_lines(filled: List[Tuple[str, str]], esc: Any = str) -> List[str]:
    """The lines the confirm shows, written by code, for each term it filled in."""
    if not filled:
        return []
    n = len(filled)
    return [f"as-agreed filled in {n} term{'s' if n != 1 else ''} before this confirm; read them:"] + \
        [f"  {esc(cid)}: {esc(what)}" for cid, what in filled]


def missing_lines(c: Dict[str, Any], record: Dict[str, Any], binding: Any, esc: Any = str) -> List[str]:
    """What `show` prints under an unsecured term: the one thing missing, the exact field to add, and what the
    confirm fills in when the agent adds nothing (ASAG-317)."""
    if not isinstance(c, dict):
        return []
    out = []
    why = unreadable(c)
    if why:
        out += [f"        MISSING: a form code can read ({esc(why)}).", "          " + ONE_BOUND]
    if str(c.get("modality") or "").upper() not in BINDING_MODALITIES:
        return out
    if proof_route(c) is None:
        _, what = _derived(c, {k for x in record.get("commitments") or [] if isinstance(x, dict)
                               for k in carried_keys(x)})
        out += ["        MISSING: how it is proven. Add to this term one of:",
                '          "carried_by": {"limit.<field>": "<key in the result>"}  (code compares that key)',
                '          "acceptance_criteria": [{"text": "<what code checks>", "verification": "machine_checkable", '
                '"field": "<key>", "check": {"kind": "..."}}]',
                '          "acceptance_criteria": [{"text": "you judge at the end", "grade": "a person\'s judgment"}]',
                (f"          Left as it is, {esc(what)}." if what == TYPED_REFUSED
                 else f"          Left as it is, the confirm fills in: {esc(what)}.")]
    elif _counts_rows(c) and not _counted_on_file(c):
        out += [f"        MISSING: {ROWS_ON_FILE}. Add to this term:",
                '          "acceptance_criteria": [{"text": "<file> has at least <n> rows", "verification": '
                '"machine_checkable", "field": "<field>", "check": {"kind": "row_count", "path": "<file>"}}]']
    step, _ = due_step(c, binding)
    if step is None:
        names = [step_name(s, i) for i, s in enumerate(_steps(binding))]
        options = ", ".join(f'"due": "{esc(n)}"' for n in names)
        out += ["        MISSING: the step that owes it. Add to this term one of:",
                f'          {options + ", " if options else ""}"due": "end"',
                "          or name this term in that step's `serves`. The confirm refuses until then."]
    return out
