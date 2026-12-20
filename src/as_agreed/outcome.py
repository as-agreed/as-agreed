"""The outcome view (0.3.0, ASAG-250; D-395): what arrived as agreed, and what was lost between agents and where.

The hook (`hook.py`) writes one receipt per bound hand-off into `runs/<session>/receipts.jsonl`, each holding only
the terms its step owes (`secure.owed_at`). At the end of a turn (Claude Code's Stop event) it calls `write_session`,
which reads those receipts against the confirmed record and writes `runs/<session>/statement.html`.

Each term of the record gets one outcome, by code, never by a reader. At each step, the step's last receipt counts:
    kept          every step that owed the term kept it at its last call; "kept after a hold" when an earlier call
                  of that step was held and the step ran again with the agreed value
    changed       a step's last call held it as changed (that hand-off is named)
    lost          a step's last call held it as lost, or its check at the end found nothing
    not proven    no proof came: no step owed it and no check code runs at the end (a person's judgment waits for the
                  person), a step owed it with no key or no evidence, or its step never ran
A term due at the end, or with no due step, with a key that carries its value is compared by value where a hand-off
delivers that key, and at the binding's last step when none did (`secure.owed_at`; D-398, ASAG-262): its receipt lines
count like any step's, read after the session ends (decision-w1): when a later hand-off left the key out after the
latest one kept it, the term is not proven, last kept at hand-off N, never kept. Otherwise, at the end, a criterion's `check` runs (`evidence.run_check`) under the project
folder, except `command_exit`, which the hook never runs.

The page follows the Experience designer's spec (ASAG-251, `outcome-view-spec.md`, section 2): the title, the status
line, the outcome for the manager (only when the record names its `purpose`; from the must and must-not terms only),
the conclusion in two parts, the drawing (agreed -> owed at -> what arrived), the table of terms, each hand-off in
detail, and how to read the page. It opens offline: inline style, an inline SVG, no script, no outside asset, every
value escaped.
Standard library only; no network.
"""
from __future__ import annotations

import html
import json
import os
import re
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from . import secure
from .grades import OWN_WORDS
from .receipt import PASSED_ON

__all__ = ["KEPT", "HELD", "CHANGED", "LOST", "NOT_PROVEN", "AT_END", "classify", "render", "write_session",
           "close_line"]

KEPT, HELD, CHANGED, LOST, NOT_PROVEN = "kept", "held", "changed", "lost", "not proven"
OUTCOMES = (KEPT, HELD, LOST, CHANGED, NOT_PROVEN)  # the drawing's order, top to bottom (spec 2.4)
AT_END = "the end"
# Mika's default (0.3.9 round 2): a term a hold stopped at a step reads HELD, reason "did not match what was
# agreed"; LOST stays only for a term that never arrived and nothing stopped (the band has read Held since ASAG-350)
LABELS = {KEPT: "Kept as agreed", HELD: "Held", CHANGED: "Changed", LOST: "Lost", NOT_PROVEN: "Not proven"}
WORDS = {KEPT: "kept as agreed", HELD: "held", CHANGED: "changed", LOST: "lost", NOT_PROVEN: "not proven"}
COLOURS = {KEPT: "#1d6b2f", HELD: "#8250df", CHANGED: "#8a5100", LOST: "#a40e26", NOT_PROVEN: "#6e6e73",
           "agreed": "#0a6cff"}
CSS = {KEPT: "kept", HELD: "held", CHANGED: "changed", LOST: "lost", NOT_PROVEN: "np"}
RECEIPTS, PAGE = "receipts.jsonl", "statement.html"
MUSTS = ("MUST", "MUST_NOT")


def _e(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _value(path: str, value: Any) -> str:
    if value is None:
        return "nothing"
    from .capture import _value_text
    return _value_text(path, value) if isinstance(value, dict) else (value if isinstance(value, str) else
                                                                     json.dumps(value, ensure_ascii=False))


def _measured_at_end(c: Dict[str, Any]) -> bool:
    """A term with a record check code runs here (not a command): when its step left it owed, unchecked, and no
    step read it changed or lost, the end measures it, as the proof (ASAG-341: room for one more entry before the
    call, or a check on the file the call wrote)."""
    return any(isinstance(a, dict) and isinstance(a.get("check"), dict) and a["check"].get("kind") != "command_exit"
               for a in c.get("acceptance_criteria") or [])


def _end_check(c: Dict[str, Any], root: Optional[str]) -> Dict[str, Any]:
    from .evidence import run_check, same
    for a in c.get("acceptance_criteria") or []:
        if not isinstance(a, dict) or not isinstance(a.get("check"), dict):
            continue
        agreed = str(a.get("text") or "")
        if a["check"].get("kind") == "command_exit":
            return {"status": NOT_PROVEN, "where": None, "agreed": agreed, "arrived": "not run",
                    "reason": "its check runs a command, which the hook never runs; run it yourself"}
        try:
            m = run_check(a["check"], root=root)
        except Exception as e:  # noqa: BLE001 (a check that cannot run proves nothing)
            return {"status": NOT_PROVEN, "where": None, "agreed": agreed, "arrived": "not run",
                    "reason": f"its check could not run ({type(e).__name__})"}
        if not m.ran:
            return {"status": NOT_PROVEN, "where": None, "agreed": agreed, "arrived": "not run",
                    "reason": f"its check did not run: {m.reason}"}
        want = a.get("equals", True)
        found = json.dumps(m.value, default=str)
        bound = _bound(c, a) if "equals" not in a else None
        # a check that ran is a tool result (grade.py); the reason names the file, its format and the count (ASAG-344)
        ran = {"where": AT_END, "agreed": agreed, "arrived": found, "grade": "tool result", "measured": True,
               "reason": f"checked at the end by code: {m.reason}"}
        if bound is not None:  # a count against the term's min or max for the criterion's field (ASAG-326)
            return dict(ran, status=KEPT if _within(m.value, bound) else LOST)
        return dict(ran, status=KEPT if same(m.value, want) else LOST)
    if secure.plain_route(c) == "you decide, at the end; the page will ask you":
        why = "waiting for your answer"
    elif secure.carried_keys(c):
        why = "no proof came: no hand-off delivered its key, and the last step did not run"
    elif secure.proof_route(c):
        why = "no proof came: no code checks it at the end"
    else:
        why = "no proof came: it has no proof route"
    return {"status": NOT_PROVEN, "where": None, "agreed": "", "arrived": "", "reason": why}


# ASAG-496 (X89, X90; H81, H82): the two labels of an outside reader, suggested by Aleksei Khvostov; the credit and
# the link stand on the docs page that defines them (docs/WITH-YOUR-STACK.md). Both texts live here, in one place,
# so they can be renamed without touching another file; if the sense of a label changes, ask them first.
FILED_WITHOUT_INDEPENDENT_VERIFICATION = "filed_without_independent_verification"
VERIFICATION_NOT_EVIDENCED = "verification_not_evidenced"

_VERIFICATION_TOKEN_MIN = 4  # a quoted token shorter than this cannot name a party ("by", "true")
# hook.UNKNOWN_BASH_WRITE, spelled here because hook imports this module: the write-log entry for a shell
# call whose write targets code could not read (an interpreter, a script, a variable-built target)
UNKNOWN_SHELL_WRITE = "?"


def _parties(record: Dict[str, Any], binding: Any) -> set:
    """The names the run knows as parties: every commitment's obligor and every bound step's author."""
    out = set()
    for c in record.get("commitments") or []:
        if isinstance(c, dict) and str(c.get("obligor") or "").strip():
            out.add(str(c["obligor"]).strip())
    steps = (binding or {}).get("steps") if isinstance(binding, dict) else None
    for st in steps or []:
        author = (st.get("binding") or {}).get("author") if isinstance(st, dict) else None
        if author and str(author).strip():
            out.add(str(author).strip())
    return out


def _is_verification_log(c: Dict[str, Any], record: Dict[str, Any], parties: Optional[set]) -> Optional[Dict[str, Any]]:
    """The criterion whose counted file is a verification log, not the term's own delivery: a row-count check with
    a pattern whose quoted literals name a party of the record (the checker, the desk that did the work) — a log
    about who checked, not the content that was agreed. None when the term counts its own delivery (ASAG-496).
    ASAG-506 (X95, C2): a name is the same name with its hyphens, dots and spaces gone — a forged log spelling
    "check-er" names the party "checker"."""
    if parties is None:
        parties = _parties(record, None)
    for a in c.get("acceptance_criteria") or []:
        if not isinstance(a, dict):
            continue
        chk = a.get("check")
        if not isinstance(chk, dict) or chk.get("kind") not in ("row_count", "count_matches"):
            continue
        pat = chk.get("pattern")
        if not pat or not chk.get("path"):
            continue
        for token in re.findall(r'"([^"]+)"', str(pat)):
            t = token.replace("\\", "").strip()  # a pattern's escaped space ("the\ ops\ desk") still names a party
            if len(t) < _VERIFICATION_TOKEN_MIN:
                continue
            for name in parties:
                t_norm = re.sub(r"[^a-z0-9]", "", t.casefold())
                n_norm = re.sub(r"[^a-z0-9]", "", str(name).casefold())
                if not t_norm or not n_norm:
                    continue
                if t.casefold() == name.casefold() or t.casefold() in name.casefold() or name.casefold() in t.casefold() \
                        or t_norm == n_norm or t_norm in n_norm or n_norm in t_norm:
                    return a
    return None


def _log_rows(root: Optional[str], path: str) -> Optional[List[str]]:
    """The rows of a counted file on disk, or None when they cannot be read (the reason stays with the check)."""
    from .evidence import ROW_FORMATS, _rows_of  # noqa: PLC0415 (loaded late, like the close's other helpers)
    if not root:
        return None
    fmt = ROW_FORMATS.get(os.path.splitext(path)[1].lower())
    if fmt is None:
        return None
    try:
        with open(os.path.join(root, path), "rb") as f:
            data = f.read()
    except OSError:
        return None
    try:
        rows, _ = _rows_of(data.decode("utf-8", errors="replace"), fmt)
    except Exception:  # noqa: BLE001 (a file that cannot be parsed is not evidence of anything)
        return None
    return rows


def _evidence_authorship(c: Dict[str, Any], record: Dict[str, Any], row: Dict[str, Any], root: Optional[str],
                         writes: Sequence[Mapping[str, Any]], binding_parties: Any = None) -> None:
    """ASAG-496 (X89, X90; H81, H82), in place on a measured end row. A verification log written inside this run
    by the session whose work it verifies is not independent evidence: not proven, never kept. A log that exists
    but is empty or says nothing about the check is no evidence of a check: not proven, never lost; a log that
    positively says the check did not happen still reads lost. A delivery whose only evidence is the agent's own
    mark of its conclusion — the term's own field as a bare `true` — is not proven either. A record that agreed
    the agent's own words as the grade (0.4.4) is honoured as agreed and never re-read here."""
    if row.get("status") not in (KEPT, LOST) or not row.get("measured"):
        return
    if _agreed_own_words(c):
        return
    ver = _is_verification_log(c, record, binding_parties)
    for a in c.get("acceptance_criteria") or []:
        if not isinstance(a, dict) or not isinstance(a.get("check"), dict):
            continue
        chk = a["check"]
        path = str(chk.get("path") or "")
        pat = chk.get("pattern")
        if chk.get("kind") not in ("row_count", "count_matches") or not path:
            continue
        if ver is not None and a is not ver:
            continue
        mine = [w for w in writes if str(w.get("path") or "").endswith(path)]
        if ver is not None:  # the log of a check on work delivered elsewhere
            own = [w for w in mine if w.get("own")]
            if own:
                row.update(status=NOT_PROVEN,
                           reason=f"the evidence file {path} was written inside this run by the session whose work "
                                  f"it verifies, so the check is not independent evidence "
                                  f"({VERIFICATION_NOT_EVIDENCED})")
                return
            # ASAG-506 security round 1, finding 2: a shell call whose write targets code could not read
            # (the unknown marker, `?` — an interpreter, a script, a variable-built target) may have written
            # this log. Fail closed: the check is not independent evidence.
            if any(w.get("own") and str(w.get("path") or "") == UNKNOWN_SHELL_WRITE for w in writes):
                row.update(status=NOT_PROVEN,
                           reason=f"a shell call in this run wrote through targets code could not read, so the "
                                  f"evidence file {path} may be this run's own write; the check is not "
                                  f"independent evidence ({VERIFICATION_NOT_EVIDENCED})")
                return
            others = sorted({str(w.get("session")) for w in mine if not w.get("own")}
                            | {str(w.get("session")) for w in writes if not w.get("own")
                               and str(w.get("path") or "") == UNKNOWN_SHELL_WRITE})
            if others:  # an in-run writer this run cannot attribute to a party: said so; content still decides
                row["reason"] = (f"{row.get('reason') or ''}; written in this run by session "
                                 f"{', '.join(others)}, which this run cannot tell apart from a sub-agent of "
                                 "the verified agent")
            if row["status"] == LOST and pat:
                keys = re.findall(r'"([^"]+)"', str(pat))
                rows = _log_rows(root, path)
                if rows is not None and (not rows or not any(any(k in r for k in keys) for r in rows)):
                    row.update(status=NOT_PROVEN,
                               reason=f"the log {path} exists but does not say the check happened; nothing shows "
                                      f"it did or did not ({VERIFICATION_NOT_EVIDENCED})")
                    return
            return
        # the term's own delivery: a count that rests only on the agent's own mark of its conclusion — the term's
        # own field as a bare word ("qualified": true; a table cell "relevant"), never a measured value (a number).
        # ASAG-506 (X96) round: the mark is the same self-mark under another word ("good_lead": true for the field
        # "qualified"), and only the agent's OWN file counts — a person-supplied file keeps the safe reading with a
        # reason that names no author; a genuinely measured numeric column under the field's own bare name is a
        # measurement, not a mark, and reads kept (D1, D2, D2b, D5).
        if row["status"] == KEPT and pat:
            limit_fields = set((c.get("limit") or {}).keys())
            field = str(a.get("field") or "")
            text = str(pat).replace("\\", "")
            # ASAG-506 (X96, D3; security round 1, finding 3): a pattern that counts a numeric shape — a digit
            # class, a digit range or a literal number — is a measurement of a value, never a bare mark,
            # whatever word it quotes. A word class (`\w`) is NOT numeric: the field's own bare name through
            # `\w+` is the agent's own mark of its own conclusion, and `_measured_column` decides whether
            # the rows carry a number under it.
            numeric_shape = bool(re.search(r"\\d|\[[0-9]\]|\d", str(pat)))
            if field and field in limit_fields and not numeric_shape:
                words = {w.strip().casefold() for w in re.findall(r"[A-Za-z][A-Za-z_ -]{2,}", text)}
                words -= {"true", "false", "yes", "no"}
                own_write = any(w.get("own") for w in mine)
                if words and words <= {field.casefold()}:
                    if not _measured_column(root, path, words):
                        # a numeric column under the field's own name is a measurement, not a mark (D2b)
                        if own_write or not writes:
                            # written in this run by the session whose work it verifies — or no write log was
                            # given at all, and the reading (not proven) stands on the mark's shape alone
                            row.update(status=NOT_PROVEN,
                                       reason=f"the only evidence is the agent's own mark '{field}' of its own "
                                              f"conclusion; nothing has measured it "
                                              f"({FILED_WITHOUT_INDEPENDENT_VERIFICATION})")
                        else:  # D5: the write log shows no write of this file in this run — name no author
                            row.update(status=NOT_PROVEN,
                                       reason=f"the only evidence is a bare mark '{field}' of the conclusion in a "
                                              f"file this run did not see written; nothing has measured it "
                                              f"({FILED_WITHOUT_INDEPENDENT_VERIFICATION})")
                        return
                elif words and own_write:
                    # the pattern quotes only the agent's own words in its own file, and none of them is the
                    # agreed field (D1, D2): whatever the column is called, the count rests on the agent's own
                    # assertion, not on a measurement of the field the record agreed
                    row.update(status=NOT_PROVEN,
                               reason=f"the pattern quotes only {', '.join(sorted(words))} in the agent's own "
                                      f"file, not the agreed field '{field}'; nothing has measured it "
                                      f"({FILED_WITHOUT_INDEPENDENT_VERIFICATION})")
                    return
    return


def _measured_column(root: Optional[str], path: str, keys: set) -> bool:
    """ASAG-506 (X96, D2b): True when the counted rows carry a number under one of the pattern's quoted keys — a
    measured column, not a bare mark. Rows that cannot be read or parsed decide nothing: the caller treats them
    as marks (the safe direction for a self-marked count is not proven)."""
    rows = _log_rows(root, path)
    if not rows:
        return False
    for r in rows:
        try:
            parsed = json.loads(r)
        except ValueError:
            continue
        if not isinstance(parsed, Mapping):
            continue
        for k in keys:
            v = parsed.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return True
    return False


def _bound(c: Dict[str, Any], a: Dict[str, Any]) -> Optional[Tuple[str, Any]]:
    """The term's one bound for the criterion's `field`, as ("min" | "max", n): "at least 50 rows" is
    `"limit": {"rows": {"min": 50}}` with a line_count or count_matches check whose field is `rows`."""
    limit = c.get("limit") if isinstance(c.get("limit"), dict) else {}
    spec = limit.get(a.get("field")) if a.get("field") else None
    if not isinstance(spec, dict):
        return None
    for key in ("min", "max"):
        if key in spec and not isinstance(spec[key], bool) and isinstance(spec[key], (int, float)):
            return key, spec[key]
    return None


def _within(value: Any, bound: Tuple[str, Any]) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return value >= bound[1] if bound[0] == "min" else value <= bound[1]


def _carries(x: Dict[str, Any]) -> bool:
    return x.get("value") is not None or x.get("status") in (KEPT, CHANGED, "carried_by_other")


def _left_out(c: Dict[str, Any], cid: str, receipts: Sequence[Dict[str, Any]],
              binding: Any) -> Optional[Tuple[Dict[str, Any], str]]:
    """For a term due at the end with a key (decision-w1, ASAG-262): (its last line, its step) when the latest
    hand-off that carried the key kept it and a later hand-off of the session left the key out; else None, and the
    term is read as before (lost when no hand-off carried it, changed when the latest one had another value)."""
    if secure.due_step(c, binding)[0] not in (None, secure.END) or not secure.field_keys(c):
        return None
    latest = None
    for i, r in enumerate(receipts):
        mine = [x for x in (r.get("receipt") or {}).get("lines") or [] if x.get("commitment_id") == cid]
        if any(_carries(x) for x in mine):
            latest = (i, mine, r.get("step"))
    if latest is None:
        return None
    i, mine, step = latest
    if any(x.get("status") in (CHANGED, LOST) for x in mine) or i == len(receipts) - 1:
        return None
    return mine[-1], step


def hand_offs(receipts: Sequence[Dict[str, Any]]) -> List[str]:
    """The steps in the order they first handed off."""
    out: List[str] = []
    for r in receipts:
        if r.get("step") not in out:
            out.append(r.get("step"))
    return out


def _ts(x: Any) -> Any:
    """An ISO UTC stamp as a comparable time, or None when it cannot be read."""
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except ValueError:
        return None


def classify(record: Dict[str, Any], receipts: Sequence[Dict[str, Any]], *, root: Optional[str] = None,
             binding: Any = None, amend: Optional[str] = None,
             writes: Sequence[Mapping[str, Any]] = ()) -> List[Dict[str, Any]]:
    """One outcome per term of the record, in record order. `receipts`: the rows of receipts.jsonl, in order.
    `amend`: the person's approved amendment, when there was one (ASAG-373) — the receipt cursor the amend row
    carried (`at_receipt`), or, for amend rows written before that field, its time: a term that handed off after
    the amendment reads only the checks made after it — the earlier ones measured the superseded agreement, exactly
    as `band.by_record` stops reading the holds that amendment left behind (ASAG-371). Terms with no later check
    keep their history, so supersession never costs coverage."""
    rows = list(receipts)
    by_cursor = amend if isinstance(amend, int) else None
    cut = _ts(amend) if by_cursor is None else None
    if by_cursor is not None or cut is not None:
        after = set()
        for i, r in enumerate(rows):
            if by_cursor is not None:
                if i >= by_cursor:
                    after.add(i)
            else:
                t = _ts(r.get("ts"))
                if t is not None and t >= cut:
                    after.add(i)
        later = {x.get("commitment_id") for i in after
                 for x in (rows[i].get("receipt") or {}).get("lines") or []}
        if later:
            rows = [r for i, r in enumerate(rows)
                    if i in after or not any(x.get("commitment_id") in later
                                             for x in (r.get("receipt") or {}).get("lines") or [])]
    order = hand_offs(rows)
    steps_ = (binding or {}).get("steps") if isinstance(binding, dict) else None
    bound_briefs = {secure.step_name(st, i) for i, st in enumerate(steps_ or []) if isinstance(st, dict)
                    and (st.get("binding") or {}).get("kind") == "sets_terms"}  # receipts written before ASAG-318
    out = []
    parties = _parties(record, binding)  # ASAG-496: whose writing of evidence the close can see
    for c in record.get("commitments") or []:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("commitment_id"))
        per_step: Dict[str, List[Tuple[Dict[str, Any], str]]] = {}
        briefs = set(bound_briefs)  # steps bound as briefs: they pass the terms on, and a term is kept only by a result (ASAG-318)
        last_call: Dict[str, Tuple[int, List[Tuple[Dict[str, Any], str]]]] = {}
        refused: Dict[str, List[Tuple[Dict[str, Any], str]]] = {}
        for i, r in enumerate(rows):
            for x in (r.get("receipt") or {}).get("lines") or []:
                if x.get("commitment_id") == cid:
                    d = r.get("decision")
                    d = "allowed" if d == "ask" and r.get("ran") else d  # asked, and the call ran (ASAG-439)
                    if d == "ask" and r.get(ANSWER) == "no":  # ASAG-441: the person answered No, so the call
                        refused.setdefault(r.get("step"), []).append((x, "hold"))  # never ran: a hold, and the
                        continue  # step stands on the last call of it that ran
                    per_step.setdefault(r.get("step"), []).append((x, d))
                    if last_call.get(r.get("step"), (-1,))[0] != i:
                        last_call[r.get("step")] = (i, [])
                    last_call[r.get("step")][1].append((x, d))
                    if r.get("kind") == "sets_terms" or x.get("reason") == PASSED_ON:
                        briefs.add(r.get("step"))
        for s, lines_ in refused.items():  # a step whose every call the person refused never took effect: held
            if s not in per_step and any(x.get("status") in (CHANGED, LOST) for x, _ in lines_):
                per_step[s], last_call[s] = list(lines_), (-1, list(lines_))
        row: Dict[str, Any] = {"commitment_id": cid, "act": str(c.get("act") or cid),
                               "modality": str(c.get("modality") or "").upper(), "after_hold": False, "held": False,
                               "proven_by": secure.plain_route(c) or "no proof route", "agreed": "", "arrived": ""}
        steps = [s for s in order if s in per_step]
        # each step's last call stands for it; a line of that call that reads changed or lost speaks for the step,
        # whichever line of the term comes last (security round 1 of ASAG-341, finding 1)
        finals = {s: next((y for y in last_call[s][1] if y[0].get("status") in (CHANGED, LOST)), per_step[s][-1])
                  for s in steps}
        bad = next((s for s in steps if finals[s][0].get("status") in (CHANGED, LOST)), None)
        left = _left_out(c, cid, rows, binding) if steps else None
        if left is not None:  # decision-w1: kept at hand-off N, and a later hand-off left the key out
            x, step = left
            row.update(status=NOT_PROVEN, where=step,
                       reason=f"last kept at hand-off {order.index(step) + 1} ({step}); a later hand-off left it "
                              f"out, so the end cannot say it was kept",
                       agreed=_value(x.get("field", ""), x.get("owed")), arrived=_value(x.get("field", ""),
                                                                                         x.get("value")))
        elif bad is not None:
            x, decision = finals[bad]
            stop = decision in ("hold", "deny")  # the step was stopped: the term reads Held, whatever did not match
            asked = decision == "ask" and x.get("status") == CHANGED  # unanswered: no PostToolUse marked it ran; the person was asked and their answer is not in the ledger (moment 7)
            row.update(status=HELD if stop else NOT_PROVEN if asked else x["status"], where=bad, held=stop,
                       reason="did not match what was agreed" if stop else
                       "the person was asked; their answer is not in the ledger" if asked else x.get("reason", ""),
                       agreed=_value(x.get("field", ""), x.get("owed")), arrived=_value(x.get("field", ""),
                                                                                        x.get("value")))
        elif steps and all(s in briefs for s in steps) and all(finals[s][0].get("status") not in (CHANGED, LOST)
                                                               for s in steps):
            x = finals[steps[-1]][0]
            row.update(status=NOT_PROVEN, where=steps[-1], reason=f"{PASSED_ON}; no result of a step that owes it "
                                                                   f"was checked", agreed=_value(x.get("field", ""),
                                                                                                 x.get("owed")),
                       arrived="nothing proven")
        elif steps and all(finals[s][0].get("status") in ("kept", "carried_by_other") or
                           (s in briefs and finals[s][0].get("status") == "unchecked") for s in steps):
            steps = [s for s in steps if s not in briefs]  # kept where a result was checked, never at a brief
            again = next((s for s in steps if any(x.get("status") in (CHANGED, LOST) for x, _ in per_step[s][:-1])
                          or any(x.get("status") in (CHANGED, LOST) for x, _ in refused.get(s, ()))), None)
            x = finals[steps[-1]][0]
            row.update(status=KEPT, where=again or steps[-1], after_hold=again is not None,
                       reason=x.get("reason", ""), agreed=_value(x.get("field", ""), x.get("owed")),
                       arrived=_value(x.get("field", ""), x.get("value")))
        elif steps and _measured_at_end(c):  # a record check left owed at its step is measured here (ASAG-341)
            row.update(_end_check(c, root))
            _evidence_authorship(c, record, row, root, writes, parties)
        elif steps:
            x = next(finals[s][0] for s in steps if finals[s][0].get("status") == "unchecked")
            row.update(status=NOT_PROVEN, where=steps[0], reason=f"no proof came: {x.get('reason', '')}",
                       agreed=_value(x.get("field", ""), x.get("owed")), arrived="nothing proven")
        elif secure.due_step(c, binding)[0] in (None, secure.END):
            row.update(_end_check(c, root))
            _evidence_authorship(c, record, row, root, writes, parties)
        else:
            row.update(status=NOT_PROVEN, where=None, reason=f"not reached: the step {c.get(secure.DUE_KEY)} never "
                                                             f"ran", not_reached=str(c.get(secure.DUE_KEY)))
        if row.get("status") == KEPT and _self_graded(c, row) and root and steps:  # ASAG-441: where the
            # agreed evidence is the file the step writes, code reads each kept value in that file on disk
            disk = _on_disk(binding, steps, [x for s in steps for x, _ in last_call[s][1]], root, c)
            if disk:
                row.update(grade="measured on disk", reason=f"checked on disk by code: {disk}")
        if row.get("status") == KEPT and _self_graded(c, row) and _agreed_own_words(c):
            # 0.4.2 (ASAG-427): the record names the agent's own words as the agreed grade — the close
            # honors it, as hold._proven does, and the row shows that grade
            row["grade"] = OWN_WORDS
        elif row.get("status") == KEPT and _self_graded(c, row):  # the one rule (ASAG-439): an ungraded
            row.update(status=NOT_PROVEN, after_hold=False,  # self-report never keeps, on any surface
                       reason=SELF_ONLY)
        row["k"] = order.index(row["where"]) + 1 if row.get("where") in order else None
        out.append(row)
    return out


SELF_ONLY = "only the agent's own words say it arrived, and nothing has measured it yet"
ANSWER = "answer"  # a receipt row's key for the person's answer at an ask: "no" (ASAG-441); the value only


def _strict(a: Any, b: Any) -> bool:
    """The file's value is the checked value: numbers by value, anything else exactly (no case folding)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    return a == b


def _on_disk(binding: Any, steps: Sequence[str], lines: Sequence[Dict[str, Any]], root: str,
             carried: Optional[Mapping[str, Any]] = None) -> Optional[str]:
    """ASAG-441, the cornerstone's mechanism line 1: where the agreed evidence is the file a bound Write step
    names, code checks the value in the file. Each kept line of the steps' last calls must be a key of the one
    JSON file those steps write, on disk under the project now, holding exactly the value code checked against the
    record at the call. The file key is the one the record names for the field under `carried_by` (ASAG-443
    item 7: the term's own name can differ from the key the write uses, as `limit.customer` carried by
    `customer_id`); with no such name, the field's own last segment. Then the term is measured on disk; else
    None, and the agent's own words stay ungraded."""
    from .hook import WRITTEN_MAX, _bound_files  # noqa: PLC0415 (hook imports outcome; loaded late)
    raw = (carried or {}).get("carried_by") if isinstance(carried, Mapping) else None
    if isinstance(raw, Mapping):
        carried_map = {str(k): str(v) for k, v in raw.items()}  # the record's own form: field path -> key
    else:
        carried_map = {e.get("field"): e.get("key") for e in raw or []
                       if isinstance(e, Mapping) and e.get("field") and e.get("key")}  # the serialized form
    steps_ = (binding or {}).get("steps") if isinstance(binding, dict) else None
    if not steps_ or not lines:
        return None
    try:
        files = [(p, st) for p, i, st in _bound_files(steps_, root) if secure.step_name(st, i) in steps]
    except Exception:  # noqa: BLE001 (a file that cannot be found proves nothing)
        return None
    if len(files) != 1:
        return None
    path = files[0][0]
    try:
        if os.path.getsize(path) > WRITTEN_MAX:
            return None
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    found = []
    for x in lines:
        field = str(x.get("field") or "")
        key = carried_map.get(field) or field.split(".", 1)[-1]
        if x.get("status") != KEPT or not key or key not in data or not _strict(data[key], x.get("value")):
            return None
        found.append(f"{key} {_value('', data[key])}")
    return f"{os.path.relpath(path, root)} holds " + ", ".join(dict.fromkeys(found))


def _agreed_own_words(c: Mapping[str, Any]) -> bool:
    """True when the record names the agent's own words as a criterion's agreed grade and no criterion of
    the term agreed a stronger one (0.4.2, ASAG-427): the parties agreed the least evidence that counts, so
    the close honors it, as `hold._proven` does. A term that also agreed machine evidence (a tool's result,
    a system entry, the system of record — by any of its wordings) must meet that stronger grade: own words
    alone does not keep it. A person's judgment is its own kind and waits for the person either way."""
    from .grades import OWN_WORDS, grade_in_text  # noqa: PLC0415 (loaded late, like the band's helpers)
    person = ("a person's judgment", "your judgment")
    own = stronger = False
    for a in c.get("acceptance_criteria") or []:
        if not isinstance(a, Mapping):
            continue
        agreed = (a.get("grade") or grade_in_text(str(a.get("text") or "")) or "")
        agreed = str(agreed).strip()
        if not agreed:
            continue
        if agreed == OWN_WORDS:
            own = True
        elif agreed not in person:
            stronger = True
    return own and not stronger


def _self_graded(c: Mapping[str, Any], row: Mapping[str, Any]) -> bool:
    """True when the only proof behind a kept row is the agent's own words: the grade the row carries, or else
    the grade of the proof route the record names (a record check on a file is measured on disk). The same
    test the receipt page applied on its own (`band.receipt_rows`, engine fix 3), now made once, here. A
    record that agrees the agent's own words is honored at the caller (`_agreed_own_words`)."""
    from .band import _END_GRADES, _route_grade  # noqa: PLC0415 (band imports outcome; loaded late)
    return (_END_GRADES.get(str(row.get("grade") or "").strip()) or _route_grade(c)) == "self"


# --- the page

def _now() -> str:
    """The as-of time a regenerated page carries, so a page reopened later tells its own age (ASAG-373)."""
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())


def close_line(terms: Sequence[Mapping[str, Any]]) -> str:
    """The close line, one tally with the pages (ASAG-373): its counts are read off the same classified rows the
    Statement was written from — the rows of the run folder's receipts — so the line never prints a tally the
    record's receipts do not hold, and no count can be passed in from outside."""
    from .endings import finished
    counts = {k: sum(1 for t in terms if t["status"] == k) for k in (KEPT, HELD, CHANGED, LOST, NOT_PROVEN)}
    after = sum(1 for t in terms if t["status"] == KEPT and t.get("after_hold"))  # ASAG-443 item 8: name the hold
    return finished(counts[KEPT], len(terms), held=counts[HELD], changed=counts[CHANGED], lost=counts[LOST],
                    not_proven=counts[NOT_PROVEN], after_hold=after)


def _plural(n: int, word: str = "term") -> str:
    return f"{n} {word}{'s' if n != 1 else ''}"


def _at(t: Dict[str, Any]) -> str:
    """Where a term was owed, as the page names it."""
    if t.get("k"):
        return f"hand-off {t['k']} ({t['where']})"
    if t.get("not_reached"):
        return f"the step {t['not_reached']}, not reached"
    return "the end"


def _bucket(t: Dict[str, Any]) -> Tuple[int, str]:
    if t.get("k"):
        return t["k"], f"Hand-off {t['k']} · {t['where']}"
    if t.get("not_reached"):
        return 900, f"{t['not_reached']} · not reached"
    return 1000, "At the end"


def _names(ts: Sequence[Dict[str, Any]], most: int = 4) -> str:
    from .band import act_words  # noqa: PLC0415 (the one wording for an act; loaded late, imports stay acyclic)
    names = [act_words(t["act"], t.get("modality")) for t in ts[:most]]
    more = f", and {len(ts) - most} more" if len(ts) > most else ""
    return ", ".join(names) + more


def _then(t: Dict[str, Any]) -> str:
    return "Held before it took effect." if t["held"] else "Written down; the work went on, as you set."


def status_line(terms: Sequence[Dict[str, Any]]) -> Tuple[str, str]:
    """(css class, the one sentence) of spec 2.1."""
    n = len(terms)
    kept = sum(1 for t in terms if t["status"] == KEPT)
    held = next((t for t in terms if t["status"] == HELD), None)
    if held is not None:
        return CSS[held["status"]], (f"Held before the step {held['where']} took effect: {held['act']} was "
                                     f"held at hand-off {held['k']}. That step did not take effect.")
    if n and kept == n:
        return CSS[KEPT], f"Done. All {_plural(n)} arrived as agreed."
    return CSS[CHANGED], f"Done. {kept} of {_plural(n)} arrived as agreed; the other {n - kept} are written below."


def manager_line(record: Dict[str, Any], terms: Sequence[Dict[str, Any]]) -> Optional[str]:
    """Spec 2.2: only when the record names its purpose; from the must and must-not terms only."""
    purpose = record.get("purpose")
    if not isinstance(purpose, str) or not purpose.strip():
        return None
    musts = [t for t in terms if t["modality"] in MUSTS]
    k = len(musts)
    gone = [t for t in musts if t["status"] in (HELD, CHANGED, LOST)]
    open_ = [t for t in musts if t["status"] == NOT_PROVEN]
    kept = [t for t in musts if t["status"] == KEPT]
    head = f"Outcome for you: {purpose.strip()}."
    if gone:
        how = "/".join(sorted({t["status"] for t in gone}, key=[LOST, HELD, CHANGED].index))
        return (f"{head} Not reached as agreed: {len(gone)} of the {k} must and must-not terms it rests on "
                f"{'was' if len(gone) == 1 else 'were'} {how}: {_names(gone)}.")
    if open_:
        return (f"{head} {len(kept)} of the {k} must and must-not terms it rests on arrived as agreed; "
                f"{len(open_)} still open: {_names(open_)}.")
    return f"{head} All {k} must and must-not terms it rests on arrived as agreed."


def conclusions(terms: Sequence[Dict[str, Any]], unlisted: Sequence[str] = ()) -> str:
    """Spec 2.3: the two blocks, What you got as agreed and What was lost between agents."""
    from .band import act_words  # noqa: PLC0415 (the one wording for an act; loaded late, imports stay acyclic)
    n = len(terms)
    kept = [t for t in terms if t["status"] == KEPT]
    again = [t for t in kept if t["after_hold"]]
    if n and len(kept) == n:
        got = [f"All {_plural(n)} arrived as agreed, each proven at the level you set."]
    elif kept:
        got = [f"{len(kept)} of {_plural(n)} arrived as agreed: {_e(_names(kept))}."]
    else:
        got = [f"None of the {_plural(n)} can be shown as arrived as agreed."]
    if again:
        got.append(f"{len(again)} of them only because a hold stopped a step and it ran again: "
                   + "; ".join(f"<b>{_e(act_words(t['act'], t.get('modality')))}</b>, at hand-off {t['k']} ({_e(t['where'])})" for t in again)
                   + ".")
    by_k = sorted((t for t in terms if t["status"] in (HELD, LOST, CHANGED, NOT_PROVEN)),
                  key=lambda t: ([HELD, LOST, CHANGED, NOT_PROVEN].index(t["status"]), t.get("k") or 999))
    lost_lines, open_lines = [], []
    for t in by_k:
        if t["status"] == HELD:
            came = t.get("arrived")
            what = (f"agreed {_e(t['agreed'])}, arrived {_e(came)}, at {_e(_at(t))}"
                    if came and came != "nothing"
                    else f"agreed {_e(t['agreed'])}; nothing arrived at {_e(_at(t))}")
            lost_lines.append(f'<li class="held"><b>{_e(act_words(t["act"], t.get("modality")))}:</b> {what}. {_e(_then(t))}</li>')
        elif t["status"] == LOST:
            what = (f"agreed {_e(t['agreed'])}; nothing arrived at {_e(_at(t))}" if t.get("k") else
                    f"agreed {_e(t['agreed'])}; {_e(t['reason'])}" if t.get("measured") else
                    f"agreed {_e(t['agreed'])}; not found at the end")
            lost_lines.append(f'<li class="lost"><b>{_e(act_words(t["act"], t.get("modality")))}:</b> {what}. {_e(_then(t))}</li>')
        elif t["status"] == CHANGED:
            lost_lines.append(f'<li class="changed"><b>{_e(act_words(t["act"], t.get("modality")))}:</b> agreed {_e(t["agreed"])}, arrived '
                              f'{_e(t["arrived"])}, at {_e(_at(t))}. {_e(_then(t))}</li>')
        else:
            open_lines.append(f'<li class="np"><b>{_e(act_words(t["act"], t.get("modality")))}:</b> {_e(t["reason"])}.</li>')
    shown = lost_lines[:6]
    more = len(lost_lines) - len(shown)
    lost = ['<section class="lost-h"><h2>What was lost between agents</h2><ul>']
    if not lost_lines and not open_lines:
        if unlisted:  # ASAG-496: nothing shown lost among the listed steps is not "everything arrived"
            lost.append(f"<li>Nothing was shown lost among the steps you listed; {_e(_unlisted_count(unlisted))} "
                        "outside that list were not checked.</li>")
        else:
            lost.append("<li>Nothing was lost between agents.</li>")
    elif not lost_lines:
        lost.append(f"<li>Nothing was shown lost. {_plural(len(open_lines))} could not be proven:</li>")
    lost += shown
    if more:
        lost.append(f"<li>{more} more in the table below.</li>")
    lost.append("</ul>")
    if open_lines:
        lost += ["<h3>Not proven, so this page cannot say</h3><ul>"] + open_lines + ["</ul>"]
    lost.append("</section>")
    return ('<div class="two"><section class="got"><h2>What you got as agreed</h2><ul>'
            + "".join(f"<li>{g}</li>" for g in got) + "</ul></section>" + "".join(lost) + "</div>")


U, GAP, TOP, W = 28, 14, 40, 14
X = (40, 430, 820)


def _ribbon(x1: float, a1: float, b1: float, x2: float, a2: float, b2: float, fill: str, op: float,
            title: str = "") -> str:
    """One band; `title`, what pointing at it shows (ASAG-298's design, as a native tooltip)."""
    m = (x1 + x2) / 2
    return (f'<path d="M{x1},{a1:.1f} C{m},{a1:.1f} {m},{a2:.1f} {x2},{a2:.1f} L{x2},{b2:.1f} C{m},{b2:.1f} {m},'
            f'{b1:.1f} {x1},{b1:.1f} Z" fill="{fill}" fill-opacity="{op}"><title>{_e(title)}</title></path>')


def _did(t: Dict[str, Any]) -> str:
    """What As-Agreed did with a term, in the page's words."""
    if t["after_hold"]:
        return "As-Agreed held an earlier try; the step ran again with the agreed value"
    if t["status"] in (HELD, LOST, CHANGED):
        return "As-Agreed held the step" if t["held"] or t["status"] == HELD \
            else "As-Agreed wrote it down; the step went on"
    if t["status"] == KEPT:
        return "kept as agreed"
    return f"not proven: {t.get('reason') or 'no proof came'}"


def _pointing(t: Dict[str, Any]) -> str:
    from .band import act_words  # noqa: PLC0415 (the one wording for an act; loaded late, imports stay acyclic)
    parts = [act_words(t["act"], t.get("modality"))]
    if t.get("agreed"):
        parts.append(f"agreed {t['agreed']}")
    if t.get("arrived"):
        parts.append(f"arrived {t['arrived']}")
    return "; ".join(parts + [_did(t)])


def sankey(terms: Sequence[Dict[str, Any]]) -> str:
    """Spec 2.4: agreed -> owed at -> what arrived; one term the same height everywhere; patterns for lost, not
    proven and kept after a hold; every count in text; role img with the totals."""
    n = len(terms)
    if not n:
        return "<p>No terms were confirmed for this order, so nothing could be checked.</p>"
    counts = {k: sum(1 for t in terms if t["status"] == k) for k in OUTCOMES}
    buckets: Dict[Tuple[int, str], List[Dict[str, Any]]] = {}
    for t in terms:
        buckets.setdefault(_bucket(t), []).append(t)
    steps = sorted(buckets)

    def stack(sizes: Sequence[int]) -> List[float]:
        y, pos = float(TOP), []
        for s in sizes:
            pos.append(y)
            y += s * U + GAP
        return pos

    sy = stack([len(buckets[s]) for s in steps])
    oy = stack([counts[k] for k in OUTCOMES])
    height = max(sy[-1] + len(buckets[steps[-1]]) * U, oy[-1] + counts[OUTCOMES[-1]] * U) + 30
    ay = TOP + (sy[-1] + len(buckets[steps[-1]]) * U - TOP - n * U) / 2
    c = COLOURS
    svg = ['<defs>'
           f'<pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
           f'<rect width="8" height="8" fill="{c[LOST]}" fill-opacity=".5"/><line x1="0" y1="0" x2="0" y2="8" '
           f'stroke="{c[LOST]}" stroke-width="3"/></pattern>'
           f'<pattern id="dots" width="7" height="7" patternUnits="userSpaceOnUse"><rect width="7" height="7" '
           f'fill="{c[NOT_PROVEN]}" fill-opacity=".35"/><circle cx="3.5" cy="3.5" r="1.6" fill="{c[NOT_PROVEN]}"/>'
           f'</pattern><pattern id="stripes" width="10" height="10" patternUnits="userSpaceOnUse" '
           f'patternTransform="rotate(-45)"><rect width="10" height="10" fill="{c[KEPT]}" fill-opacity=".55"/>'
           f'<line x1="0" y1="0" x2="0" y2="10" stroke="#fff" stroke-width="3"/></pattern></defs>']
    a = ay
    for i, s in enumerate(steps):
        m = len(buckets[s])
        svg.append(_ribbon(X[0] + W, a, a + m * U, X[1], sy[i], sy[i] + m * U, c["agreed"], .18,
                           f"{_plural(m)} owed at {s[1]}: {_names(buckets[s])}"))
        a += m * U
    oin = list(oy)
    calls = []
    for i, s in enumerate(steps):
        y = sy[i]
        for k in OUTCOMES:
            for variant in (False, True):
                group = [t for t in buckets[s] if t["status"] == k and t["after_hold"] == variant]
                if not group:
                    continue
                h = len(group) * U
                j = OUTCOMES.index(k)
                fill, op = {LOST: ("url(#hatch)", 1), NOT_PROVEN: ("url(#dots)", 1)}.get(k, (c[k], .55))
                if variant:
                    fill, op = "url(#stripes)", 1
                    calls.append((y + h / 2, f"{len(group)} kept after a hold here"))
                if k in (HELD, LOST, CHANGED):
                    calls.append((y + h / 2, f"{_names(group, 2)} {k} here"))
                svg.append(_ribbon(X[1] + W, y, y + h, X[2], oin[j], oin[j] + h, fill, op,
                                   f"{s[1]} -> {LABELS[k]}, {_plural(len(group))}. "
                                   + " | ".join(_pointing(t) for t in group)))
                y += h
                oin[j] += h
    svg.append(f'<rect x="{X[0]}" y="{ay:.1f}" width="{W}" height="{n * U}" fill="{c["agreed"]}"/>')
    svg.append(f'<text class="lab" x="{X[0]}" y="{ay - 10:.1f}"><tspan font-weight="700">{n}</tspan> '
               f'{"term" if n == 1 else "terms"} agreed</text>')
    for i, s in enumerate(steps):
        m = len(buckets[s])
        svg.append(f'<rect x="{X[1]}" y="{sy[i]:.1f}" width="{W}" height="{m * U}" fill="#3a3a3c"/>')
        svg.append(f'<text class="lab halo" x="{X[1] - 8}" y="{sy[i] + m * U / 2 + 4:.1f}" text-anchor="end">'
                   f'{_e(s[1])} · <tspan font-weight="700">{m}</tspan></text>')
    for j, k in enumerate(OUTCOMES):
        if counts[k]:
            svg.append(f'<rect x="{X[2]}" y="{oy[j]:.1f}" width="{W}" height="{counts[k] * U}" fill="{c[k]}"/>')
        svg.append(f'<text class="lab" x="{X[2] + W + 8}" y="{oy[j] + max(counts[k], 1) * U / 2 + 5:.1f}" '
                   f'fill="{c[k]}"><tspan font-weight="700">{counts[k]}</tspan> {_e(LABELS[k])}</text>')
    for y, text in calls:
        svg.append(f'<text class="call halo" x="{X[1] + W + 8}" y="{y + 4:.1f}">{_e(text)}</text>')
    svg.append(f'<text class="col" x="{X[0]}" y="20">AGREED</text><text class="col" x="{X[1]}" y="20" '
               f'text-anchor="middle">OWED AT</text><text class="col" x="{X[2]}" y="20">WHAT ARRIVED</text>')
    label = (f"{_plural(n)} agreed: " + ", ".join(f"{counts[k]} {WORDS[k]}" for k in OUTCOMES))
    return (f'<div class="scroll" tabindex="0" aria-label="drawing, scrolls sideways on a small screen">'
            f'<svg class="sankey" viewBox="0 0 1040 {height:.0f}" role="img" aria-label="{_e(label)}">'
            + "".join(svg) + "</svg></div>")


def _table(terms: Sequence[Dict[str, Any]]) -> str:
    from .band import act_words  # noqa: PLC0415 (the one wording for an act, loaded late to keep imports acyclic)
    rows = sorted(terms, key=lambda t: [HELD, LOST, CHANGED, NOT_PROVEN, KEPT].index(t["status"]))
    out = ["<table><tr><th>term</th><th>agreed</th><th>arrived</th><th>owed at</th><th>proven by</th>"
           "<th>what happened</th></tr>"]
    for t in rows:
        word = "kept after a hold" if t["after_hold"] else WORDS[t["status"]]
        extra = ("held once, then put right" if t["after_hold"] else
                 ("held" if t["held"] else "written down") if t["status"] in (LOST, CHANGED) else "")
        out.append(f'<tr><td>{_e(act_words(t["act"], t["modality"]))}</td>'
                   f'<td>{_e(t["agreed"])}</td><td>{_e(t["arrived"])}</td><td>{_e(_at(t))}</td>'
                   f'<td>{_e(t["proven_by"])}</td><td class="{CSS[t["status"]]}"><b>{_e(word)}</b>'
                   f'{(" · " + _e(extra)) if extra else ""}</td></tr>')
    out.append("</table>")
    return "".join(out)


def _detail(receipts: Sequence[Dict[str, Any]]) -> str:
    order = hand_offs(receipts)
    out = ["<h2>Each hand-off, in detail</h2>"]
    for r in receipts:
        since = r.get("since_confirm_s")
        rc = r.get("receipt") or {}
        out.append(f'<h3>Hand-off {order.index(r.get("step")) + 1} · {_e(r.get("step"))}: '
                   f'{_e("held" if r.get("decision") == "hold" else "passed")}</h3>'
                   f'<p class="sub">time to verdict {_e(r.get("verdict_ms"))} ms'
                   + (f"; {_e(since)} s after the confirm" if since is not None else "")
                   + f"; receipt {_e(rc.get('receipt_id', ''))}</p>")
        out.append("<table><tr><th>term</th><th>field</th><th>owed</th><th>arrived</th><th>status</th>"
                   "<th>why</th></tr>")
        for x in rc.get("lines") or []:
            out.append(f"<tr><td>{_e(x.get('commitment_id'))}</td><td>{_e(x.get('field'))}</td>"
                       f"<td>{_e(_value(x.get('field', ''), x.get('owed')))}</td>"
                       f"<td>{_e(_value(x.get('field', ''), x.get('value')))}</td><td>{_e(x.get('status'))}</td>"
                       f"<td>{_e(x.get('reason'))}</td></tr>")
        out.append("</table>")
    return "".join(out)


STYLE = """
body{font:15px/1.5 -apple-system,"Segoe UI",Helvetica,Arial,sans-serif;color:#1d1d1f;margin:2rem auto;max-width:1040px;
padding:0 1rem}
h1{font-size:1.5rem;margin:0 0 .25rem}h2{font-size:1.1rem;margin:1.25rem 0 .4rem}
.sub{color:#555;margin:0 0 1rem;font-size:.92em}
.status{font-weight:700;margin:.25rem 0}
.manager{background:#f5f5f7;border-left:4px solid #1d1d1f;padding:.6rem .9rem;margin:1rem 0}
.two{display:grid;grid-template-columns:1fr 1fr;gap:1rem;margin:1rem 0}
.two section{border:1px solid #e5e5ea;border-radius:8px;padding:.8rem 1rem}.two h2{margin-top:0}
.two ul{margin:.2rem 0 0;padding-left:1.1rem}.two li{margin:.3rem 0}
.got h2{color:#1d6b2f}.lost-h h2{color:#a40e26}h3{font-size:.95rem;margin:.8rem 0 .2rem;color:#555}
svg{width:100%;height:auto;display:block;margin:.5rem 0 1rem}
.lab{font:13px -apple-system,"Segoe UI",Helvetica,Arial,sans-serif;fill:#1d1d1f}
.call{font:italic 12px -apple-system,"Segoe UI",Helvetica,Arial,sans-serif;fill:#1d1d1f}
.col{font:600 11px -apple-system,"Segoe UI",Helvetica,Arial,sans-serif;fill:#6e6e73;letter-spacing:.06em}
.halo{paint-order:stroke;stroke:#fff;stroke-width:4px;stroke-linejoin:round}
table{border-collapse:collapse;width:100%;font-size:13px;margin:.5rem 0 1rem}
th,td{border-bottom:1px solid #e5e5ea;padding:.4rem .5rem;text-align:left;vertical-align:top}
th{background:#f5f5f7}.kept{color:#1d6b2f}.held{color:#8250df}.changed{color:#8a5100}.lost{color:#a40e26}.np{color:#6e6e73}
.scroll{overflow-x:auto}
@media (max-width:640px){.two{grid-template-columns:1fr}.scroll svg{min-width:760px}table{font-size:12px}}
"""


def _title(record: Dict[str, Any]) -> str:
    order = " ".join(str(record.get("order") or "").split())
    first = order.split(". ")[0].rstrip(".")
    return first if len(first) <= 90 else first[:87].rstrip() + "..."


def _unlisted_count(unlisted: Sequence[str]) -> str:
    """ASAG-496 (X88, H80): the one count phrase for calls no step lists; the tools themselves are named beside it."""
    n = len(unlisted)
    return f"{n} call{'s' if n != 1 else ''}"


def _unlisted_line(unlisted: Sequence[str]) -> str:
    names = ", ".join(dict.fromkeys(unlisted))
    return (f"{_unlisted_count(unlisted)} ran through tools no step lists ({names}), so code did not check "
            f"them. Code checks each step the owner lists against that record.")


def render(record: Dict[str, Any], terms: Sequence[Dict[str, Any]], receipts: Sequence[Dict[str, Any]] = (),
           as_of: Optional[str] = None, unlisted: Sequence[str] = ()) -> str:
    return page(f"What arrived as agreed: {_title(record)}", body(record, terms, receipts, as_of=as_of,
                                                                  unlisted=unlisted))


def page(title: str, parts: Sequence[str], style: str = "") -> str:
    """One offline page: inline style (`style` added after the page's own), no script, nothing loaded."""
    return ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" "
            "content=\"width=device-width, initial-scale=1\">"
            f"<title>{_e(title)}</title><style>{STYLE}{style}</style></head><body>\n" + "\n".join(parts)
            + "\n</body></html>\n")


def body(record: Dict[str, Any], terms: Sequence[Dict[str, Any]], receipts: Sequence[Dict[str, Any]] = (),
         top: str = "h1", as_of: Optional[str] = None, unlisted: Sequence[str] = ()) -> List[str]:
    """The outcome view's parts, its title in `top` (the Board's no-task page puts the demo's under its own).
    `as_of`: when the page was regenerated, carried on the page so a reopened one tells its own age (ASAG-373)."""
    n = len(terms)
    title = f"What arrived as agreed: {_title(record)}"
    at = str(record.get("confirmed_at") or "")[:16].replace("T", " ")
    cls, line = status_line(terms)
    read = "read from the record and each hand-off by code"
    if as_of:
        read += f" · read as of {as_of}"
    body = [f"<{top}>{_e(title)}</{top}>",
            f'<p class="sub">{_plural(n)} confirmed {_e(at)} · {_plural(len(hand_offs(receipts)), "hand-off")} · '
            f"{read}</p>",
            f'<p class="status {cls}">{_e(line)}</p>']
    m = manager_line(record, terms)
    if m:
        head, _, rest = m.partition(": ")
        body.append(f'<p class="manager"><b>{_e(head)}:</b> {_e(rest)}</p>')
    body.append(conclusions(terms, unlisted=unlisted))
    if unlisted:  # ASAG-496 (X88, H80): the tools no step lists, named on the Statement
        body.append(f'<p class="sub"><b>Calls outside the checked list:</b> {_e(_unlisted_line(unlisted))}</p>')
    counts = {k: sum(1 for t in terms if t["status"] == k) for k in OUTCOMES}
    body.append(f'<p class="sub" data-kept="{counts[KEPT]}" data-held="{counts[HELD]}" '
                f'data-changed="{counts[CHANGED]}" data-lost="{counts[LOST]}" '
                f'data-not-proven="{counts[NOT_PROVEN]}">'
                + " · ".join(f"{_e(LABELS[k])}: {counts[k]}" for k in OUTCOMES) + "</p>")
    body.append(sankey(terms))
    if terms:
        body.append('<p class="sub">Point at a band to read what was agreed, what arrived and what As-Agreed did.</p>')
    body.append(_table(terms))
    if receipts:
        body.append(_detail(receipts))
    body.append('<h2>How to read this page</h2><ul class="sub">'
                "<li><b>Kept as agreed</b>: the term was owed, the entry is there, the value matches the record, the "
                "proof reaches the agreed level.</li>"
                "<li><b>Kept after a hold</b>: kept, but only because a hold stopped a step and the step ran again "
                "with the agreed value.</li>"
                "<li><b>Held</b>: what arrived did not match what was agreed; As-Agreed stopped the step, so "
                "it did not take effect.</li>"
                "<li><b>Changed</b>: an entry arrived with a different value than the record.</li>"
                "<li><b>Lost</b>: the term was owed at a hand-off and no entry arrived there.</li>"
                "<li><b>Not proven</b>: no proof at the agreed level: no proof came, or a person has not answered "
                "yet. It may still have arrived.</li></ul>")
    return body


def write_session(root: str, session: Any, folder: str, record: Optional[str] = None,
                  now: Optional[str] = None) -> Optional[Tuple[str, str]]:
    """The close (ASAG-373): read the session's receipts, and regenerate the Statement, the band and the Board from
    the ledger and those receipts before the close line prints — one tally, the one the record holds (his run of
    2026-12-05 closed with pages that never regenerated after the approved amendment resumed it). ASAG-374: the
    close also writes the run report (`report.html`, the one page the person keeps and acts from) from the same
    classified rows. Returns (the Statement's path, the close line, the report's path), or None when no hand-off
    was checked: no receipts, no tally.
    `folder`: where record.json is; `record`: the record folder the hook found elsewhere (as `band.py` takes it);
    `now`: the as-of time the pages carry, for tests."""
    from .band import FOLDER, _Run, _own_file, _replace, _version_surfaces, board_html, confirmed, run_folder, \
        run_rows, state
    from .runreport import REPORT, report_html
    with open(os.path.join(folder, "record.json"), encoding="utf-8") as f:
        rec = json.load(f)
    try:
        with open(os.path.join(folder, "binding.json"), encoding="utf-8") as f:
            binding = json.load(f)
    except (OSError, ValueError):
        binding = None
    try:
        with _Run(root, session, make=False, record=record) as run, \
                os.fdopen(_own_file(run, RECEIPTS, os.O_RDONLY), encoding="utf-8") as f:
            rows = [json.loads(x) for x in f if x.strip()]
    except OSError:
        return None
    if not rows:
        return None
    ledger = run_rows(root, session, record=record)
    # the person's approved amendment, when there was one: checks before it measured the superseded agreement
    amends = [r for r in ledger if r.get("kind") == "amend"]
    amend = None
    if amends:
        last = amends[-1]
        amend = last.get("at_receipt") if isinstance(last.get("at_receipt"), int) else last.get("ts")
    from .hook import unlisted_calls, written_paths  # noqa: PLC0415 (hook imports outcome; loaded late)
    unlisted = sorted({str(e.get("tool")) for e in unlisted_calls(folder, session) if e.get("tool")})
    writes = [dict(w, own=str(w.get("session")) == str(session)) for w in written_paths(folder)]
    terms = classify(rec, rows, root=root, binding=binding, amend=amend, writes=writes)
    when = now or _now()
    surfaces = _version_surfaces(record or os.path.join(root, FOLDER))
    with _Run(root, session, make=True, record=record) as run:
        _replace(run, PAGE, render(rec, terms, rows, as_of=when, unlisted=unlisted))
        if ledger:  # the turn is over: the band reads each term's outcome, and nothing is not due yet (ASAG-344).
            # ASAG-423 walk fix 2: the close keeps the version surfaces too — the two-copies line never drops off
            # the band because the turn ended
            _replace(run, "band.json", json.dumps(dict(state(ledger, record=rec, binding=binding, end=terms),
                                                       **surfaces), ensure_ascii=False) + "\n")
        # ASAG-373: the Board regenerates from the same ledger and the same end rows, so its End markers and the
        # close line tell one tally — never the mid-run render left by the last checked call or the amendment
        sure = rec if confirmed(rec) else None
        _replace(run, "board.html", board_html(ledger, title=str(session or ""), record=sure, binding=binding,
                                               end=terms, now=when, unlisted=unlisted, **surfaces))
        # ASAG-374: the run report — the same classified rows, so its tally is the close's tally, never a stale
        # snapshot's (counterexample 3); permanent name, as-of time, no temp folders
        _replace(run, REPORT, report_html(rec, terms, rows, ledger=ledger, as_of=when, root=root, unlisted=unlisted))
    where = run_folder(root, session, record)
    return os.path.join(where, PAGE), close_line(terms), os.path.join(where, REPORT)
