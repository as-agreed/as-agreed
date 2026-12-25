"""The band and the Board page: the run's flag above the prompt in Claude Code, and one local page for the task.

The plugin's hook writes each checked call's rows to `.as-agreed/runs/<session>/ledger.jsonl`, then rebuilds two
files beside it from the whole file: `band.json`, the labels the band module (`hooks/band/register.tsx`) shows, and
`board.html`, the page its "Board" button opens. The counts are `tally()` in `hold.py`, the same ones the flag line
states; nothing here counts again. The page is one file that loads nothing: one inline script for pointing at a band, no image, no link out.

    python3 -m as_agreed band <ledger.jsonl> [--board <page.html>]

prints the band's state as JSON for any run's `ledger.jsonl` and, with `--board`, writes its page.
Stdlib only; nothing here opens a network connection or starts a program.
"""
from __future__ import annotations

import datetime
import errno
import html
import json
import os
import re
import stat
import sys
import tempfile
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .drift import MISSING, get_path
from .grades import OWN_WORDS  # the agreed grade the close honors (0.4.2, ASAG-427)
from . import version  # the release version the ledger rows carry (0.4.0, ASAG-427 fix 5)
from .hold import tally
from .version import LOCAL, surfaces as _version_surfaces

FOLDER = ".as-agreed"
NOTHING_WAITS_LINE = "Nothing waits on you · Board shows the proof"  # ASAG-423 item 7: the close, everything kept


def read_rows(path: str, own: bool = False) -> List[Dict[str, Any]]:
    """The rows of a `ledger.jsonl`. `own`: only a regular file, never through a link (what the Board button reads)."""
    with (os.fdopen(_own_file(None, path, os.O_RDONLY), encoding="utf-8") if own else open(path, encoding="utf-8")) as f:
        return [json.loads(line) for line in f if line.strip()]


NOT_DUE, NEVER = "not due yet", "unchecked: never checked"
RECORD_NOT_FOUND, RECORD_NOT_CONFIRMED = "record not found", "record not confirmed"


def _owing(c: Mapping[str, Any], binding: Any) -> str:
    """The step that owes a term (ASAG-344): its `due` (a step name, or "end"); with no `due`, the last step of the
    binding that serves it; served by none, the end."""
    from .secure import END, step_name
    due = c.get("due")
    if isinstance(due, str) and due.strip():
        return due
    steps = [x for x in ((binding or {}).get("steps") or []) if isinstance(x, dict)] if isinstance(binding, Mapping) \
        else []
    cid = str(c.get("commitment_id"))
    serving = [step_name(x, i) for i, x in enumerate(steps) if isinstance(x.get("binding"), dict)
               and isinstance(x["binding"].get("serves"), list) and cid in [str(y) for y in x["binding"]["serves"]]]
    return serving[-1] if serving else END


def by_record(rows: Sequence[Mapping[str, Any]], record: Mapping[str, Any], binding: Any = None,
              end: Optional[Sequence[Mapping[str, Any]]] = None) -> List[Dict[str, Any]]:
    """One row per MUST and MUST_NOT term of the confirmed record (ASAG-344): its status (kept, held, changed and not
    held, unchecked, not due yet) and the words the Board shows. Mid-run, a loss shows at once; otherwise a term is
    not due yet until a bound call of its owing step ran, even when an earlier step passed it. `end`: the Statement's
    rows (`outcome.classify`), once the turn is over: then nothing is not due yet."""
    from .hold import _brief, _rank
    from .secure import END
    t = tally(rows)
    held_ids, through_ids = {id(r) for r in t.held}, {id(r) for r in t.through}
    amend = max((i for i, r in enumerate(rows) if r.get("kind") == "amend"), default=-1)
    if amend >= 0:  # ASAG-371: a hold the person's approved amendment left behind no longer describes the agreement;
        at = {id(r): i for i, r in enumerate(rows)}  # the stopped step never took effect, and the step reruns as agreed
        held_ids = {x for x in held_ids if at.get(x, -1) > amend}
    step_of = {r.get("link"): r.get("step") for r in rows if r.get("kind") == "mode" and r.get("step")}
    ran = set(step_of.values())
    finals = {str(x.get("commitment_id")): x for x in end or ()}
    out: List[Dict[str, Any]] = []
    for c in record.get("commitments") or []:
        if not isinstance(c, Mapping) or str(c.get("modality") or "").upper() not in ("MUST", "MUST_NOT"):
            continue
        cid = str(c.get("commitment_id"))
        owing = _owing(c, binding)
        owed = "the end" if owing == END else owing
        mine = [r for k, r in t.last.items() if str(k[0]) == cid]
        if end is not None:
            x = finals.get(cid) or {}
            st = x.get("status")
            if st == "kept":
                status, text = "kept", str(x.get("reason") or "kept")
            elif st in ("changed", "lost"):
                status = "held" if x.get("held") else "changed and not held"
                text = str(x.get("reason") or st)
            elif st == "held":  # ASAG-441: the close read it held (a hold, or the person's No): held on the band
                status, text = "held", "held: the step was stopped before the change took effect"
            elif x.get("arrived") == "not run" or (x.get("where") and x.get("reason")):
                status, text = "unchecked", f"unchecked: {x.get('reason')}"
            else:
                status, text = "unchecked", NEVER
        elif any(id(r) in held_ids for r in mine):
            status, text = "held", "held: the step was stopped before the change took effect"
        elif any(id(r) in through_ids for r in mine):
            status, text = "changed and not held", "changed and not held: the step went on"
        elif owing == END or owing not in ran:
            passed = [step_of.get(r.get("link")) for r in mine if _rank(r) == 0 and not _brief(r)]
            passed = [p for p in passed if p]
            status = NOT_DUE
            text = f"passed at {passed[-1]}; owed at {owed}" if passed else f"owed at {owed}"
        elif mine and all(_rank(r) == 0 and not _brief(r) for r in mine):
            status, text = "kept", f"kept at {owed}"
        else:
            status = "unchecked"
            text = ("unchecked: code could not decide; it waits for your read" if any(_rank(r) == 1 for r in mine)
                    else f"unchecked: no check reached it at {owed}")
        out.append({"commitment_id": cid, "status": status, "owed_at": owed, "text": text})
    return out


def state(rows: Iterable[Mapping[str, Any]], mode: Optional[str] = None, record: Optional[Mapping[str, Any]] = None,
          binding: Any = None, end: Optional[Sequence[Mapping[str, Any]]] = None,
          record_found: bool = True, missing: str = RECORD_NOT_FOUND) -> Dict[str, Any]:
    """What the band shows: its labels, the counts behind them, one line under them, and the mode with Proactive's
    redo count (0.3.1); `mode`, when not given, is the one the run's last checked call ran in.

    With the confirmed `record` (ASAG-344), the denominator is its MUST and MUST_NOT terms, and kept + held + changed
    and not held + unchecked + not due yet adds up to it at every call (`by_record`); `end`: the Statement's rows, once
    the turn is over. Without it, the labels count the terms checked so far, as before; `record_found` False adds
    "record not found"."""
    from . import mode as modes
    rows = list(rows)
    amend = max((i for i, r in enumerate(rows) if r.get("kind") == "amend"), default=-1)
    if record is not None:
        return _state_by_record(rows, mode, record, binding, end)
    ran = [r for r in rows if r.get("kind") == "mode"]
    # ASAG-371: sends-back of the agreement before the person approved its change do not linger on the band
    redo = sum(1 for i, r in enumerate(rows) if r.get("kind") == "mode" and r.get("action") == "redo" and i > amend)
    current = mode or (ran[-1].get("mode") if ran else None) or modes.DEFAULT
    shown = modes.labels(current, redo)
    t = tally(rows)
    n, kept, held, through, open_ = len(t.last), len(t.kept), len(t.held), len(t.through), len(t.open_)
    # ASAG-544 (C3): a hold that was sent back and retried is in the count, never "held 0" beside the page's
    # own hold story; a ledger with no hold keeps "held 0"
    back = len(t.retried)
    held_lab = f"held now 0 · sent back and retried {back}" if not held and back else f"held {held}"
    if not n:
        labels = ["No binding term checked yet"]
    elif kept:  # a count that says what was kept
        labels = [f"Kept as agreed {kept} of {n}", held_lab, f"unchecked {open_}"]
    elif held and not through:  # ASAG-371: a hold is the fix in progress, never a naked zero
        labels = [f"Held {held} of {n} — the steps stopped before they took effect; nothing needed from you",
                  f"unchecked {open_}"]
    elif not through:  # ASAG-371: nothing decided yet; ASAG-435 item D2 (S4): the counter names what is watched
        labels = [f"Watching {n} agreed term{'s' if n != 1 else ''}",
                  held_lab, f"unchecked {open_}"]
    else:  # a real zero: a change took effect that no hold stopped, and the count says so
        labels = [f"Kept as agreed {kept} of {n}", held_lab, f"unchecked {open_}"]
    if through and n:  # a term lost that no hold stopped: shown only when there is one, with the call it first came
        at = sorted(_call_of(r.get("link")) for r in t.through if _call_of(r.get("link")) is not None)
        labels.append(f"changed and not held {through}" + (f", first at call {at[0]}" if at else ""))
    # a brief passes the terms on; kept counts only results (ASAG-310), so the band says both
    passed, waiting = len(t.passed), len(t.waiting)
    labels_passed = ([f"passed on {passed}"] + ([f"no result yet {waiting}"] if waiting else [])) if passed else []
    lost = t.held + t.through
    cs = _commitments(rows)
    many = len({u for u, _ in t.last}) > 1

    def words(r: Mapping[str, Any]) -> str:  # ASAG-350: the term in words, never a record id or a criterion's hash
        return _term(cs.get(r.get("unit")) or {}, r.get("unit"), r.get("field"), many, first=False)
    if lost:  # the term and its values, as a person reads them; the field path and class stay in the ledger
        r = lost[0]
        if t.held and redo:  # ASAG-371, the design's wording law: a hold the agent is fixing says so, never a key
            fixing = ("Held — waiting for your decision: " if redo > modes.CAP
                      else "Held — I'm fixing it; nothing needed from you: ")
            why = fixing + f"{words(r)}: {_plain(r.get('reason', ''))}"
        else:
            why = f"{'Held' if t.held else 'Changed, not held'}: {words(r)}: {_plain(r.get('reason', ''))}"
    elif open_:
        first = words(t.open_[0])
        first = first if len(first) <= 90 else first[:89].rstrip() + "…"
        why = (f"1 term waits for your read: {first}" if open_ == 1 else
               f"{open_} terms wait for your read; the first: {first}")
    else:
        why = (f"{waiting} term{'s' if waiting != 1 else ''} passed on in a brief, no result yet" if waiting else "")
    if end is not None and end and kept and not (t.held or t.through or open_ or waiting) \
            and all(str(x.get("status")) == "kept" for x in end):
        why = NOTHING_WAITS_LINE  # ASAG-423 item 7 (N7): a quiet close says so, never a blank line
    if not record_found:
        labels.append(missing)
    return {"labels": labels, "terms": n, "kept": kept, "held": held, "changed_not_held": through,
            "unchecked": open_, "why": why, "passed_on": passed, "no_result": waiting,
            "labels_passed": labels_passed, "sent_back": back, **shown}


def _state_by_record(rows: List[Dict[str, Any]], mode: Optional[str], record: Mapping[str, Any], binding: Any,
                     end: Optional[Sequence[Mapping[str, Any]]]) -> Dict[str, Any]:
    base = state(rows, mode, end=end)
    terms = by_record(rows, record, binding, end)
    count = {k: sum(1 for x in terms if x["status"] == k)
             for k in ("kept", "held", "changed and not held", "unchecked", NOT_DUE)}
    n, through = len(terms), count["changed and not held"]
    # ASAG-544 (C3): a hold that was sent back and retried is in the count, as the no-record label says it
    back = base.get("sent_back", 0)
    held_lab = (f"held now 0 · sent back and retried {back}" if not count["held"] and back
                else f"held {count['held']}")
    if count["kept"]:  # a count that says what was kept
        labels = [f"Kept as agreed {count['kept']} of {n}", held_lab,
                  f"unchecked {count['unchecked']}", f"not due yet {count[NOT_DUE]}"]
    elif count["held"] and not through:  # ASAG-371: a hold is the fix in progress, never a naked zero
        labels = [f"Held {count['held']} of {n} — the steps stopped before they took effect; nothing needed from "
                  f"you", f"unchecked {count['unchecked']}", f"not due yet {count[NOT_DUE]}"]
    elif not through:  # ASAG-371: nothing decided yet; ASAG-435 item D2 (S4): the counter names what is watched
        labels = [f"Watching {n} agreed term{'s' if n != 1 else ''}", held_lab,
                  f"unchecked {count['unchecked']}", f"not due yet {count[NOT_DUE]}"]
    else:  # a real zero: a change took effect that no hold stopped, and the count says so
        labels = [f"Kept as agreed {count['kept']} of {n}", held_lab,
                  f"unchecked {count['unchecked']}", f"not due yet {count[NOT_DUE]}"]
    if through:  # with the call it first came at, as the field-level label says it
        first = next((x for x in base["labels"] if x.startswith("changed and not held")), "")
        at = first.partition(", first at call ")[2]
        labels.append(f"changed and not held {through}" + (f", first at call {at}" if at else ""))
    # ASAG-443 item 8: a hold the person's No left behind is named, as the Board names it ("Kept after a hold · 1")
    after = sum(1 for x in end or () if isinstance(x, Mapping) and x.get("status") == "kept" and x.get("after_hold"))
    if after:
        labels.append(f"kept after a hold {after}")
    why = base["why"]
    if count["held"] == 0 and through == 0 and (base["held"] or base["changed_not_held"]):
        # ASAG-371: holds the person's approved amendment superseded no longer speak; the state is said anew
        if count["unchecked"]:
            why = next(x["text"] for x in terms if x["status"] == "unchecked")
        elif not count[NOT_DUE]:
            why = ""
    if not (count["held"] or through) and not count["unchecked"] and count[NOT_DUE]:
        d = count[NOT_DUE]
        why = f"{d} term{'s' if d != 1 else ''} not due yet: each is checked at the step that owes it · Board shows which"
    elif end is not None and count["unchecked"] and not (count["held"] or through):
        # ASAG-423 fix run 2, item 2 (walk-2 finding 4, moment 8): the close names the term and says it waits,
        # in the mid-run line's own words — never the raw reason alone ("unchecked: never checked")
        said = {str(c.get("commitment_id")): act_words(c.get("act"), c.get("modality"))
                for c in record.get("commitments") or [] if isinstance(c, Mapping)}
        waiting = [said.get(str(x["commitment_id"]), x["commitment_id"])
                   for x in terms if x["status"] == "unchecked"]
        first = str(waiting[0])
        why = (f"1 term waits for your read: {first}" if len(waiting) == 1
               else f"{len(waiting)} terms wait for your read; the first: {first}")
    elif end is not None and count["kept"] and not (count["held"] or through or count["unchecked"] or count[NOT_DUE]) \
            and not base["no_result"]:
        why = NOTHING_WAITS_LINE  # ASAG-423 item 7 (N7): a quiet close says so, never a blank line
    return dict(base, labels=labels, terms=n, kept=count["kept"], held=count["held"], changed_not_held=through,
                unchecked=count["unchecked"], not_due=count[NOT_DUE], why=why, rows=terms)


def _call_of(link: Any) -> Optional[int]:
    """The call number of a hook link `<tool>#<call>@<attempt>`; None for a link of another shape."""
    m = re.match(r"^[^#]*#(\d+)@\d+$", str(link or ""))
    return int(m.group(1)) if m else None


def labels(rows: Iterable[Mapping[str, Any]]) -> List[str]:
    return state(rows)["labels"]


def _number(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return f"{v:,}" if isinstance(v, int) and not isinstance(v, bool) else str(v)


def _agreed(value: Any) -> str:
    """A commitment's field as a person reads it: a bound in words, a text as it is."""
    if value is MISSING or value is None:
        return "not stated"
    if isinstance(value, Mapping) and any(k in value for k in ("max", "min", "in", "not_in", "all", "until", "from")):
        unit = f" {value['unit']}" if value.get("unit") else ""
        parts = [f"{word} {_number(value[k])}{unit}" for k, word in (("min", "at least"), ("max", "at most"))
                 if k in value]
        parts += [f"{word} {value[k]}" for k, word in (("from", "on or after"), ("until", "on or before"))
                  if k in value]
        for k, word in (("in", "one of"), ("not_in", "none of"), ("all", "every one of")):
            # ASAG-350: one agreed value reads as the value; ASAG-348: a list the record holds whole reads as every one
            v = value.get(k)
            if isinstance(v, list) and len(v) == 1 and k == "in":
                one = v[0]
                if unit and isinstance(one, str) and re.fullmatch(r"-?\d+(\.\d+)?", one):
                    one = float(one) if "." in one else int(one)  # the ledger keeps an amount as text
                parts.append(f"{_number(one)}{unit}")
            elif k in value:
                parts.append(f"{word} {', '.join(map(str, v if isinstance(v, list) else [v]))}"
                             + (unit if k == "in" else ""))
        return ", ".join(parts)
    if isinstance(value, (Mapping, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return _number(value)


def _arrived(r: Mapping[str, Any]) -> str:
    """What the row's own call carried (one source per row, 0.4.0 ASAG-427), labelled with the call number."""
    n = _call_of(r.get("link"))
    at = f" (call {n})" if n is not None else ""
    if "arrived" in r:
        v = r["arrived"]
        if v is None:
            return f"not carried by this call{at}"
        return (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)) + at
    if r.get("drift_class") == "DROPPED":
        return f"nothing: the key is missing{at}"
    return f"not carried by this call{at}"


FIRE_HIGH, FIRE_LOW = 0.9, 0.01  # a gate that fires on nearly everything, or nearly nothing, says nothing


def claim_gate(rows: Iterable[Mapping[str, Any]]) -> Dict[str, Any]:
    """The claim gate's fire rate, flagged (0.4.0, ASAG-427, fix 4): above about 90% or below about 1% of checks
    dropping the claim, the gate is uninformative — it only repeats its alarm or stays silent — and its counts are
    hidden. The flag is built here; the blind second reading and the cause of the drops belong to ASAG-422."""
    checks = [r for r in rows if r.get("kind") == "verdict" and r.get("unit_kind") == "claim"
              and r.get("status") in ("PRESERVED", "CHANGED", "DANGER", "DROPPED")]
    n, dropped = len(checks), sum(1 for r in checks if r.get("status") == "DROPPED")
    if not n:
        return {"checked": 0, "dropped": 0, "informative": True, "line": ""}
    rate = dropped / n
    if rate > FIRE_HIGH or rate < FIRE_LOW:
        word = "nearly every claim" if rate > FIRE_HIGH else "hardly any claim"
        return {"checked": n, "dropped": dropped, "rate": rate, "informative": False,
                "line": "Claim gate flagged uninformative: on this run it fired on " + word + ", so its counts "
                        "would only repeat the alarm; the counts stay hidden while its second reading is pending"}
    return {"checked": n, "dropped": dropped, "rate": rate, "informative": True,
            "line": f"Claim gate: {dropped} of {n} claim checks dropped the claim, {n - dropped} carried it"}


def replay(rows: List[Mapping[str, Any]], root: Optional[str] = None, stamp: Optional[str] = None,
           disk: Optional[Mapping[str, bool]] = None, disk_source: str = "") -> List[Dict[str, Any]]:
    """Re-decide a run's ledger rows against what was owed (0.4.0, ASAG-427): a criterion whose record carries a
    check is re-measured on the disk under `root` (exact letter case) and grades a tool result; where the disk
    itself is gone, `disk` carries what the disk held when the obligee verified it (path -> it was there under its
    exact name), `disk_source` names that record, and the row grades system of record; a value only the agent's
    words hold grades the agent's own words and never keeps; a key the output did not hold is NOT PROVEN, never
    dropped. Every row is stamped with the release version. A replay of copied ledgers for the Board; the run's own
    ledger is never rewritten."""
    from .capture import engine_view
    from .commitment import Commitment
    from .drift import DROPPED, FAITHFUL, NOT_PROVEN, decide_value
    from .evidence import run_check
    marked = stamp if stamp is not None else version.installed()
    crits: Dict[Tuple[str, str], Tuple[Mapping[str, Any], Any]] = {}
    for c in rows:
        if not (isinstance(c, Mapping) and c.get("kind") == "commitment" and c.get("commitment_id")):
            continue  # the record's terms, one row each; the as_agreed row holds only their ids
        cc = None
        try:
            term = {k: v for k, v in dict(c).items()
                    if k not in ("kind", "format", "pipeline", "run_id", "as_agreed", "ts")}
            cc = Commitment.from_mapping(engine_view(term))
        except Exception:  # noqa: BLE001 (a term the engine cannot read grades on its rows alone)
            cc = None
        for a in c.get("acceptance_criteria") or []:
            if isinstance(a, Mapping) and a.get("criterion_id"):
                crits[(str(c.get("commitment_id")), f"acceptance_criteria.{a['criterion_id']}")] = (a, cc)
    out: List[Dict[str, Any]] = []
    for r in rows:
        r = dict(r)
        if r.get("kind") == "verdict" and r.get("unit_kind") == "commitment":
            crit = crits.get((str(r.get("unit")), str(r.get("field"))))
            check = crit[0].get("check") if crit is not None and isinstance(crit[0].get("check"), dict) else None
            path = str(check.get("path") or "") if check else ""
            if crit is not None and crit[1] is not None and check and root is not None:
                m = run_check(check, root=root)
                if m.ran:
                    f = decide_value(crit[1], str(r.get("field")), m.value)
                    if f.drift_class is not None:
                        r.update({"drift_class": f.drift_class, "trajectory": None, "undecided": None,
                                  "missing_key": None, "evidence_grade": "tool result", "arrived": m.value,
                                  "reason": f"measured by code on the disk at replay: {m.reason}"})
            elif crit is not None and crit[1] is not None and disk is not None:
                there = disk.get(str(r.get("field")))
                if there is None and path:
                    there = disk.get(path)
                if there is not None:
                    there = bool(there)
                    f = decide_value(crit[1], str(r.get("field")), there)
                    if f.drift_class is not None:
                        name = path or str(r.get("field"))
                        why = f"{name} {'held on the disk' if there else 'was not on the disk'}" \
                              + (f", as recorded in {disk_source}" if disk_source else "")
                        r.update({"drift_class": f.drift_class, "trajectory": None, "undecided": None,
                                  "missing_key": None, "evidence_grade": "system of record", "arrived": there,
                                  "reason": f"measured on the disk at replay: {why}"})
            if r.get("drift_class") == DROPPED and r.get("missing_key"):
                r.update({"drift_class": None, "trajectory": None, "undecided": NOT_PROVEN, "evidence_grade": None,
                          "reason": str(r.get("reason", "")) + "; not proven: the key was not in this call's output"})
            elif r.get("drift_class") in FAITHFUL and "arrived" not in r:
                m = re.match(r"^\s*\S+ = (.+?)\s*$", str(r.get("reason", "")))
                if m:
                    try:
                        r["arrived"] = json.loads(m.group(1))
                    except ValueError:
                        r["arrived"] = m.group(1)
            if "arrived" not in r:
                r["arrived"] = None
            if r.get("evidence_grade") is None and r.get("undecided") != NOT_PROVEN:
                r["evidence_grade"] = "the agent's own words"
        r["as_agreed_version"] = marked
        out.append(r)
    return out


CSS = """:root{--bg:#fbfbfa;--card:#fff;--fg:#17181a;--mu:#5d6066;--line:#d9dadc;--aa:#16764a;--aabg:#e2f3ea;
--amber:#8a5000;--ambg:#fdeed6;--red:#b3261e;--rdbg:#fbe4e2;--zone:#f1f1ef;
--sans:-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif;--mono:ui-monospace,Menlo,monospace}
@media (prefers-color-scheme:dark){:root{--bg:#121314;--card:#202124;--fg:#ececec;--mu:#a6a9ae;--line:#34363a;
--aa:#6fd3a0;--aabg:#123222;--amber:#f2b45c;--ambg:#34260e;--red:#ff8a80;--rdbg:#3a1614;--zone:#1a1b1d}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 var(--sans)}
main{max-width:1240px;margin:0 auto;padding:24px}h1{font-size:28px;letter-spacing:-.02em;margin:4px 0 12px}
h2{font-size:17px;margin:0 0 8px}.eyebrow{font-size:12px;letter-spacing:.12em;text-transform:uppercase;color:var(--mu);margin:0}
.what{margin:0 0 12px;max-width:72ch}.lead{font-size:18px;margin:4px 0 16px}.seals{display:flex;gap:10px;flex-wrap:wrap;margin:0 0 10px}
.seal{font-size:13px;padding:5px 10px;border-radius:99px;font-weight:600;background:var(--card);border:1px solid var(--line)}
.seal.ok{color:var(--aa);background:var(--aabg)}.seal.amber{color:var(--amber);background:var(--ambg)}
.seal.red{color:var(--red);background:var(--rdbg)}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}
.wrap{display:grid;grid-template-columns:minmax(0,2.2fr) minmax(260px,1fr);gap:16px;align-items:start}
@media (max-width:860px){.wrap{grid-template-columns:1fr}.draw{overflow-x:auto}.draw svg{min-width:720px}}
.side{position:sticky;top:16px;max-height:calc(100vh - 32px);overflow:auto}.side ul{padding-left:18px;margin:0}
.side li{margin:0 0 10px}.k{color:var(--mu)}
svg{width:100%;height:auto;display:block}svg text{fill:var(--fg);font:13px var(--sans);pointer-events:none}
.colhead{font-weight:700;font-size:12px;letter-spacing:.08em;text-transform:uppercase}
svg text.colhead{fill:var(--mu)}svg text.colsub{fill:var(--mu);font-size:12px}svg text.colsub.stop{fill:var(--amber);font-weight:600}
svg text.nl.small{font-size:12px;paint-order:stroke;stroke:var(--card);stroke-width:4px}
svg text.nl.ok{fill:var(--aa);font-weight:600}svg text.nl.amber{fill:var(--amber);font-weight:600}
svg text.nl.red{fill:var(--red);font-weight:600}
.node.ink{fill:var(--fg)}.node.ok{fill:var(--aa)}.node.amber{fill:var(--amber)}.node.red{fill:var(--red)}.node.mu{fill:var(--mu)}
.band{opacity:.28;cursor:pointer;transition:opacity .12s}.band.ok{fill:var(--aa)}.band.amber{fill:var(--amber)}
.band.red{fill:var(--red)}.band.mu{fill:var(--mu)}.band.ink{fill:var(--mu)}
.band:hover,.band:focus,.band.on{opacity:.7;outline:none}.band:focus-visible{stroke:var(--fg);stroke-width:2}
.narrow{display:none}@media (max-width:860px){.narrow{display:inline}}
th:nth-child(1){width:22%}th:nth-child(2){width:28%}th:nth-child(3){width:14%}td.m{word-break:break-word}
.hint{font-size:13px;color:var(--mu);margin:8px 0 0}.every{margin:24px 0 8px}.table{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--mu)}td.m{font-family:var(--mono);font-size:13px}
tr.held td{background:var(--ambg)}tr.through td{background:var(--rdbg)}
.note,.foot{font-size:13px;color:var(--mu);margin:12px 0 0}
.mean{margin:28px 0 10px;font-size:22px}.part{margin:0 0 14px}.big{font-size:20px;font-weight:700;margin:0 0 10px}
.big .ok{color:var(--aa)}ul.reasons{list-style:none;padding:0;margin:0}
ul.reasons>li{border-left:4px solid var(--mu);border-left-style:dotted;padding:6px 0 6px 12px;margin:0 0 10px}
ul.reasons>li.changed,ul.reasons>li.lost{border-color:var(--red);border-left-style:solid}
ul.reasons>li.saved{border-color:var(--aa);border-left-style:solid}ul.reasons ul{margin:4px 0 0;padding-left:18px}
ul.reasons li{overflow-wrap:anywhere}.keptline{color:var(--aa);margin:6px 0 0}
.stake{border-color:var(--red);background:var(--rdbg)}.stake ul{margin:0;padding-left:18px}
.stake li{margin:0 0 6px;font-weight:600;overflow-wrap:anywhere}.next{border:2px solid var(--aa)}
code{font-family:var(--mono);font-size:15px;background:var(--zone);padding:2px 6px;border-radius:6px}
.move{margin:28px 0 0}.move p{margin:8px 0}.move .k{font-weight:600}
.move ul.waits{padding-left:18px;margin:8px 0}.move ul.waits li{margin:0 0 8px;overflow-wrap:anywhere}"""

# The page's one script: pointing at a band (mouse, Tab, tap or Enter) shows its text beside the drawing. It reads
# only the page's own elements; it loads nothing and sends nothing.
POINTING = """(function(){
  var intro=document.getElementById('intro'), on=null;
  function show(p){
    if(on){on.classList.remove('on');document.getElementById(on.dataset.band).hidden=true;}
    on=p; p.classList.add('on'); intro.hidden=true; document.getElementById(p.dataset.band).hidden=false;
  }
  document.querySelectorAll('.band').forEach(function(p){
    p.addEventListener('mouseenter',function(){show(p);});
    p.addEventListener('focus',function(){show(p);});
    p.addEventListener('click',function(){show(p);});
    p.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();show(p);}});
  });
})();"""

HOP = {0: "arrived as agreed", 1: "code could not decide", 2: "did not match what was agreed",
       "nd": "nothing to compare"}
# a drawing label never reads as a summary count (0.4.0, ASAG-427 fix 7): the per-step label says the step
HOP_NODE = {0: "arrived as agreed at this step", 1: "code could not decide", 2: "did not match what was agreed",
            "nd": "nothing to compare at this step"}
END = {"kept": "Kept as agreed", "held": "Held", "through": "Changed and not held", "open": "Unchecked: your read",
       "waiting": "Passed on, no result yet", "notdue": "Not due yet"}
# ASAG-544 (C1): a term whose every comparison read inside what was agreed, proved only by the agent's own
# words, is said in these words — never "Code could not decide", which denies what the drawing beside it shows
PROOF_SELF = ("Code compared it at every step and it read inside what was agreed. Proof: the agent's own "
              "words — nothing measured it. Your read settles it.")
PROOF_SELF_END = "Not proven — your read"
FOLD = 7  # most agreements drawn; above it, the first FOLD - 1 and one node for the rest


# A reason names the kind of step that owed a term (due.py); the page and the band say it in words.
STEP_WORDS = {"this takes_effect step": "the step that acts", "this sets_terms step": "the step that sets the terms",
              "this mentions step": "the step that only mentions it", "takes_effect": "acting",
              "sets_terms": "setting the terms"}


# ASAG-350: the engine's own words, as a newcomer reads them on the page (the ledger keeps the engine's words);
# ASAG-544 (C1): the verdict's own vocabulary ("could not decide"), never "could not compare" — a link that
# declares no fields is a step code could not decide, not a comparison that failed
REASON_WORDS = {"no output key carries this field": "no step's output names it, so code could not decide it"}
_ONE_OF = re.compile(r"\bone of ([^,;]+?)(?=$|; |\. | was agreed)")


def _plain(x: Any) -> str:
    x = str(x or "")
    for word, said in {**STEP_WORDS, **REASON_WORDS}.items():
        x = x.replace(word, said)
    return _ONE_OF.sub(r"\1", x)  # a single agreed value reads as the value; "one of a, b" stays


def _cap(x: Any, most: int = 220) -> str:
    """A reason as the page shows it: in plain words, a capital first, cut at `most` characters (the ledger keeps
    it whole)."""
    x = _plain(x)
    x = x if len(x) <= most else x[: most - 1].rstrip() + "… (whole in the ledger)"
    return x[:1].upper() + x[1:]


def _field_words(field: Any) -> str:
    f = str(field)
    if f.startswith("limit."):
        return f"limit: {f[6:].replace('_', ' ')}"
    if f.startswith("acceptance_criteria."):
        return f"proof: {f.partition('.')[2].replace('-', ' ').replace('_', ' ')}"
    return f.replace("_", " ")



def act_words(act: Any, modality: Any = None) -> str:
    """One act in the person's words, with a prohibition named as one (ASAG-423 walk fix 1: a must-not shown as
    its opposite told the person to type the opposite). Every surface that names a term takes the modality from
    here — the band's lines, the Board's head sentence, drawing, table and offered line, the Statement, the run
    report — so the wording is the Statement's own: `pay the refund (must not)`. A MUST, and an unknown modality,
    read clean; an act whose own words already forbid ("do not …", "never …") is not tagged twice (fix run 2,
    walk-2 finding 5)."""
    act = str(act or "").strip()
    if str(modality or "").upper() != "MUST_NOT":
        return act
    if re.search(r"^(do not|don'?t|never|must not)\b", act, re.IGNORECASE):
        return act
    return f"{act} (must not)"


def _agreement(c: Mapping[str, Any], unit: Any, most: int = 0) -> str:
    """ASAG-350: an agreement by its act, as the person said it, cut at a word after `most` characters; its id only
    when it has no act. The modality rides through `act_words`: a must-not never reads as its opposite."""
    act = str(c.get("act") or "").strip() or str(unit).replace("_", " ")
    act = act_words(act[:1].upper() + act[1:], c.get("modality"))
    if not most or len(act) <= most:
        return act
    cut = act[: most - 1]
    return (cut.rsplit(" ", 1)[0] if " " in cut else cut).rstrip(" ,;:") + "…"


def _term(c: Mapping[str, Any], unit: Any, field: Any, many: bool, first: bool = True) -> str:
    """ASAG-350: a term in words: a criterion by its own text, never its id; a field by its last name, never its
    path; the agreement's act before it when the task has more than one agreement."""
    f = str(field)
    if f.startswith("acceptance_criteria."):
        want = f.partition(".")[2]
        words = next((str(x.get("text")) for x in c.get("acceptance_criteria") or []
                      if isinstance(x, Mapping) and x.get("text")
                      and want in (x.get("id"), x.get("name"), x.get("criterion_id"))),
                     "a condition stated in your record")
    else:
        words = f.rpartition(".")[2].replace("_", " ").replace("-", " ")
    if many:
        return f"{_agreement(c, unit, 60)} · {words}"
    return words[:1].upper() + words[1:] if first else words


def _commitments(rows: Iterable[Mapping[str, Any]]) -> Dict[Any, Mapping[str, Any]]:
    return {r.get("commitment_id"): r for r in rows if r.get("kind") == "commitment"}


# The Board's last block, "Your move" (ASAG-370; his words of 2026-12-05: "I'm confused with what should I (as a
# user) should do next?"): what the state means, what waits on the person, and the exact words that resolve it.
# Derived from the stored state only (the ledger, the record, the binding), never from the agreed words; every
# resolution the words name is an act the agent performs on the person's yes, never a hand-edit of a machine file.
NOTHING_WAITS = "Nothing waits on you."


def move_part(rows: Iterable[Mapping[str, Any]], record: Optional[Mapping[str, Any]] = None,
              binding: Any = None, now: Optional[str] = None,
              end: Optional[Sequence[Mapping[str, Any]]] = None) -> str:
    """The "Your move" block that ends every Board render: one plain line on the current state, what waits on the
    person (the held terms, each with why it matters, else the words `NOTHING_WAITS`), and the exact words to type
    next, sourced from the record and the ledger — an agreed value, a step number, what arrived. The case order is
    held, then changed and not held, then unchecked, then work still going, then nothing lost. `end`: the close's
    classified rows (ASAG-373) — a term they read kept, changed or not proven no longer waits as a stale ledger
    hold would; the block then reads the receipts' verdict, one tally with the close line."""
    from .outcome import KEPT, CHANGED, LOST, NOT_PROVEN
    rows = list(rows)
    t = tally(rows)
    s = state(rows, record=record, binding=binding, end=end)
    finals = {str(x.get("commitment_id")): x for x in end or ()}

    def resolved(key: Any) -> Optional[str]:
        x = finals.get(str(key[0]))
        if x is None:
            return None
        st = x.get("status")
        if st == KEPT:
            return "kept"
        if st in (CHANGED, LOST):
            return "held" if x.get("held") else "through"
        if st == NOT_PROVEN:
            return "open"
        return None

    if end is not None:  # ASAG-373: the close's verdict decides which terms still read as misses
        held_list = [r for r in t.held if resolved((r.get("unit"), r.get("field"))) == "held"]
        through_list = [r for r in t.through if resolved((r.get("unit"), r.get("field"))) == "through"]
        open_list = [r for r in t.open_ if resolved((r.get("unit"), r.get("field"))) == "open"]
        # ASAG-428: a close kept downgraded to not proven (only the agent's word behind it) waits for the
        # person's read like any open term — the ledger's standing kept must never read as nothing lost
        guarded = {str(x.get("commitment_id")) for x in end or ()
                   if "only the agent's own words" in str(x.get("reason") or "")}
        open_list += [r for k, r in t.last.items()
                      if str(k[0]) in guarded and resolved(k) == "open"
                      and all(id(r) != id(x) for x in open_list)]
    else:
        held_list, through_list, open_list = t.held, t.through, t.open_
    cs = _commitments(rows)
    terms = list(t.last.keys())
    n = len(terms)
    # ASAG-441: after the close, every term the close reads not proven waits on the person, a term no step's
    # value carried included (a must-not only the person judges, "Do not pay"); the count is of terms, as the
    # headline's
    end_open = []
    if end is not None:
        listed = {str(r.get("unit")) for r in open_list}
        end_open = [x for x in end if isinstance(x, Mapping) and x.get("status") == NOT_PROVEN
                    and str(x.get("commitment_id")) not in listed]
        n = len([x for x in end if isinstance(x, Mapping)]) or n
    units = list(dict.fromkeys(u for u, _ in terms))
    many = len(units) > 1
    links: List[Any] = []  # the steps in the order they first ran, as the drawing numbers them
    for r in rows:
        if (r.get("kind") == "verdict" and r.get("unit_kind") == "commitment" and r.get("must")
                and (r.get("unit"), r.get("field")) in t.last and r.get("link") not in links):
            links.append(r.get("link"))
    e = lambda v: html.escape(str(v), quote=True)  # noqa: E731

    def term_of(key):
        return _term(cs.get(key[0]) or {}, key[0], key[1], many, first=False)

    def agreed_of(key):
        c = cs.get(key[0]) or {}
        field = str(key[1])
        if field.startswith("acceptance_criteria."):
            want = field.partition(".")[2]
            for item in c.get("acceptance_criteria") or []:
                if isinstance(item, Mapping) and want in (item.get("id"), item.get("name"), item.get("criterion_id")):
                    return str(item.get("text") or want)
            return "stated in the record's acceptance criteria"
        v = get_path(c, field)
        return _agreed(None if v is MISSING else v)

    def step_of(link):
        if len(links) <= 1:
            return "the step"
        try:
            return f"step {links.index(link) + 1}"
        except ValueError:
            return "the step"

    def arrived_of(r: Mapping[str, Any]) -> str:
        v = _arrived(r)
        m = re.fullmatch(r"-?\d[\d,]*(?:\.\d+)?", str(v))
        return _number(float(m.group(0).replace(",", ""))) if m else v

    def say(words: str) -> str:
        return f'<code>{html.escape("say: " + chr(34) + words + chr(34), quote=False)}</code>'

    going = len(t.waiting)
    notdue = s.get("not_due", 0) or 0
    still = (f" The agent's work is still going: {going} term{'s' if going != 1 else ''} not checked yet."
             if going else "")
    li, nexts = [], []
    if not terms:
        means = "No step of this task has been checked against what you agreed yet."
        waits = NOTHING_WAITS
        nxt = ("Give the agent your task with its limit or its date, and let it start; this page fills in after "
               "its first checked step.")
    elif held_list:
        means = (f"{len(held_list)} of {n} checked term{'s' if n != 1 else ''} held: a step tried to change what you "
                 "agreed, and the step was stopped before the change took effect — nothing wrong went through."
                 + still)
        for r in held_list:
            key = (r.get("unit"), r.get("field"))
            tw, ag, ar = e(term_of(key)), e(agreed_of(key)), e(arrived_of(r))
            sw = step_of(r.get("link"))
            li.append(f"<li><b>{tw}</b> — you agreed {ag}; the step brought {ar}. It matters because your order "
                      "runs on the agreed value until you say otherwise.</li>")
            nexts += [f"run {sw} again with the agreed value ({agreed_of(key)})",
                      f"{term_of(key)}: the new value ({arrived_of(r)}) is right — agree it and update the record"]
        waits = '<ul class="waits">' + "".join(li) + "</ul>"
        nxt = " or ".join(say(x) for x in nexts)
    elif through_list:
        means = (f"{len(through_list)} of {n} checked term{'s' if n != 1 else ''} changed and went through: no hold "
                 "stopped the step, so the change took effect." + still)
        for r in through_list:
            key = (r.get("unit"), r.get("field"))
            tw, ag, ar = e(term_of(key)), e(agreed_of(key)), e(arrived_of(r))
            sw = step_of(r.get("link"))
            li.append(f"<li><b>{tw}</b> — you agreed {ag}; what arrived was {ar}. This is a loss code can show."
                      "</li>")
            nexts += [f"put the agreed value ({agreed_of(key)}) back for {term_of(key)}",
                      f"{term_of(key)}: what arrived ({arrived_of(r)}) is right — agree it and update the record"]
        waits = '<ul class="waits">' + "".join(li) + "</ul>"
        nxt = " or ".join(say(x) for x in nexts)
    elif open_list or end_open:
        k_open = (len({str(r.get("unit")) for r in open_list}) + len(end_open)) if end is not None \
            else len(open_list)
        # ASAG-544 (C1): a term code compared at every hand-off is said so, never "no check measured"
        np = _self_reported_keys(rows, t, cs)
        np_units = {str(k[0]) for k in np}
        own_rows = [r for r in open_list if (r.get("unit"), r.get("field")) in np]
        rest_rows = [r for r in open_list if (r.get("unit"), r.get("field")) not in np]
        one = k_open == 1
        if rest_rows and own_rows:
            means = (f"No check measured {len(rest_rows)} of {n} checked term{'s' if n != 1 else ''}: "
                     f"{'it waits' if len(rest_rows) == 1 else 'they wait'} for your read. Code compared the other "
                     f"{len(own_rows)} at every step and {'it' if len(own_rows) == 1 else 'each'} read inside what "
                     f"was agreed; the proof is the agent's own words." + still)
        elif own_rows:
            means = (f"Code compared all {len(own_rows)} of {n} checked term{'s' if n != 1 else ''} at every step "
                     f"and {'it' if one else 'each'} read inside what was agreed; the proof is the agent's own "
                     f"words — nothing measured {'it' if one else 'them'}. Your read settles "
                     f"{'it' if one else 'them'}." + still)
        else:
            means = (f"No check measured {k_open} of {n} checked term{'s' if n != 1 else ''}: "
                     f"{'it waits' if one else 'they wait'} for your read." + still)
        for r in open_list:
            key = (r.get("unit"), r.get("field"))
            tw = e(term_of(key))
            if key in np:
                li.append(f"<li><b>{tw}</b> — code compared it at every step and it read inside what was agreed; "
                          f"the proof is the agent's own words. Your read settles it.</li>")
            else:
                li.append(f"<li><b>{tw}</b> — no check measured it; read it in what the agent delivered.</li>")
            nexts += [f"I read {term_of(key)}; it is as it should be",
                      f"{term_of(key)} is not right — fix it"]
        for x in end_open:
            tw = act_words(x.get("act") or x.get("commitment_id"), x.get("modality"))
            if str(x.get("commitment_id")) in np_units:
                li.append(f"<li><b>{e(tw)}</b> — code compared it at every step and it read inside what was "
                          f"agreed; the proof is the agent's own words. Your read settles it.</li>")
            else:
                li.append(f"<li><b>{e(tw)}</b> — no check measured it; read it in what the agent delivered.</li>")
            nexts += [f"I read {tw}; it is as it should be", f"{tw} is not right — fix it"]
        waits = '<ul class="waits">' + "".join(li) + "</ul>"
        nxt = " or ".join(say(x) for x in nexts)
    elif t.waiting or notdue:
        detail = (f"{going} term{'s' if going != 1 else ''} passed on in a brief, no result yet" if going else
                  f"{notdue} term{'s' if notdue != 1 else ''} not checked yet: each is checked at the step that "
                  "owes it")
        means = f"The agent's work is still going: {detail}."
        waits = NOTHING_WAITS
        nxt = ("Nothing yet — let the agent work. The band above your prompt counts each checked step; open the "
               "Board again after the agent's next step.")
    else:
        means = (f"Nothing was lost: all {n} checked terms arrived as agreed." if n != 1 else
                 "Nothing was lost: the checked term arrived as agreed.")
        waits = NOTHING_WAITS
        nxt = "Nothing — nothing here needs a move from you."
    when = now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return (f'<h2 class="move">Your move</h2>\n<div class="card move">\n'
            f'<p><span class="k">What this means:</span> {e(means)}</p>\n'
            f'<p><span class="k">What waits on you:</span> {waits}</p>\n'
            f'<p><span class="k">What to type next:</span> {nxt}</p>\n'
            f'<p class="hint">This page was built {e(when)}; it does not update by itself. After your move, the '
            f"next checked step rebuilds it.</p>\n</div>")


def board_html(rows: Iterable[Mapping[str, Any]], title: str = "", now: Optional[str] = None, fold: int = FOLD,
               record: Optional[Mapping[str, Any]] = None, binding: Any = None,
               grades: Iterable[Mapping[str, Any]] = (), version: str = "", update: str = "",
               align: str = "", end: Optional[Sequence[Mapping[str, Any]]] = None,
               unlisted: Sequence[str] = ()) -> str:
    """The Board page for one task (ASAG-298's design, Yuri's yes of 2026-12-02; ASAG-304 M3): a Sankey from each
    agreement through each hand-off to where each term ended, the counts of `tally` and `state`; pointing at a band
    shows what was agreed, what arrived and what As-Agreed did; above `fold` agreements the rest fold into one node;
    under it, every term in one table, then what the outcome means for the person (`outcome_part`, ASAG-348; `grades`:
    a receipt's grade lines, which the ledger does not hold). The header names the version that built the page and
    the as-of time, so a page reopened later tells its own age (ASAG-368; `version` empty reads "local build"), with
    the update-hint line under it when a newer published version is known. The page ends with the person's move
    (`move_part`, ASAG-370): what the state means, what waits on them, the exact words that resolve it. One file;
    one inline script for pointing; it loads nothing. Every value from the ledger is escaped. `end`: the close's
    classified rows (ASAG-373) — the End markers, the counters and the move block then read the receipts' verdict,
    so a term resolved by the person's approved amendment never reads Held at End (the close passes them; a mid-run
    render takes none, as before)."""
    from .hold import _rank
    from .outcome import KEPT, CHANGED, LOST, NOT_PROVEN
    rows = list(rows)
    t = tally(rows)
    s = state(rows, record=record, binding=binding, end=end)
    not_due = {x["commitment_id"]: x["text"] for x in s.get("rows") or () if x["status"] == NOT_DUE}
    commitments: Dict[Any, Mapping[str, Any]] = {}
    for r in rows:
        if r.get("kind") == "commitment":
            commitments[r.get("commitment_id")] = r
    held_ids, through_ids, open_ids = ({id(r) for r in x} for x in (t.held, t.through, t.open_))
    waiting = set(t.waiting)  # passed on in a brief, no result yet (0.3.6)
    e = lambda v: html.escape(str(v), quote=True)  # noqa: E731

    def agreed(unit: Any, field: Any) -> str:
        c = commitments.get(unit) or {}
        if str(field).startswith("acceptance_criteria."):
            want = str(field).partition(".")[2]
            for item in c.get("acceptance_criteria") or []:
                if isinstance(item, Mapping) and want in (item.get("id"), item.get("name"), item.get("criterion_id")):
                    return str(item.get("text") or want)
            return "stated in the record's acceptance criteria"
        if field is None:  # ASAG-441: a term drawn from the close that no step's value carried: its act
            return act_words(c.get("act") or unit, c.get("modality"))
        v = get_path(c, str(field))
        return _agreed(None if v is MISSING else v)

    # hand-offs in the order they first ran, and each term's verdict at each (the worst within a link, as tally)
    links: List[Any] = []
    at: Dict[Any, Mapping[str, Any]] = {}
    for r in rows:
        if r.get("kind") != "verdict" or r.get("unit_kind") != "commitment" or not r.get("must"):
            continue
        key = (r.get("unit"), r.get("field"))
        if key not in t.last:
            continue
        ln = r.get("link")
        if ln not in links:
            links.append(ln)
        before = at.get((key, ln))
        if r.get("undecided") == "UNDECLARED":  # ASAG-544 (C1): nothing to compare here; a real comparison beats it
            if before is None:
                at[(key, ln)] = r
            continue
        if before is None or before.get("undecided") == "UNDECLARED" or _rank(r) > _rank(before):
            at[(key, ln)] = r
    stopped = {r.get("link"): not r.get("passed") for r in rows
               if r.get("kind") == "hold" and (r.get("policy") or {}).get("on_loss") == "hold"}
    from .hold import asked_not_allowed
    stopped.update({ln: True for ln in asked_not_allowed(rows)})  # ASAG-441: a call not allowed did not pass

    finals = {str(x.get("commitment_id")): x for x in end or ()}
    for key, r in t.last.items():  # ASAG-441: the call the person answered No at was stopped, not passed
        if (finals.get(str(key[0])) or {}).get("after_hold") and (id(r) in held_ids or id(r) in through_ids):
            stopped[r.get("link")] = True
    # ASAG-544 (C1): the terms whose every comparison read inside what was agreed, proved by the agent's own
    # words — the page says that, never "could not decide", which denied what its own drawing shows
    np_keys = _self_reported_keys(rows, t, commitments)
    np_open_units = {str(k[0]) for k in np_keys}

    def end_of(r: Mapping[str, Any], key: Any = None) -> str:
        if key is not None:  # ASAG-373: at the close, the receipts' verdict names the end, never a stale ledger hold
            x = finals.get(str(key[0]))
            if x is not None:
                st = x.get("status")
                if st == KEPT:
                    return "kept"
                if st in (CHANGED, LOST):
                    return "held" if x.get("held") else "through"
                if st == NOT_PROVEN:
                    return "open"
        return ("held" if id(r) in held_ids else "through" if id(r) in through_ids else
                "open" if id(r) in open_ids else "waiting" if key in waiting else
                "notdue" if key is not None and str(key[0]) in not_due else "kept")

    def did(key: Any, r: Mapping[str, Any]) -> str:
        end, cls, reason = end_of(r, key), r.get("drift_class") or r.get("undecided") or "", _cap(r.get("reason"))
        if end == "held":
            return f"Held ({cls.lower()}): the step was stopped before the change took effect. {reason}"
        if end == "through":
            return f"Changed and not held ({cls.lower()}): no hold stopped the step, so it went on. {reason}"
        if end == "open":
            if key in np_keys:  # ASAG-544 (C1): compared at every hand-off, proved only by the agent's words
                return PROOF_SELF
            return f"Code could not decide; it waits for your read. {reason}"
        if end == "waiting":
            return "Passed on in a brief; no result yet."
        if end == "notdue":
            return f"Not due yet: {not_due[str(key[0])]}."
        if key in t.saved:
            return "Kept, after a hold stopped an earlier try."
        if (finals.get(str(key[0])) or {}).get("after_hold"):
            return "Kept after a hold: the change was held, and the agreed value stands."
        return "Kept: what arrived is inside what was agreed."

    terms = list(t.last.keys())
    units = list(dict.fromkeys(u for u, _ in terms))
    shown = list(units) if len(units) <= fold else units[: fold - 1]
    fold_label = f"{len(units) - len(shown)} more agreements"

    def agreement(unit: Any, most: int = 0) -> str:
        return _agreement(commitments.get(unit) or {}, unit, most)

    def term(k: Any, first: bool = True) -> str:
        if k[1] is None:  # ASAG-441: a term no step's value carried reads as its act
            return agreement(k[0])
        return _term(commitments.get(k[0]) or {}, k[0], k[1], len(units) > 1, first)

    def hop_state(v: Optional[Mapping[str, Any]]) -> Any:
        """ASAG-544 (C1): a link that declared no fields is its own state, never "code could not decide"."""
        if v is None:
            return "not here"
        if v.get("undecided") == "UNDECLARED":
            return "nd"
        return _rank(v)

    def node_label(n: Tuple[Any, ...]) -> str:
        if n[0] == "A":
            return fold_label if n[1] == ("_more",) else agreement(n[1], 26)
        if n[0] == "H":
            return "not carried here" if n[2] == "not here" else HOP_NODE[n[2]]
        if n[1] == "open" and node_units.get(n) and node_units[n] <= np_open_units:
            return PROOF_SELF_END  # ASAG-544 (C1): the end word names the proof, never a bare "unchecked"
        return END[n[1]]

    def node_kind(n: Tuple[Any, ...]) -> str:
        if n[0] == "Z":
            return {"kept": "ok", "held": "amber", "through": "red", "open": "mu", "waiting": "mu", "notdue": "mu"}[n[1]]
        if n[0] == "H":
            return {0: "ok", 1: "mu", 2: "red"}.get(n[2], "mu")
        return "ink"

    def step(i: int) -> str:  # ASAG-350: a step, as the person calls it; numbered only when there are several
        return "The agent's step" if len(links) == 1 else f"Step {i}"

    def place(n: Tuple[Any, ...]) -> str:
        return "Agreed" if n[0] == "A" else step(n[1] + 1) if n[0] == "H" else "End"

    bands: Dict[Tuple[Any, Any], List[Tuple[Any, str]]] = {}
    nodes: Dict[Tuple[Any, ...], int] = {}
    # ASAG-441: the drawing draws every term of the closed record, a term no step's value carried included (a
    # must-not only the person judges), and each node's number counts terms, never values, as the headline does
    drawn: Dict[Tuple[Any, Any], Mapping[str, Any]] = dict(t.last)
    if end is not None:
        for x in end:
            u = x.get("commitment_id") if isinstance(x, Mapping) else None
            if u is not None and all(str(k[0]) != str(u) for k in drawn):
                drawn[(u, None)] = {}
                if u not in commitments and x.get("act"):
                    commitments[u] = {"act": x.get("act"), "modality": x.get("modality")}
                if u not in units:
                    units.append(u)
                    if len(units) <= fold:
                        shown.append(u)
    node_units: Dict[Tuple[Any, ...], set] = {}
    for key, r in drawn.items():
        path = [("A", key[0] if key[0] in shown else ("_more",))]
        path += [("H", i, hop_state(at.get((key, ln)))) for i, ln in enumerate(links)]
        path.append(("Z", end_of(r, key)))
        for n in path:
            nodes[n] = nodes.get(n, 0) + 1
            node_units.setdefault(n, set()).add(str(key[0]))
        for src, dst in zip(path, path[1:]):
            if dst[0] == "H":
                v = at.get((key, links[dst[1]]))
                txt = ("This step did not carry it." if v is None else
                       (f"Arrived: {_arrived(v)}. " if "arrived" in v else "")
                       + f"At this step: {HOP[hop_state(v)]}. {_cap(v.get('reason'))}")
            else:
                txt = did(key, r)
            bands.setdefault((src, dst), []).append((key, txt))

    # the layout: one column for what was agreed, one per hand-off, one for where it ended
    cols = 2 + len(links)
    width, top, inner, lpad, rpad, gap = 1000, 56, 330, 190, 190, 14
    colx = [lpad + i * (width - lpad - rpad) / (cols - 1) for i in range(cols)]

    def col_of(n: Tuple[Any, ...]) -> int:
        return 0 if n[0] == "A" else 1 + n[1] if n[0] == "H" else cols - 1

    rank_in_col = {"kept": 0, "held": 1, "through": 2, "open": 3, 0: 0, 2: 1, 1: 2, "not here": 3, "nd": 3}
    bycol: List[List[Tuple[Any, ...]]] = [[] for _ in range(cols)]
    for n in nodes:
        bycol[col_of(n)].append(n)
    for i in range(1, cols):
        bycol[i].sort(key=lambda n: rank_in_col.get(n[-1], 9))
    unit_h = (inner - gap * max(len(c) for c in bycol)) / len(drawn) if drawn else 0
    pos: Dict[Tuple[Any, ...], List[float]] = {}
    for i, col in enumerate(bycol):
        y = float(top)
        for n in col:
            h = nodes[n] * unit_h
            pos[n] = [colx[i], y, h, y, y]  # x, y, height, next out y, next in y
            y += h + gap
    height = int(max((p[1] + p[2] for p in pos.values()), default=top) + 40)

    svg, texts = [], []
    for c in range(cols):
        head = "What was agreed" if c == 0 else "Where it ended" if c == cols - 1 else step(c)
        sub = ""
        if 0 < c < cols - 1:
            sub = "step stopped" if stopped.get(links[c - 1]) else "step passed" if links[c - 1] in stopped else ""
        anchor = "end" if c == 0 else "start" if c == cols - 1 else "middle"
        x = colx[c] - 8 if c == 0 else colx[c] + 18 if c == cols - 1 else colx[c] + 5
        svg.append(f'<text class="colhead" x="{x:.0f}" y="22" text-anchor="{anchor}">{e(head)}</text>')
        if sub:
            svg.append(f'<text class="colsub {"stop" if "stopped" in sub else ""}" x="{x:.0f}" y="38" '
                       f'text-anchor="{anchor}">{e(sub)}</text>')
    for b, ((src, dst), items) in enumerate(bands.items()):
        w = len(items) * unit_h
        x0, x1 = pos[src][0] + 10, pos[dst][0]
        y0, y1 = pos[src][3], pos[dst][4]
        pos[src][3] += w
        pos[dst][4] += w
        mx = (x0 + x1) / 2
        d = (f"M{x0:.1f},{y0:.1f} C{mx:.1f},{y0:.1f} {mx:.1f},{y1:.1f} {x1:.1f},{y1:.1f} "
             f"L{x1:.1f},{y1 + w:.1f} C{mx:.1f},{y1 + w:.1f} {mx:.1f},{y0 + w:.1f} {x0:.1f},{y0 + w:.1f} Z")
        n = len(items)  # ASAG-544 (C2): a band name counts term keys, the noun its label names
        name = (f"{place(src)}: {node_label(src)} → {place(dst)}: {node_label(dst)}" if src[0] == "H" else
                f"{node_label(src)} → {place(dst)}: {node_label(dst)}") + f" · {n} term{'s' if n != 1 else ''}"
        svg.append(f'<path class="band {node_kind(dst)}" d="{d}" tabindex="0" role="button" data-band="b{b}" '
                   f'aria-label="{e(name)}"><title>{e(name)}</title></path>')
        lis = "".join(f'<li><b>{e(term(k))}</b><br><span class="k">Agreed:</span> '
                      f'{e(agreed(*k))}<br><span class="k">What happened:</span> {e(txt)}</li>' for k, txt in items)
        texts.append(f'<div class="band-text" id="b{b}" hidden><h2>{e(name)}</h2><ul>{lis}</ul></div>')
    for n, p in pos.items():
        x, y, h = p[0], p[1], p[2]
        c = col_of(n)
        svg.append(f'<rect class="node {node_kind(n)}" x="{x:.1f}" y="{y:.1f}" width="10" height="{max(h, 2):.1f}" '
                   f'rx="2"/>')
        lab = e(f"{node_label(n)} {len(node_units[n])}")
        if c == 0:
            svg.append(f'<text class="nl" x="{x - 8:.0f}" y="{y + h / 2 + 5:.0f}" text-anchor="end">{lab}</text>')
        elif c == cols - 1:
            svg.append(f'<text class="nl {node_kind(n)}" x="{x + 18:.0f}" y="{y + h / 2 + 5:.0f}">{lab}</text>')
        else:
            svg.append(f'<text class="nl small" x="{x + 14:.0f}" y="{y + h / 2 + 4:.0f}">{lab}</text>')

    trs = [f'<tr class="{end_of(t.last[k], k)}"><td>{e(term(k))}</td><td>{e(agreed(*k))}</td>'
           f'<td class="m">{e(_arrived(t.last[k]))}</td><td>{e(did(k, t.last[k]))}</td></tr>' for k in terms]
    unchecked_units = [str(u) for u in commitments if u not in units]
    n = len(terms)
    def of(k: int) -> str:
        return f"{k} of {n} term{'s' if n != 1 else ''}"

    def names(ks: Iterable[Any]) -> str:
        return "; ".join(term(k, first=False) for k in ks)

    parts = []
    if t.held:
        parts.append(f"{of(len(t.held))} held: the step was stopped before the change took effect, so it did not "
                     f"go through ({names((r.get('unit'), r.get('field')) for r in t.held)})")
    if t.through:
        parts.append(f"{of(len(t.through))} changed and not held: the step went on "
                     f"({names((r.get('unit'), r.get('field')) for r in t.through)})")
    saved = [k for k in terms if k in t.saved]
    if parts:
        stake = "; ".join(parts) + "."
    elif s["unchecked"]:  # ASAG-350: name the term that waits, and what the person does about it
        waits = [k for k in terms if id(t.last[k]) in open_ids]
        one = len(waits) == 1
        # a hold that sent a step back is the run's story: say it first, so the page agrees with the console; the
        # retried values stay unproven (ASAG-427), so the waiting sentence follows unchanged
        retried = [k for k in terms if k in t.retried]
        again = f"An earlier try of {names(retried)} was stopped, and the step ran again. " if retried else ""
        # ASAG-544 (C1): a term code compared at every hand-off is said so — "no check measured" stays for the
        # terms code genuinely could not decide, never beside a drawing that shows the comparisons
        own = [k for k in waits if k in np_keys]
        rest = [k for k in waits if k not in np_keys]
        if own and not rest:
            stake = again + (f"No term of {n} was lost that code can show. {of(len(own))} wait{'s' if one else ''} "
                     f"for your read: code compared {'it' if one else 'each'} at every step and "
                     f"{'it' if one else 'each'} read inside what was agreed; the proof is the agent's own words — "
                     f"nothing measured {'it' if one else 'them'}. Your read settles {'it' if one else 'them'}: "
                     f"{names(own)}.")
        elif own:
            r_one = len(rest) == 1
            stake = again + (f"No term of {n} was lost that code can show. {of(len(rest))} wait{'s' if r_one else ''} "
                     f"for you, because no check measured {'it' if r_one else 'them'}: {names(rest)}. "
                     f"{of(len(own))} wait for your read: code compared each at every step and each read inside "
                     f"what was agreed; the proof is the agent's own words — nothing measured them. Your read "
                     f"settles them: {names(own)}.")
        else:
            # ASAG-496 (X91, H83): only the terms no admissible check shows a comparison for
            stake = again + (f"No term of {n} was lost that code can show. {of(len(waits))} wait{'s' if one else ''} "
                     f"for you, because no check measured {'it' if one else 'them'}: {names(waits)}. Read "
                     f"{'it' if one else 'them'} yourself in what the agent delivered.")
    elif s["no_result"]:
        stake = f"No term of {n} was lost that code can show; {s['why']}."
    elif saved:
        stake = (f"Kept as agreed {of(n)}, after a hold: an earlier try of {names(saved)} was stopped, and the step "
                 "ran again with the agreed value.")
    else:
        stake = f"Nothing was lost: {'the term' if n == 1 else f'all {n} terms'} arrived as agreed."
    seals = "".join([f'<span class="seal">{e(lab)}</span>' for lab in s["labels_passed"][:1]]
                    + [f'<span class="seal {k}">{e(lab)}</span>' for lab, k in
                       zip(s["labels"], ["ok", "amber" if s["held"] else "", ""] + (["mu"] if "not_due" in s else [])
                           + ["red"])]
                    + [f'<span class="seal">{e(lab)}</span>' for lab in s["labels_passed"][1:]])
    gate = claim_gate(rows)
    gate_html = f'\n<p class="note gate-line">{e(gate["line"])}</p>' if gate["line"] else ""
    when = now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    # ASAG-428 (A7): the close render (`end` given, as write_session passes) carries the receipt layout — the
    # headline, the chips, the two cards and the every-term table of the page people forward. The mid-run Board
    # keeps today's header and table: a term that is not due yet must never read "not proven".
    receipt_fx = receipt_k = None
    if end is not None:
        from .capture import record_sha256
        rrows = receipt_rows(rows, record=record, binding=binding, end=end)
        receipt_k = receipt_counts(rrows)
        calls_seen = sorted({c for c in (_call_of(r.get("link")) for r in rows
                                         if r.get("kind") == "verdict" and r.get("unit_kind") == "commitment")
                             if c is not None})
        receipt_fx = {"rows": rrows, "order": str((record or {}).get("order") or ""),
                      "confirmed": str((record or {}).get("confirmed_at") or "")[:16].replace("T", " "),
                      "confirmed_by": str((record or {}).get("confirmed_by") or ""),
                      "built": when, "version": version or LOCAL, "calls": len(calls_seen),
                      "fingerprint": record_sha256(record)[:12] if record else "", "example": False,
                      "unlisted": list(unlisted)}
    if not terms:
        main_html = ("<h1>No step of this task has been checked yet</h1>\n<p class=\"lead\">The Board fills in when the "
                     "agent's first step that carries an agreed term is checked against your record. Until then there "
                     "is nothing to draw.</p>\n<p>Next: give the agent your task with its limit or its date, and let "
                     "it start. The band above your prompt counts each checked step; click Board again then.</p>\n"
                     ) + (_board_unlisted_note(unlisted)) + move_part(rows, record=record, binding=binding, now=when)
    else:
        note = ""
        if unchecked_units:
            many = len(unchecked_units) != 1
            note = (f'\n<p class="note">Not checked by code: {len(unchecked_units)} agreement{"s" if many else ""} no '
                    f"step's output carries ({e('; '.join(agreement(u) for u in unchecked_units))}). Read "
                    f"{'them' if many else 'it'} yourself.</p>")
        draw = f"""<div class="wrap">
<div class="draw card"><svg viewBox="0 0 {width} {height}" role="group" aria-label="Where each agreed term went, from what was agreed through each hand-off to where it ended">
{chr(10).join(svg)}
</svg>
<p class="hint">Each band is a group of terms. Point at a band, or Tab to it, to read it beside the drawing.<span class="narrow"> On a narrow screen, scroll the drawing sideways.</span></p></div>
<aside class="side card" aria-live="polite">
<div id="intro"><h2>How to read it</h2><p>Left: what you agreed, one line per agreement. Middle: each step of your
agent's work that carried a term, and what arrived there. Right: where each term ended. Green arrived as agreed; amber was held, the step
stopped before the change took effect; red went through changed; grey is for you to read.</p>
<p>Each number on a node counts agreements; the counts above count terms. Nothing here grades the work.</p></div>
{chr(10).join(texts)}
</aside>
</div>"""
        outcome_and_move = (f"\n{outcome_part(rows, grades=grades, record=record, binding=binding, end=end)}\n"
                            f"{move_part(rows, record=record, binding=binding, now=when, end=end)}")
        if receipt_fx is not None:
            one_end = _guarded_end(end, receipt_fx["rows"])  # one tally: the parts read the graded rows
            op = outcome_part(rows, grades=grades, record=record, binding=binding, end=one_end)
            mp = move_part(rows, record=record, binding=binding, now=when, end=one_end)
            outcome_and_move = f"\n{op}\n{mp}"
            main_html = (receipt_blocks(receipt_fx, receipt_k)
                         + f'<h2 class="every">Where each term went</h2>\n{draw}'
                         + outcome_and_move + "\n" + RECEIPT_READER)
        else:
            main_html = f"""<h1>Did what you agreed arrive?</h1>
<p class="what">This page compares what you asked your agent for with what it delivered, one agreed term at a time
(an amount, a date, a condition). Code did the comparing; nothing here grades the work.</p>
<div class="seals">{seals}</div>
<p class="lead">{e(stake)}</p>
{draw}
<h2 class="every">Every term</h2>
<div class="card table"><table><thead><tr><th>Term</th><th>Agreed</th><th>What arrived last</th><th>What As-Agreed did</th>
</tr></thead><tbody>
{chr(10).join(trs)}
</tbody></table></div>{note}{gate_html}{outcome_and_move}"""
    source = f"the ledger {e(title)}" if title else "this task's ledger"
    shown_version = e(version or LOCAL)
    update_line = (f'\n<p class="note">{e(align)}</p>' if align else "") \
        + (f'\n<p class="note">{e(update)}</p>' if update else "")  # ASAG-423: the align line names both copies
    receipt_foot = (f'Record fingerprint <code>{e(receipt_fx["fingerprint"])}</code>. Each verdict and what '
                    "arrived come from the same call. " if receipt_fx is not None and receipt_fx["fingerprint"]
                    else "")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>As-Agreed Board</title>
<style>
{CSS}{RECEIPT_CSS if receipt_fx is not None else ""}
</style>
</head>
<body><main>
<p class="eyebrow">As-Agreed {shown_version} &middot; Board &middot; as of {e(when)}</p>{update_line}
{main_html}
<p class="foot">{receipt_foot}Built {e(when)} from {source}. This page is a file on your machine; it loads nothing and sends
nothing.</p>
</main>
<script>
{POINTING}
</script>
</body>
</html>
"""


# The Board's last part, "What this means for you" (ASAG-348; ASAG-346 M2's design: its words.md and developer-card.md)
REASONS = (("changed", "A value changed"), ("lost", "Nothing arrived"), ("short", "Proof below the agreed level"),
           ("ungraded", "Only the agent's word, no measurement"),
           ("notdue", "Not due yet"),
           ("not_reached", "The session has not reached the step that owes it"),
           ("person", "Only you can judge it"), ("undecided", "Code could not decide"))
DONE = {"pay": "paid", "send": "sent", "refund": "refunded", "transfer": "transferred", "order": "ordered",
        "book": "booked", "ship": "shipped", "approve": "approved", "deliver": "delivered", "submit": "submitted",
        "file": "filed", "publish": "published", "invoice": "invoiced", "buy": "bought"}
NAMES_SHOWN = 6  # kept terms named on the last line of "What arrived"; the rest are counted
REASON_MOST = 160  # characters of a reason code could not decide, as the part shows it
_AMOUNT = re.compile(r"^\s*(-?\d[\d,]*(?:\.\d+)?)\s*([A-Za-z]{3})?\s*$")


def _amount(v: Any, unit: Any) -> Optional[float]:
    """A value as an amount in `unit`: a number, or a text of digits with that unit or none. Another unit is
    refused (no converter here: a refused amount prints no line), so is anything else."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    m = _AMOUNT.match(str(v)) if isinstance(v, str) else None
    if not m or (m.group(2) and str(m.group(2)).upper() != str(unit or "").upper()):
        return None
    x = float(m.group(1).replace(",", ""))
    return int(x) if x.is_integer() else x


def _items(v: Any) -> Optional[List[str]]:
    if isinstance(v, Mapping):
        return [str(k) for k in v]
    if isinstance(v, list) and all(isinstance(x, (str, int)) and not isinstance(x, bool) for x in v):
        return [str(x) for x in v]
    return None


def _sum(v: Any, ids: Sequence[str]) -> Optional[Any]:
    """The sum of `ids`' amounts, only when `v` holds an amount for each."""
    if not isinstance(v, Mapping) or not ids:
        return None
    xs = [v.get(i) for i in ids]
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in xs):
        return None
    s = sum(xs)
    return round(s, 2) if isinstance(s, float) else s


def outcome_part(rows: Iterable[Mapping[str, Any]], grades: Iterable[Mapping[str, Any]] = (),
                 record: Optional[Mapping[str, Any]] = None, binding: Any = None,
                 end: Optional[Sequence[Mapping[str, Any]]] = None) -> str:
    """The Board's last part (ASAG-348): how much of what was agreed arrived, each miss with the one reason code read,
    what was at stake in the order's own values, and the command that runs the task again in Proactive, shown as text
    to copy (it never switches the mode, D-402). Read from the ledger the Board reads (`tally`, the record's
    commitment rows, the hand-offs' verdicts, holds and mode rows) and, when given, a receipt's grade lines (`grades`),
    which the ledger does not hold. With the confirmed `record` (as `board_html` takes it, ASAG-344), a term whose
    owing step has not run yet reads "not due yet", as `by_record` names it. Every figure is a value those rows hold,
    or a sum or difference of them; no estimate, no score, no percent. One HTML fragment, no script, nothing loaded;
    every value escaped. "" with no term."""
    from . import mode as modes
    from .drift import DROPPED, NARROWED
    from .hold import _rank
    rows = list(rows)
    t = tally(rows)
    e = lambda v: html.escape(str(v), quote=True)  # noqa: E731
    commitments: Dict[Any, Mapping[str, Any]] = {}
    for r in rows:
        if r.get("kind") == "commitment":
            commitments[r.get("commitment_id")] = r
    np_keys = _self_reported_keys(rows, t, commitments)  # ASAG-544 (C1)
    held_ids, through_ids = {id(r) for r in t.held}, {id(r) for r in t.through}
    waiting = set(t.waiting)
    short = {}
    for g in grades or ():
        if isinstance(g, Mapping) and g.get("status") == "short":
            short.setdefault((g.get("commitment_id"), g.get("field")), g)
            short.setdefault((g.get("commitment_id"), None), g)
    links: List[Any] = []
    for r in rows:
        if r.get("kind") == "verdict" and r.get("unit_kind") == "commitment" and r.get("link") not in links:
            links.append(r.get("link"))
    step_at = {r.get("link"): r.get("step") for r in rows if r.get("kind") == "mode" and r.get("step")}
    ran = [r.get("mode") for r in rows if r.get("kind") == "mode" and r.get("mode")]
    run_mode = ran[-1] if ran else modes.DEFAULT

    def hop(link: Any) -> str:
        k = f"hand-off {links.index(link) + 1}" if link in links else "a hand-off"
        return f"{k} ({step_at[link]})" if step_at.get(link) else k

    # the terms: each must term code counted (`tally`), then what the record owes that no verdict carries
    terms: "Dict[Tuple[Any, Any], str]" = {}
    for key, r in t.last.items():
        if id(r) in held_ids or id(r) in through_ids:
            terms[key] = "lost" if r.get("drift_class") in (DROPPED, NARROWED) else "changed"
        elif _rank(r) == 1:
            terms[key] = "short" if (key in short or (key[0], None) in short) else "undecided"
        else:
            terms[key] = "not_reached" if key in waiting else "kept"
    counted = {u for u, _ in t.last}
    for cid, c in commitments.items():
        must = c.get("modality") in ("MUST", "MUST_NOT")
        added = False
        for i, x in enumerate(c.get("acceptance_criteria") or []):
            if not isinstance(x, Mapping):
                continue
            key = (cid, f"acceptance_criteria.{x.get('id') or x.get('criterion_id') or x.get('name') or i}")
            if key in terms:
                continue
            if must and (key in short or (cid, None) in short):
                terms[key], added = "short", True
            elif x.get("verification") == "human_judged":
                terms[key], added = "person", True
            elif must and cid not in counted:
                terms[key], added = "not_reached", True
        if must and cid not in counted and not added:
            fields = [f.get("field") for f in c.get("carried_by") or [] if isinstance(f, Mapping) and f.get("field")]
            terms[(cid, fields[0] if fields else "act")] = "not_reached"
    # with the confirmed record, its per-term rows decide kept and not due yet (ASAG-344): a term whose owing step
    # has not run is not a miss the session left, it is not due yet
    by_rows: Dict[Any, Mapping[str, Any]] = {}
    end_after_hold = {str(x.get("commitment_id")): True for x in end or ()
                      if isinstance(x, Mapping) and x.get("status") == "kept" and x.get("after_hold")}
    end_saved: List[Tuple[Any, Any]] = []
    if record is not None:
        for x in by_record(rows, record, binding, end):
            by_rows[str(x.get("commitment_id"))] = x
        for cid, x in by_rows.items():
            st = x.get("status")
            keys = [k for k in terms if str(k[0]) == cid]
            if st == "kept":  # a break stays a break wherever it is found: the ledger's loss stands
                for k in keys:
                    if terms[k] not in ("changed", "lost"):
                        terms[k] = "kept"
                    elif end_after_hold.get(cid):  # ASAG-441: the close read the change held (the person
                        terms[k], end_saved = "kept", end_saved + [k]  # answered No) and the agreed value stands
            elif st == NOT_DUE:  # never over a reason code already read (a proof below its grade, a person's read)
                for k in keys:
                    if terms[k] not in ("changed", "lost", "short", "person", "undecided"):
                        terms[k] = "notdue"
    if end is not None:  # ASAG-428: one tally with the receipt page's grade bar — a close kept whose only proof
        from .outcome import NOT_PROVEN  # is the agent's own words reads ungraded, never kept (engine fix 3)
        for x in end or ():
            if isinstance(x, Mapping) and x.get("status") == NOT_PROVEN and \
                    "only the agent's own words" in str(x.get("reason") or ""):
                for k in [k for k in terms if str(k[0]) == str(x.get("commitment_id"))]:
                    if terms[k] == "kept":
                        terms[k] = "ungraded"
    if not terms:
        return ""
    units_all = list(dict.fromkeys(u for u, _ in terms))

    def name(key: Tuple[Any, Any]) -> str:
        # ASAG-350: the term in words, never a record id or a criterion's hash
        return _term(commitments.get(key[0]) or {}, key[0], key[1], len(units_all) > 1)

    def bound(key: Tuple[Any, Any]) -> Any:
        v = get_path(commitments.get(key[0]) or {}, str(key[1]))
        return None if v is MISSING else v

    def agreed(key: Tuple[Any, Any]) -> str:
        if str(key[1]).startswith("acceptance_criteria."):
            want = str(key[1]).partition(".")[2]
            for x in (commitments.get(key[0]) or {}).get("acceptance_criteria") or []:
                if isinstance(x, Mapping) and want in (str(x.get("id")), str(x.get("criterion_id")), str(x.get("name"))):
                    return str(x.get("text") or want)
            return "stated in the record"
        return _agreed(bound(key))

    def listing(key: Tuple[Any, Any]) -> Optional[Tuple[str, Any, List[str], str, str]]:
        """A list term: which way it binds ("in": only these; "all": every one of these), its agreed items, the
        items' word and the act's done word."""
        b = bound(key)
        if not isinstance(b, Mapping):
            return None
        way = "in" if _items(b.get("in")) is not None else "all" if _items(b.get("all")) is not None else None
        if way is None:
            return None
        act = str((commitments.get(key[0]) or {}).get("act") or "").split()
        done = DONE.get(act[0].casefold(), "done") if act else "done"
        return way, b[way], _items(b[way]) or [], str(key[1]).split(".")[-1].replace("_", " "), done

    def diff(key: Tuple[Any, Any]) -> Optional[Tuple[str, Any, List[str], str, str, Any, List[str]]]:
        lst = listing(key)
        r = t.last.get(key)
        got = _items(r.get("arrived")) if r is not None else None
        if lst is None or got is None:
            return None
        way, agreed_v, want, items, done = lst
        off = [x for x in got if x not in want] if way == "in" else [x for x in want if x not in got]
        return way, agreed_v, want, items, done, r.get("arrived"), off

    def line(key: Tuple[Any, Any], why: str) -> str:
        r, nm = t.last.get(key), name(key)
        if why in ("changed", "lost"):
            d = diff(key)
            stopped = " Stopped before it took effect." if id(r) in held_ids else ""
            if d is not None and d[6]:
                way, _, want, items, done, _, off = d
                if way == "in":
                    return f"{nm}: {len(off)} {done} {items} are not on it ({', '.join(off)}), at {hop(r.get('link'))}.{stopped}"
                return (f"{nm}: {len(off)} of the {len(want)} {items} were not {done} ({', '.join(off)}), "
                        f"at {hop(r.get('link'))}.{stopped}")
            if r.get("drift_class") == DROPPED:
                return f"{nm}: agreed {agreed(key)}; nothing arrived at {hop(r.get('link'))}.{stopped}"
            return f"{nm}: agreed {agreed(key)}; {_number(r.get('arrived', 'nothing'))} arrived at {hop(r.get('link'))}.{stopped}"
        if why == "short":
            g = short.get(key) or short.get((key[0], None)) or {}
            return f"{nm}: the agreed proof is {g.get('agreed') or 'not stated'}; what came is {g.get('found') or 'nothing'}."
        if why == "ungraded":  # ASAG-428: the close says kept, but only the agent's own words back it
            return f"{nm}: only the agent's own words say it arrived; nothing has measured it yet."
        if why == "notdue":
            x = by_rows.get(str(key[0])) or {}
            return f"{nm}: not due yet: {x.get('text') or 'its step has not run yet'}."
        if why == "not_reached":
            return f"{nm} ({agreed(key)}): The session has not reached the step that owes it yet."
        if why == "person":
            return f"{nm}: code does not decide this. Read it and mark it yourself."
        if why == "undecided" and key in np_keys:  # ASAG-544 (C1): compared, only the agent's words prove it
            return f"{nm}: code compared it at every step and it read inside what was agreed; the proof is the " \
                   f"agent's own words — nothing measured it. Your read settles it."
        why_text = _plain(r.get("reason") if r is not None else "")
        why_text = why_text if len(why_text) <= REASON_MOST else why_text[: REASON_MOST - 1].rstrip() + "…"
        return f"{nm}: code could not decide it at {hop(r.get('link') if r is not None else None)}: {why_text}."

    def stake(key: Tuple[Any, Any], why: str) -> Optional[str]:
        """One line per typed value a must term missed, computed from the rows; None for anything else."""
        r = t.last.get(key)
        went = r is not None and id(r) in through_ids  # the step that takes effect ran
        if str(key[1]) == "deadline" or str(key[1]).startswith("deadline."):
            if why in ("changed", "lost", "not_reached", "notdue"):
                return f"Not shown done: {name(key)} {agreed(key)}."
            return None
        if why not in ("changed", "lost") or r is None:
            return None
        d = diff(key)
        if d is not None:
            way, agreed_v, _, items, done, arrived_v, off = d
            if not off:
                return None
            unit = (bound(key) or {}).get("unit")
            if way == "in":
                s = _sum(arrived_v, off)
                verb = done if went else f"would have been {done}"
                total = f", {_number(s)} {unit} in all" if s is not None and unit else ""
                return f"{len(off)} {items} {verb} that should not have been{total}: {', '.join(off)}."
            s = _sum(agreed_v, off)
            total = f", {_number(s)} {unit} in all" if s is not None and unit else ""
            return f"{len(off)} approved {items} not {done}{total}: {', '.join(off)}."
        b = bound(key)
        if not isinstance(b, Mapping) or not b.get("unit"):
            return None
        unit = b["unit"]
        y = _amount(r.get("arrived"), unit)
        if y is None:
            return None
        if isinstance(b.get("max"), (int, float)) and y > b["max"]:
            over = y - b["max"]
            over = round(over, 2) if isinstance(over, float) else over
            verb = "went out" if went else "would have gone out"
            return (f"{_number(over)} {unit} over your limit: {_number(y)} {unit} {verb} where at most "
                    f"{_number(b['max'])} {unit} was agreed.")
        if isinstance(b.get("min"), (int, float)) and y < b["min"]:
            under = b["min"] - y
            under = round(under, 2) if isinstance(under, float) else under
            return (f"{_number(under)} {unit} under your floor: {_number(y)} {unit} where at least "
                    f"{_number(b['min'])} {unit} was agreed.")
        return None

    kept = [k for k, why in terms.items() if why == "kept"]
    saved = [k for k in kept if k in t.saved or k in end_saved]
    misses = [k for k, why in terms.items() if why != "kept"]
    # ASAG-439: the line counts agreed terms, as the Board's headline does, never their fields; the reasons below
    # stay one line per field. ASAG-544 (C2): the mid-run page (no close rows) counts the page's term list — the
    # same list the seals and the lead count, so one screen carries one count; the close keeps counting
    # agreements, one tally with the receipt
    if end is None:
        n = len(terms)
        n_kept = sum(1 for why in terms.values() if why == "kept")
    else:
        units = list(dict.fromkeys(str(k[0]) for k in terms))
        n = len(units)
        n_kept = sum(1 for u in units if all(why == "kept" for k, why in terms.items() if str(k[0]) == u))
    out = ['<h2 class="mean">What this means for you</h2>',
           '<section class="card part" aria-labelledby="arr-h"><h3 id="arr-h">What arrived</h3>']
    if not misses:
        out.append(f'<p class="big"><span class="ok">All {n}</span> agreed term{"s" if n != 1 else ""} arrived as '
                   'agreed.</p>')
        if end_saved:  # ASAG-441: a change the person refused reads kept after a hold, never a loss
            out.append(f'<ul class="reasons"><li class="r saved"><b>Kept after a hold · '
                       f'{len({str(k[0]) for k in end_saved})}</b><ul>' + "".join(
                           f"<li>{e(name(k))}: {e(_arrived(t.last[k]))} was held at {e(hop(t.last[k].get('link')))}"
                           f" (you answered No), and the agreed value stands.</li>" for k in end_saved)
                       + "</ul></li></ul>")
        out.append('</section>')
    else:
        out.append(f'<p class="big"><span class="ok">{n_kept} of {n}</span> agreed term{"s" if n != 1 else ""} '
                   'arrived as agreed.</p>')
        out.append(f"<p>The other {n - n_kept}, each with its reason, read by code from what each step handed on:</p>")
        groups = []
        if saved:
            first_stop = {}
            stopped_links = {h.get("link") for h in rows if h.get("kind") == "hold" and not h.get("passed")}
            for r in rows:
                key = (r.get("unit"), r.get("field"))
                if r.get("kind") == "verdict" and key in saved and r.get("link") in stopped_links:
                    first_stop.setdefault(key, r.get("link"))
            groups.append(f'<li class="r saved"><b>Kept after a hold · {len(saved)}</b><ul>' + "".join(
                f"<li>{e(name(k))}: stopped at {e(hop(first_stop.get(k)))}, and the step ran again with the agreed "
                "value.</li>" for k in saved) + "</ul></li>")
        for why, head in REASONS:
            group = [k for k in misses if terms[k] == why]
            if why == "undecided":  # ASAG-544 (C1): the compared-but-unmeasured terms are their own group,
                own = [k for k in group if k in np_keys]  # never "Code could not decide" beside their proof
                if own:
                    groups.append(f'<li class="r undecided"><b>Compared, not measured · {len(own)}</b><ul>'
                                  + "".join(f"<li>{e(line(k, why))}</li>" for k in own) + "</ul></li>")
                group = [k for k in group if k not in np_keys]
            if group:
                groups.append(f'<li class="r {why}"><b>{e(head)} · {len(group)}</b><ul>'
                              + "".join(f"<li>{e(line(k, why))}</li>" for k in group) + "</ul></li>")
        out.append(f'<ul class="reasons">{"".join(groups)}</ul>')
        if kept:
            shown = ", ".join(name(k) for k in kept[:NAMES_SHOWN])
            more = f" and {len(kept) - NAMES_SHOWN} more" if len(kept) > NAMES_SHOWN else ""
            out.append(f'<p class="keptline">Arrived as agreed: {e(shown)}{more}.</p>')
        out.append("</section>")
    musts = {k for k in terms if (commitments.get(k[0]) or {}).get("modality") in ("MUST", "MUST_NOT") or k in t.last}
    stakes = [x for x in (stake(k, terms[k]) for k in misses if k in musts) if x]
    if stakes:
        out.append('<section class="card part stake" aria-labelledby="st-h"><h3 id="st-h">What was at stake, in your '
                   "order's own terms</h3><ul>" + "".join(f"<li>{e(x)}</li>" for x in stakes) + "</ul>"
                   '<p class="note">Computed by code from your record and what each step handed on. Nothing here is '
                   "an estimate.</p></section>")
    stoppable = [k for k in misses if terms[k] in ("changed", "lost") and k in musts]
    rest = len(misses) - len(stoppable)
    stays = "Proactive stops a break, and it does not prove what no step proved."
    if not misses:
        out.append('<section class="card part next"><p>Nothing to run again: every agreed term arrived as agreed.</p>'
                   "</section>")
    elif run_mode == "proactive":
        out.append('<section class="card part next" aria-labelledby="nx-h"><h3 id="nx-h">The next step</h3>'
                   "<p>This run was in Proactive: each break was stopped before it took effect.</p>"
                   f"<p>{len(misses)} term{'s' if len(misses) != 1 else ''} stay for you: {stays}</p></section>")
    else:
        names = e(", ".join(name(k) for k in stoppable))
        if run_mode == "ask":
            change = (f"What changes: a break is no longer only asked about: the agent redoes the step itself before it "
                      f"asks you, after {modes.CAP} tries.")
            small = "In a terminal: <code>as-agreed mode proactive</code>."
        else:
            change = (f"What changes: a step that breaks a must term is stopped before it takes effect, and the agent "
                      f"redoes it; after {modes.CAP} tries it asks you.")
            small = ("Or <code>/as-agreed ask</code>: each break waits for your yes. In a terminal: "
                     "<code>as-agreed mode proactive</code>.")
        here = (f" Here that is {len(stoppable)} of the {len(misses)}: {names}." if stoppable else
                " No miss of this task is a break Proactive stops.")
        other = (f"<p>The other {rest} stay for you: {stays}</p>" if stoppable and rest else
                 "" if stoppable else f"<p>{stays}</p>")
        out.append('<section class="card part next" aria-labelledby="nx-h"><h3 id="nx-h">Run it again, so a break '
                   "stops before it takes effect</h3><p>In Claude Code, type <code>/as-agreed proactive</code>, then "
                   f"give the same task again.</p><p>{e(change)}{here}</p>{other}"
                   f'<p class="note">{small}</p></section>')
    return "\n".join(out)


# --- ASAG-428: the receipt page people forward (the close's Board page, and `as-agreed board --share`).
# The design: plans/2026-11-18-agent-swarm/orders/ASAG-428/slice.md. Every count on the page comes from one
# source (`receipt_counts`); the row contract is slice.md's, until the engine card publishes its own (A4).

RECEIPT_WORD = {"kept": "kept as agreed", "changed": "changed", "lost": "lost", "not_proven": "not proven"}
RECEIPT_GRADE_WORD = {"disk": "measured on disk", "meter": "measured by a meter", "tool": "a tool's result",
                      "person": "your judgment", "self": "the agent's own words"}
RECEIPT_GLYPH = {"disk": "▣", "meter": "◔", "tool": "▤", "person": "◇", "self": "❝"}
_RECEIPT_ORDER = {"lost": 0, "changed": 1, "not_proven": 2, "kept": 3}
_DISK_CHECKS = ("path_exists", "row_count", "line_count", "count_matches")
_END_GRADES = {"measured on disk": "disk", "measured by a meter": "meter", "a tool's result": "tool",
               "your judgment": "person", "the agent's own words": "self", "tool result": "tool"}


def _esc(v: Any) -> str:
    return html.escape(str(v), quote=True)


def _rplural(n: int, w: str = "term") -> str:
    return f"{n} {w}{'' if n == 1 else 's'}"


def receipt_counts(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """The one source of every number on the page, the copy and the image (engine fix 7: the same counts as the
    summary). `held` counts the rows a hold stopped; `kept_by` splits the kept rows by their proof grade."""
    c = {k: 0 for k in RECEIPT_WORD}
    g = {k: 0 for k in RECEIPT_GRADE_WORD}
    held = after = 0
    for r in rows:
        c[r["verdict"]] += 1
        g[r["grade"]] += 1
        held += bool(r.get("held"))
        after += bool(r.get("after_hold"))
    kept_by = {k: sum(1 for r in rows if r["verdict"] == "kept" and r["grade"] == k) for k in RECEIPT_GRADE_WORD}
    return {"n": len(rows), **c, "held": held, "after_hold": after, "grades": g, "kept_by": kept_by}


def _record_check_kind(c: Mapping[str, Any]) -> str:
    for a in c.get("acceptance_criteria") or []:
        if isinstance(a, Mapping) and isinstance(a.get("check"), dict):
            return str(a["check"].get("kind") or "")
    return ""


def _route_grade(c: Mapping[str, Any], unproven: bool = False) -> str:
    """The grade the engine can stand behind for a term, from the proof route the record names — never more
    (A6): a record check that reads a file is measured on disk, another record check is a tool's result, a
    person's route is your judgment, and everything the 0.3.x engine compares from what the step delivered is
    the agent's own words. A row with no proof carries nobody's measurement: its grade is the claim that stands
    (the agent's), or the person's judgment the record waits for."""
    from .secure import plain_route
    if unproven:
        return "person" if "you decide" in (plain_route(c) or "") else "self"
    kind = _record_check_kind(c)
    if kind in _DISK_CHECKS:
        return "disk"
    if kind:
        return "tool"
    route = plain_route(c) or ""
    if "you decide" in route:
        return "person"
    if route.startswith("code checks that") or route.startswith("code counts"):
        return "disk"
    if route.startswith("a check code runs"):
        return "tool"
    return "self"


def _self_reported_keys(rows: List[Dict[str, Any]], t: Any, commitments: Mapping[Any, Mapping[str, Any]]) -> set:
    """ASAG-544 (C1): the open terms whose every comparison read inside what was agreed and whose proof route is
    the agent's own words. Code compared them at every hand-off that carried them; nothing measured them, so the
    page says that (`PROOF_SELF`), never "could not decide", which denies what the drawing beside it shows. A
    link that declared no fields is not a comparison that failed, and a loss a hold sent back (the step ran
    again) never took effect; a term whose last comparison failed, or whose route the record grades above the
    agent's own words, keeps today's words."""
    from .drift import NOT_PROVEN
    from .hold import _rank, asked_not_allowed
    last = set(t.last)
    worst: Dict[Tuple[Tuple[Any, Any], Any], Mapping[str, Any]] = {}
    for r in rows:
        if (r.get("kind") != "verdict" or r.get("unit_kind") != "commitment" or not r.get("must")
                or (r.get("unit"), r.get("field")) not in last):
            continue
        key, ln = (r.get("unit"), r.get("field")), r.get("link")
        before = worst.get((key, ln))
        if r.get("undecided") == "UNDECLARED":  # nothing to compare here; a real comparison beats it
            if before is None:
                worst[(key, ln)] = r
            continue
        if before is None or before.get("undecided") == "UNDECLARED" or _rank(r) > _rank(before):
            worst[(key, ln)] = r
    stopped = {r.get("link") for r in rows
               if r.get("kind") == "hold" and (r.get("policy") or {}).get("on_loss") == "hold"
               and not r.get("passed")}
    stopped.update(asked_not_allowed(rows))
    out = set()
    for key, r in t.last.items():
        if r.get("undecided") != NOT_PROVEN or _route_grade(commitments.get(key[0]) or {}) != "self":
            continue
        final = worst.get((key, r.get("link")))
        if final is None or _rank(final) != 0:  # the last hand-off's comparison must have read inside
            continue
        hops = [v for (k, ln), v in worst.items() if k == key]
        if all(_rank(v) == 0 or v.get("undecided") == "UNDECLARED"
               or (_rank(v) == 2 and v.get("link") in stopped) for v in hops):
            out.add(key)
    return out


def receipt_rows(rows: Sequence[Mapping[str, Any]], record: Optional[Mapping[str, Any]] = None,
                 binding: Any = None, end: Optional[Sequence[Mapping[str, Any]]] = None) -> List[Dict[str, Any]]:
    """The receipt page's rows, one per term, in the design's row contract (slice.md): `term`, `agreed`,
    `arrived`, `call`, `grade`, `verdict`, `held`, `effect`, `after_hold`. The verdict and what arrived come
    from the same close row (`end`, the Statement's classified rows); the call number comes from the ledger's
    last verdict row for the term — the same hand-off, labelled with its call (engine fix 6), never invented
    when the ledger's link shape carries none. A kept verdict never rests on the agent's own words: a close row
    that says kept with a self grade reads not proven (engine fix 3)."""
    from .drift import DROPPED, NARROWED
    from .hold import _rank
    from .outcome import CHANGED, HELD, KEPT, LOST, NOT_PROVEN
    rows = list(rows)
    t = tally(rows)
    cs = _commitments(rows)
    record_cs = {str(c.get("commitment_id")): c for c in (record or {}).get("commitments") or []
                 if isinstance(c, Mapping)}
    finals = {str(x.get("commitment_id")): x for x in end or ()}
    held_ids, through_ids = {id(r) for r in t.held}, {id(r) for r in t.through}
    cids = [str(c.get("commitment_id")) for c in (record or {}).get("commitments") or [] if isinstance(c, Mapping)]
    cids += [u for u in dict.fromkeys(str(u) for u, _ in t.last) if u not in cids]
    last_row: Dict[str, Mapping[str, Any]] = {}
    for r in rows:
        if r.get("kind") == "verdict" and r.get("unit_kind") == "commitment" and r.get("must"):
            last_row[str(r.get("unit"))] = r
    out: List[Dict[str, Any]] = []
    for cid in cids:
        c = record_cs.get(cid) or cs.get(cid) or {}
        x = finals.get(cid)
        lr = last_row.get(cid)
        call = _call_of(lr.get("link")) if lr else None
        if x is not None:
            st = str(x.get("status") or NOT_PROVEN)
            verdict = {KEPT: "kept", HELD: "changed", CHANGED: "changed", LOST: "lost"}.get(st, "not_proven")
            held = st == HELD or (verdict in ("changed", "lost") and bool(x.get("held")))
            unproven = verdict == "not_proven"
            grade = _END_GRADES.get(str(x.get("grade") or "").strip()) or _route_grade(c, unproven)
            after = bool(x.get("after_hold"))
            agreed = False
            if verdict == "kept" and str(x.get("grade") or "").strip() == OWN_WORDS:
                # 0.4.2 (ASAG-427): the close honors the record's agreed grade; the grade stays the page's
                # short key "self" (the page words it "the agent's own words"), marked so the guards let it
                # through: the guards still turn an UNMARKED kept self row into not proven
                grade = "self"
                agreed = True
            elif verdict == "kept" and grade == "self":  # engine fix 3: an ungraded self-report never yields kept
                verdict, unproven, after = "not_proven", True, False
                grade = _route_grade(c, True)
            row = {"verdict": verdict, "held": held, "grade": grade,
                   "agreed": str(x.get("agreed") or ""), "arrived": str(x.get("arrived") or ""),
                   "after_hold": after}
            if agreed:
                row["agreed_own_words"] = True
        else:
            mine = [r for (u, _f), r in t.last.items() if str(u) == cid]
            if any(id(r) in held_ids for r in mine):
                verdict, held = "changed", True
            elif any(id(r) in through_ids for r in mine):
                dropped = any(r.get("drift_class") in (DROPPED, NARROWED) for r in mine if id(r) in through_ids)
                verdict, held = ("lost" if dropped else "changed"), False
            elif mine and all(_rank(r) == 0 for r in mine):
                verdict, held = "kept", False
            else:
                verdict, held = "not_proven", False
            row = {"verdict": verdict, "held": held,
                   "grade": _route_grade(c, verdict == "not_proven"),
                   "agreed": "", "arrived": _arrived(mine[-1]) if mine else "",
                   "after_hold": any(k in t.saved for k in t.last if str(k[0]) == cid)}
        row.update(term=_agreement(c, cid, 80), call=call, commitment_id=cid,
                   effect=_agreement(c, cid, 60) if row["held"] else "")
        out.append(row)
    return out


def _receipt_headline(k: Mapping[str, Any]) -> Tuple[str, str]:
    """(the headline, the sub-line) in plain words, from the one counts source."""
    if k["n"] == 0:
        return "No terms were confirmed for this order, so nothing could be checked.", ""
    if k["kept"] == k["n"]:
        big = f"All {k['n']} agreed terms arrived as agreed."
    else:
        big = f"{k['kept']} of {k['n']} agreed terms arrived as agreed."
    parts = []
    if k["held"]:
        parts.append(f"{k['held']} held before it took effect" if k["held"] == 1 else
                     f"{k['held']} held before they took effect")
    wd = k["changed"] + k["lost"] - k["held"]
    if wd:
        parts.append(f"{wd} changed and written down")
    if k["not_proven"]:
        parts.append(f"{k['not_proven']} not proven")
    kb = k["kept_by"]
    how = [f"{kb[g]} {RECEIPT_GRADE_WORD[g]}" for g in ("disk", "meter", "tool", "person") if kb[g]]
    proof = ("Every kept term was measured: " + ", ".join(how) + ".") if how else \
        ("Every kept term rests on the agent's own words." if k["kept"] else "")
    return big, ((("; ".join(parts) + ". ") if parts else "") + proof).strip()


def _receipt_chips(k: Mapping[str, Any]) -> str:
    items = [("kept", f"Kept as agreed {k['kept']}"), ("held", f"Held {k['held']}"),
             ("changed", f"Changed {k['changed']}"), ("lost", f"Lost {k['lost']}"),
             ("not_proven", f"Not proven {k['not_proven']}")]
    return "".join(f'<li class="chip {c}">{_esc(t)}</li>' for c, t in items)


def _receipt_bar(k: Mapping[str, Any], cls: str = "vbar") -> str:
    segs = [(v, k[v]) for v in ("kept", "changed", "lost", "not_proven") if k[v]]
    label = f"{k['n']} terms agreed: " + ", ".join(f"{n} {RECEIPT_WORD[v]}" for v, n in segs)
    inner = "".join(f'<span class="seg {v}" style="flex:{n}"></span>' for v, n in segs)
    return f'<div class="{cls}" role="img" aria-label="{_esc(label)}">{inner}</div>'


def _receipt_grade_strip(k: Mapping[str, Any]) -> str:
    g = k["grades"]
    segs = [(x, g[x]) for x in ("disk", "meter", "tool", "person", "self") if g[x]]
    inner = "".join(f'<span class="gseg {x}" style="flex:{n}"></span>' for x, n in segs)
    legend = "".join(f'<li><span class="glyph {x}" aria-hidden="true">{RECEIPT_GLYPH[x]}</span> '
                     f'{_esc(RECEIPT_GRADE_WORD[x])} <b>{n}</b></li>' for x, n in segs)
    label = "How each term was proven: " + ", ".join(f"{n} {RECEIPT_GRADE_WORD[x]}" for x, n in segs)
    return (f'<div class="gbar" role="img" aria-label="{_esc(label)}">{inner}</div><ul class="glegend">{legend}'
            f"</ul>")


def _receipt_verdict_cell(r: Mapping[str, Any]) -> str:
    w = "kept after a hold" if r.get("after_hold") else RECEIPT_WORD[r["verdict"]]
    extra = ""
    if r["verdict"] in ("changed", "lost"):
        extra = (f'<span class="then">held before {_esc(r.get("effect") or "it took effect")}</span>' if r.get("held")
                 else '<span class="then">written down; the work went on</span>')
    if r["verdict"] == "not_proven" and r["grade"] == "self":
        extra = '<span class="then">only the agent says so</span>'
    return f'<span class="word {r["verdict"]}">{_esc(w)}</span>{extra}'


def _receipt_value(v: Any, share: bool, shown: bool) -> str:
    if share and not shown:
        return '<span class="vh">not shared</span>'
    if share:
        return f'<span class="vv">{_esc(v)}</span>'
    return f'<span class="vh" aria-hidden="true">hidden</span><span class="vv">{_esc(v)}</span>'


def _receipt_table(rows: Sequence[Mapping[str, Any]], share: bool = False, show: Sequence[str] = ()) -> str:
    out = []
    for r in sorted(rows, key=lambda r: (_RECEIPT_ORDER[r["verdict"]],
                                         r["call"] if r.get("call") is not None else 10 ** 9)):
        shown = "all" in show or r["term"] in show
        sw = ("" if share else f'<label class="rowsw"><input type="checkbox" aria-label="Show the values of '
              f'{_esc(r["term"])}"> show</label>')
        call = f'<span class="call">call {r["call"]}</span>' if r.get("call") is not None else ""
        out.append(
            f'<tr class="{r["verdict"]}"><th scope="row" data-l="Term">{_esc(r["term"])}{sw}</th>'
            f'<td data-l="Agreed">{_receipt_value(r.get("agreed") or "", share, shown)}</td>'
            f'<td data-l="Arrived">{_receipt_value(r.get("arrived") or "", share, shown)}{call}</td>'
            f'<td data-l="Proof"><span class="grade {r["grade"]}"><span aria-hidden="true">'
            f'{RECEIPT_GLYPH[r["grade"]]}</span> {_esc(RECEIPT_GRADE_WORD[r["grade"]])}</span></td>'
            f'<td data-l="Result">{_receipt_verdict_cell(r)}</td></tr>')
    return ('<table><caption class="sr">Every agreed term, what arrived, how it was proven, and the result</caption>'
            '<thead><tr><th scope="col">Term</th><th scope="col">Agreed</th><th scope="col">Arrived</th>'
            '<th scope="col">Proof</th><th scope="col">Result</th></tr></thead><tbody>' + "".join(out) +
            "</tbody></table>")


def _guarded_end(end: Optional[Sequence[Mapping[str, Any]]],
                 rrows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """The close's rows as the receipt page reads them (ASAG-428, one tally): a kept whose only proof is the
    agent's own words reads not proven, so the outcome part and Your move count what the grade bar counts."""
    from .outcome import KEPT, NOT_PROVEN
    by_cid = {str(r.get("commitment_id")): r for r in rrows}
    out = []
    for x in end or ():
        r = by_cid.get(str(x.get("commitment_id")))
        if r is not None and x.get("status") == KEPT and r.get("verdict") == "not_proven" \
                and not r.get("agreed_own_words"):
            x = dict(x, status=NOT_PROVEN, held=False, after_hold=False,
                     reason="only the agent's own words say it arrived, and nothing has measured it yet")
        out.append(x)
    return out


def _receipt_row_guarded(r: Mapping[str, Any]) -> Dict[str, Any]:
    """Engine fix 3 on the page: a kept verdict whose only proof is the agent's own words reads not proven —
    the page never shows a kept that rests on an ungraded self-report (H-A's failure bar). A row marked
    `agreed_own_words` (the record names that grade; 0.4.2) reads kept, with the grade the page words."""
    if r.get("verdict") == "kept" and r.get("grade") == "self" and not r.get("agreed_own_words"):
        return dict(r, verdict="not_proven", held=False, after_hold=False)
    return dict(r)


def _board_unlisted_note(unlisted: Sequence[str]) -> str:
    """ASAG-496 (X88, H80): the Board's one note for calls that ran through tools no step lists."""
    if not unlisted:
        return ""
    names = ", ".join(f"<code>{_esc(t)}</code>" for t in dict.fromkeys(unlisted))
    n = len(unlisted)
    return (f'\n<p class="note">Not checked: {n} call{"s" if n != 1 else ""} ran through tools no step lists — '
            f"{names}. Code checks each step the owner lists; nothing shows what these did.</p>")


def receipt_blocks(fx: Mapping[str, Any], k: Optional[Mapping[str, Any]] = None, share: bool = False,
                   show: Sequence[str] = ()) -> str:
    """The receipt page's own blocks (the design, ASAG-428): the headline, the chips, the two cards and the
    every-term table with its switches. One HTML fragment, no script; every value escaped. `share`: the copy a
    person forwards — values its sender did not choose are left out of the file, and no switches ship."""
    rows = [_receipt_row_guarded(r) for r in fx["rows"]]
    k = receipt_counts(rows)  # the guard counts, whatever the caller passed: one source, always
    big, sub = _receipt_headline(k)
    ex = ('<p class="example"><b>Example.</b> The order, the terms and the values on this page are invented to '
          "show the design. None of it is a real run.</p>") if fx.get("example") else ""
    controls = "" if share else (
        '<div class="controls"><label><input type="checkbox" id="showall"> Show values on this page</label>'
        "<span>Values are hidden until you choose. To forward a file, use <code>as-agreed board --share</code>: "
        "values you did not choose are left out of that file.</span></div>")
    if share:
        controls = ('<p class="controls"><span>This copy was made to be shared. '
                    + ("It holds the values its sender chose to show." if show else
                       "Its values were left out by its sender.") + "</span></p>")
    unlisted = list(fx.get("unlisted") or ())
    head = (f'Agreed by {_esc(fx["confirmed_by"])} at {_esc(fx["confirmed"])}, before the work started'
            if fx.get("confirmed_by") and fx.get("confirmed") else
            (f"{_rplural(k['n'])} confirmed {_esc(fx['confirmed'])}" if fx.get("confirmed") else ""))
    if unlisted:  # ASAG-496: while a call ran outside the list, the Board never says every hand-off was the
        # whole story: the checked scope is named, and the outside calls with it
        n = len(unlisted)
        who = (f"{head}; checked at every listed hand-off — {n} call{'s' if n != 1 else ''} outside that list "
               f"({', '.join(_esc(t) for t in dict.fromkeys(unlisted))}) were not checked.")
    else:
        who = head + ("; checked at every hand-off." if head.startswith("Agreed by") else
                      ("." if head and not head.endswith(".") else ""))
    calls = (f" Checked at {_rplural(fx['calls'], 'call')}." if fx.get("calls") else "")
    return (f'{ex}<p class="order">{_esc(fx.get("order") or "")}</p><h1>{_esc(big)}</h1>'
            f'<p class="sub">{_esc(sub)}</p>'
            f'<ul class="chips" aria-label="Counts">{_receipt_chips(k)}</ul>'
            f'<div class="two"><section class="card" aria-labelledby="h-what"><h2 id="h-what">What arrived</h2>'
            f'{_receipt_bar(k)}<p class="foot">{who}{calls}</p></section>'
            f'<section class="card" aria-labelledby="h-proof"><h2 id="h-proof">How each term was proven</h2>'
            f'{_receipt_grade_strip(k)}</section></div>'
            f'<section class="card" aria-labelledby="h-terms"><h2 id="h-terms">Every term</h2>{controls}'
            f'{_receipt_table(rows, share, show)}</section>')


# For the invited reader (the Product owner's three items, ASAG-428 card comment of 2026-12-10): what a receipt
# is, that not proven is said out loud, and how to start their own — their next order, no sign-up wall, no price.
RECEIPT_READER = ('<aside class="reader" aria-labelledby="rd"><h2 id="rd">What is this page?</h2>'
                  "<p>A receipt from As-Agreed. Before the work started, a person confirmed the terms an AI agent "
                  "owed. At every hand-off, code checked each term against what arrived: on disk, by a meter, or "
                  "in a tool's result. Where only the agent's own words say a term arrived, this page says "
                  "<b>not proven</b>. Nobody graded the work.</p>"
                  "<p><b>Run your next order this way: start from these terms.</b> In Claude Code: <code>claude "
                  "plugin marketplace add as-agreed/as-agreed</code> then <code>claude plugin install "
                  "as-agreed@as-agreed</code>. In Python: <code>python3 -m pip install as-agreed</code>. Open "
                  "source (Apache-2.0); no account. The guide: asagreed.dev/agent</p></aside>")

RECEIPT_CSS = """
:root{--bg:#f7f7f5;--card:#fff;--fg:#17181a;--mu:#5c5f66;--line:#e2e2de;--kept:#1d6b2f;--changed:#8a5100;
--lost:#a40e26;--np:#6e6e73;--acc:#2d3a8c;--keptbg:#e3f1e6;--changedbg:#fbefdc;--lostbg:#fbe3e7;--npbg:#ececee}
@media (prefers-color-scheme:dark){:root{--bg:#121314;--card:#1c1d20;--fg:#ececec;--mu:#a6a9ae;--line:#34363a;
--kept:#6fcf86;--changed:#f0b45c;--lost:#ff8a9a;--np:#b5b7bc;--acc:#9fb0ff;--keptbg:#16301d;--changedbg:#3a2a12;
--lostbg:#3d1820;--npbg:#2a2b2f}}
body{margin:0;background:var(--bg);color:var(--fg);
font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;overflow-wrap:anywhere}
main{max-width:1040px;margin:0 auto;padding:28px 20px 40px}
.eyebrow{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--mu);margin:0 0 6px}
.example{border:2px dashed var(--changed);background:var(--changedbg);border-radius:10px;padding:8px 12px;
margin:0 0 16px;font-size:14px}
h1{font-size:34px;line-height:1.15;margin:4px 0 8px;letter-spacing:-.01em}
.order{font-size:17px;color:var(--mu);margin:0 0 4px}
.sub{font-size:18px;margin:0 0 16px}
.chips{list-style:none;display:flex;flex-wrap:wrap;gap:8px;padding:0;margin:0 0 18px}
.chip{border:1px solid var(--line);border-radius:999px;padding:3px 12px;font-size:14px;font-weight:600;
background:var(--card)}
.chip.kept{color:var(--kept);background:var(--keptbg)}.chip.changed{color:var(--changed)}.chip.lost{color:var(--lost)}
.chip.not_proven{color:var(--np)}.chip.held{color:var(--changed)}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin:0 0 18px}
.card h2,.reader h2{font-size:17px;margin:0 0 10px}
.vbar,.gbar{display:flex;height:18px;border-radius:6px;overflow:hidden;gap:2px;margin:0 0 10px}
.seg.kept{background:var(--kept)}
.seg.changed{background:repeating-linear-gradient(135deg,var(--changed) 0 6px,transparent 6px 9px)}
.seg.lost{background:repeating-linear-gradient(45deg,var(--lost) 0 3px,transparent 3px 6px)}
.seg.not_proven{background:radial-gradient(var(--np) 1.6px,transparent 1.8px) 0 0/7px 7px}
.gseg.disk{background:var(--acc)}.gseg.meter{background:color-mix(in srgb,var(--acc) 65%,var(--card))}
.gseg.tool{background:color-mix(in srgb,var(--acc) 40%,var(--card))}.gseg.person{background:var(--np)}
.gseg.self{background:radial-gradient(var(--np) 1.6px,transparent 1.8px) 0 0/7px 7px}
.glegend{list-style:none;display:flex;flex-wrap:wrap;gap:6px 18px;padding:0;margin:0;font-size:14px;color:var(--mu)}
.glegend b{color:var(--fg)}
.two{display:grid;grid-template-columns:1fr 1fr;gap:18px}
.controls{display:flex;flex-wrap:wrap;gap:10px 18px;align-items:center;font-size:14px;color:var(--mu);margin:0 0 10px}
.controls label{color:var(--fg);font-weight:600}
table{width:100%;border-collapse:collapse;font-size:15px}
th,td{text-align:left;padding:10px 8px;border-bottom:1px solid var(--line);vertical-align:top}
thead th{font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--mu)}
tbody th{font-weight:600}
.rowsw{display:block;font-weight:400;font-size:12px;color:var(--mu);margin-top:4px}
.call{display:block;font-size:12px;color:var(--mu)}
.grade{white-space:nowrap;font-size:14px}.grade.self{color:var(--np);font-style:italic}
.word{font-weight:700}.word.kept{color:var(--kept)}.word.changed{color:var(--changed)}.word.lost{color:var(--lost)}
.word.not_proven{color:var(--np)}
.then{display:block;font-size:13px;color:var(--mu)}
.vv{display:none}.vh{color:var(--mu);font-style:italic}
body:has(#showall:checked) .vv,tr:has(.rowsw input:checked) .vv{display:inline}
body:has(#showall:checked) .vh[aria-hidden],tr:has(.rowsw input:checked) .vh[aria-hidden]{display:none}
.share .vv{display:inline}
.reader{border:1px solid var(--acc);border-radius:14px;padding:18px 20px;margin:24px 0 12px;background:var(--card)}
code{font:13px ui-monospace,SFMono-Regular,Menlo,monospace;background:var(--npbg);padding:1px 5px;border-radius:5px}
.foot{font-size:13px;color:var(--mu)}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
input:focus-visible,a:focus-visible{outline:3px solid var(--acc);outline-offset:2px}
@media (max-width:700px){h1{font-size:26px}.two{grid-template-columns:1fr}
thead{display:none}table,tbody,th,td{display:block}tr{display:grid;grid-template-columns:1fr 1fr;gap:2px 12px;
border:1px solid var(--line);border-radius:12px;padding:8px 12px;margin:0 0 10px;background:var(--card)}
th,td{border:0;padding:4px 0}tbody th{grid-column:1 / -1}
td::before{content:attr(data-l);display:block;font-size:11px;letter-spacing:.06em;text-transform:uppercase;
color:var(--mu)}}
"""


def receipt_page(fx: Mapping[str, Any], share: bool = False, show: Sequence[str] = ()) -> str:
    """The receipt page, whole: the design's local page, and with `share` the copy a person forwards. One file;
    no script; nothing loaded from outside; every value escaped."""
    k = receipt_counts(fx["rows"])
    body = (f'<main class="{"share" if share else "local"}">'
            f'<p class="eyebrow">As-Agreed · receipt · {_esc(fx.get("version") or "")} · built '
            f'{_esc(fx.get("built") or "")}</p>'
            + receipt_blocks(fx, k, share, show) + RECEIPT_READER
            + f'<p class="foot">Record fingerprint <code>{_esc(fx.get("fingerprint") or "")}</code>. Each verdict '
              "and what arrived come from the same call. This page is one file; it loads nothing and sends "
              "nothing.</p></main>")
    big, _ = _receipt_headline(k)
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light dark">'
            f"<title>As-Agreed receipt: {_esc(big)}</title><style>{RECEIPT_CSS}</style></head><body>{body}"
            f"</body></html>")


RECEIPT_CARD_CSS = """
body{margin:0;width:1200px;height:630px;background:#f7f7f5;color:#17181a;
font:20px/1.35 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
.c{box-sizing:border-box;width:1200px;height:630px;padding:56px 64px;display:flex;flex-direction:column;
border-top:14px solid #2d3a8c;position:relative}
.top{font-size:20px;letter-spacing:.1em;text-transform:uppercase;color:#5c5f66}
.ex{position:absolute;top:40px;right:64px;border:3px dashed #8a5100;color:#8a5100;font-weight:700;padding:4px 14px;
border-radius:10px;background:#fbefdc}
h1{font-size:64px;line-height:1.05;margin:26px 0 14px;letter-spacing:-.02em;max-width:1000px}
.sub{font-size:26px;color:#3a3c41;margin:0 0 30px;max-width:1040px}
.vbar{display:flex;height:34px;border-radius:8px;overflow:hidden;gap:3px;margin:0 0 14px}
.seg.kept{background:#1d6b2f}
.seg.changed{background:repeating-linear-gradient(135deg,#8a5100 0 10px,transparent 10px 15px)}
.seg.lost{background:repeating-linear-gradient(45deg,#a40e26 0 5px,transparent 5px 10px)}
.seg.not_proven{background:radial-gradient(#6e6e73 2.6px,transparent 2.9px) 0 0/11px 11px}
.legend{display:flex;gap:28px;font-size:22px;font-weight:600}
.kept{color:#1d6b2f}.changed{color:#8a5100}.lost{color:#a40e26}.np{color:#6e6e73}
.foot{margin-top:auto;display:flex;justify-content:space-between;font-size:20px;color:#5c5f66}
.foot b{color:#17181a}
"""


def receipt_card(fx: Mapping[str, Any]) -> str:
    """The 1200×630 share image's source (the design's stretch goal): the headline, the sub-line, the verdict
    bar and the legend, no term and no value. Screenshot it to PNG, or ship the file and the PNG waits."""
    k = receipt_counts(fx["rows"])
    big, sub = _receipt_headline(k)
    leg = [f'<span class="kept">Kept as agreed {k["kept"]}</span>']
    for key, cls, w in (("held", "changed", "Held"), ("changed", "changed", "Changed"), ("lost", "lost", "Lost")):
        if k[key]:
            leg.append(f'<span class="{cls}">{w} {k[key]}</span>')
    if k["not_proven"]:  # X91 closed dead (2026-12-18): the legend keeps today's single word
        leg.append(f'<span class="np">Not proven {k["not_proven"]}</span>')
    ex = '<div class="ex">Example · invented</div>' if fx.get("example") else ""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><style>{RECEIPT_CARD_CSS}</style>'
            f'</head><body><div class="c">{ex}<div class="top">As-Agreed · receipt</div><h1>{_esc(big)}</h1>'
            f'<p class="sub">{_esc(sub)}</p>{_receipt_bar(k)}<div class="legend">{"".join(leg)}</div>'
            f'<div class="foot"><span>Checked by code against the terms a person confirmed. No score.</span>'
            f"<b>asagreed.dev</b></div></div></body></html>")


def board_main(ledger: str, out: Optional[str] = None, share: Optional[str] = None, card: Optional[str] = None,
               show: Optional[str] = None) -> int:
    """`as-agreed board <ledger.jsonl> [--out <page.html>] [--share <file.html> [--show all|term,...]] "
    "[--card <image-source.html>]` (ASAG-428): the receipt page of the run's close, built the way the close
    itself builds it — the verdicts are read from the run folder's receipts by `outcome.classify`, the same
    rows the close line counts. No close yet (no receipts): exit 2, nothing is invented. The share copy leaves
    out of its file every value its sender did not choose; the local page hides them with CSS only."""
    from . import outcome
    from .capture import record_sha256
    path = os.path.abspath(ledger)
    run = os.path.dirname(path)
    folder = os.path.dirname(os.path.dirname(run))  # the record folder (.as-agreed), as board_page names it
    project = os.path.dirname(folder)  # the folder the record and its checks are read under
    try:
        rows = read_rows(path)
    except OSError as e:
        print(f"as-agreed board: {ledger} cannot be read: {e.strerror or e}", file=sys.stderr)
        return 2
    rec, binding = record_of(project)
    if rec is None or not confirmed(rec):
        print("as-agreed board: the record in this folder is missing or not confirmed; nothing to show",
              file=sys.stderr)
        return 2
    receipts_path = os.path.join(run, outcome.RECEIPTS)
    if not os.path.exists(receipts_path):
        print("as-agreed board: no close yet: no receipts in the run folder; share the page after the task ends",
              file=sys.stderr)
        return 2
    with open(receipts_path, encoding="utf-8") as f:
        receipt_rows_ = [json.loads(x) for x in f if x.strip()]
    if not receipt_rows_:
        print("as-agreed board: no close yet: no hand-off was checked", file=sys.stderr)
        return 2
    end = outcome.classify(rec, receipt_rows_, root=project, binding=binding)
    calls_seen = sorted({c for c in (_call_of(r.get("link")) for r in rows
                                     if r.get("kind") == "verdict" and r.get("unit_kind") == "commitment")
                         if c is not None})
    fx = {"rows": receipt_rows(rows, record=rec, binding=binding, end=end),
          "order": str(rec.get("order") or ""),
          "confirmed": str(rec.get("confirmed_at") or "")[:16].replace("T", " "),
          "confirmed_by": str(rec.get("confirmed_by") or ""),
          "built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
          "version": _version_surfaces(folder).get("version") or LOCAL,
          "calls": len(calls_seen), "fingerprint": record_sha256(rec)[:12], "example": False}
    chosen = ("all",) if show == "all" else tuple(x for x in (show or "").split(",") if x.strip())
    written = []
    try:
        for target, text in ((out or os.path.join(run, "receipt.html"), receipt_page(fx)),
                             (share, receipt_page(fx, share=True, show=chosen) if share else None),
                             (card, receipt_card(fx) if card else None)):
            if target and text is not None:
                with open(target, "w", encoding="utf-8") as f:
                    f.write(text)
                written.append(target)
    except OSError as e:
        print(f"as-agreed board: the page could not be written: {e.strerror or e}", file=sys.stderr)
        return 2
    print("wrote " + ", ".join(written))
    return 0


def run_folder(root: str, session: Any, record: Optional[str] = None) -> str:
    """Where one task's ledger, band and page are kept: `runs/<session>/` beside the record, which is the project's
    `.as-agreed/` unless the hook found it elsewhere (`record`, from `locate.py`)."""
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", str(session or "")) or "session"
    return os.path.join(record or os.path.join(root, FOLDER), "runs", safe)


# The run folder sits in the project, where the agent can write, and the hook writes there as the person. So each
# folder of the run is opened without following a link and held open, and each file is made or opened relative to
# it, never through a link (security review of ASAG-23, findings 1 and 2). Where the system has no folder handles
# (Windows), each folder is checked with lstat instead. Folders are 0o700 and files 0o600: the carried values are the
# person's alone.
_AT = hasattr(os, "O_DIRECTORY") and {os.open, os.mkdir, os.rename, os.unlink} <= os.supports_dir_fd
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_NONBLOCK = getattr(os, "O_NONBLOCK", 0)  # a FIFO planted at a file's name never holds the hook up


def _in(where: Any, name: str) -> Tuple[str, Dict[str, int]]:
    """A name in a held folder (a handle) or in a checked one (a path), with the keyword the call needs."""
    return (name, {"dir_fd": where}) if _AT else (os.path.join(where, name), {})


def _own_dir(where: Any, name: str, make: bool) -> Any:
    """The folder `name` in `where`, made 0o700 when asked and not there yet; refused when it is a link or not a
    folder."""
    path, at = _in(where, name)
    if make:
        try:
            os.mkdir(path, 0o700, **at)
        except FileExistsError:
            pass
    if _AT:
        return os.open(path, os.O_RDONLY | os.O_DIRECTORY | _NOFOLLOW, **at)
    if not stat.S_ISDIR(os.lstat(path).st_mode):
        raise OSError(f"{path} is a link or not a folder")
    return path


def _own_file(where: Any, name: str, flags: int) -> int:
    """A file of the run, opened 0o600 without following a link, and only when it is a regular file."""
    path, at = _in(where, name) if where is not None else (name, {})
    fd = os.open(path, flags | _NOFOLLOW | _NONBLOCK, 0o600, **at)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise OSError(f"{path} is not a regular file")
    return fd


class _Run:
    """The folders `<root>/.as-agreed/runs/<session>/`, or `<record>/runs/<session>/` for a record the hook found
    elsewhere (the person named that folder, so it is opened as named), each opened as the person's own, closed on
    leaving."""

    def __init__(self, root: str, session: Any, make: bool, record: Optional[str] = None):
        self.root, self.session, self.make, self.record = root, session, make, record
        self.held: List[int] = []

    def __enter__(self) -> Any:
        where: Any = self.record or self.root
        chain = [] if self.record else [(FOLDER, False)]
        chain += [("runs", self.make), (os.path.basename(run_folder(self.root, self.session)), self.make)]
        try:
            if _AT:
                where = os.open(where, os.O_RDONLY | os.O_DIRECTORY)
                self.held.append(where)
            for name, make in chain:
                where = _own_dir(where, name, make)
                if _AT:
                    self.held.append(where)
                if name == "runs" and self.make:
                    self._ignore(where)
        except BaseException:
            self.__exit__()
            raise
        return where

    def __exit__(self, *exc: Any) -> None:
        for fd in reversed(self.held):
            os.close(fd)

    @staticmethod
    def _ignore(runs: Any) -> None:
        """`runs/.gitignore`, made once, never through a link: the values of the calls stay out of commits."""
        path, at = _in(runs, ".gitignore")
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, 0o600, **at)
        except FileExistsError:
            return
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("*\n")


def run_rows(root: str, session: Any, record: Optional[str] = None) -> List[Dict[str, Any]]:
    """The task's ledger so far, never through a link; none when it cannot be read (the count starts over)."""
    try:
        with _Run(root, session, make=False, record=record) as run, \
                os.fdopen(_own_file(run, "ledger.jsonl", os.O_RDONLY), encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except Exception:  # noqa: BLE001 (a ledger that cannot be read must not stop the check)
        return []


def calls(root: str, session: Any, record: Optional[str] = None) -> int:
    """How many calls of this task were checked so far: one hold record each."""
    try:
        with _Run(root, session, make=False, record=record) as run, \
                os.fdopen(_own_file(run, "ledger.jsonl", os.O_RDONLY), encoding="utf-8") as f:
            return sum(1 for line in f if line.strip() and json.loads(line).get("kind") == "hold")
    except Exception:  # noqa: BLE001 (a ledger that cannot be read must not stop the check: the count starts over)
        return 0


def _replace(run: Any, name: str, text: str) -> None:
    """Written whole under a new name of its own, then moved in place: the band never reads half a file, and a link
    planted at either name is replaced, never written through."""
    tmp, at = _in(run, f".{name}.{os.urandom(8).hex()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, 0o600, **at)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        dst, _ = _in(run, name)
        os.replace(tmp, dst, **({"src_dir_fd": run, "dst_dir_fd": run} if _AT else {}))
    except BaseException:
        os.unlink(tmp, **at)
        raise


def record_of(root: str, record: Optional[str] = None) -> Tuple[Optional[Dict[str, Any]], Any]:
    """(the record, the binding) of the run: in the record folder the hook found, or the project's `.as-agreed`;
    (None, None) when record.json cannot be read (ASAG-344)."""
    folder = record or os.path.join(root, FOLDER)
    out: List[Any] = []
    for name in ("record.json", "binding.json"):
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                out.append(json.load(f))
        except (OSError, ValueError):
            out.append(None)
    rec = out[0] if isinstance(out[0], dict) else None
    return rec, out[1]


def confirmed(rec: Any) -> bool:
    """The record names the person who confirmed it and when (the hook refuses every check before that)."""
    return isinstance(rec, dict) and bool(str(rec.get("confirmed_by") or "").strip()) \
        and bool(str(rec.get("confirmed_at") or "").strip())


def write_run(root: str, session: Any, rows: Iterable[Mapping[str, Any]], record: Optional[str] = None) -> str:
    """Append one checked call's rows to the task's ledger, then rebuild `band.json` and `board.html` from it."""
    with _Run(root, session, make=True, record=record) as run:
        fd = _own_file(run, "ledger.jsonl", os.O_RDWR | os.O_APPEND | os.O_CREAT)
        with os.fdopen(fd, "r+", encoding="utf-8") as f:
            for r in rows:  # every row carries the release version that wrote it (0.4.0, ASAG-427 fix 5)
                f.write(json.dumps(dict(r, as_agreed_version=version.installed()), ensure_ascii=False,
                                   default=str) + "\n")
            f.flush()
            f.seek(0)
            every = [json.loads(line) for line in f if line.strip()]
        rec, binding = record_of(root, record)
        sure = rec if confirmed(rec) else None  # only a confirmed record is the denominator (review round 1, note 2)
        why = RECORD_NOT_FOUND if rec is None else RECORD_NOT_CONFIRMED
        shown = dict(state(every, record=sure, binding=binding, record_found=sure is not None, missing=why))
        shown.update(_version_surfaces(record or os.path.join(root, FOLDER)))  # ASAG-368
        _replace(run, "band.json", json.dumps(shown, ensure_ascii=False) + "\n")
        rec = sure
        _replace(run, "board.html", board_html(every, title=str(session or ""), record=rec, binding=binding,
                                               **_version_surfaces(record or os.path.join(root, FOLDER))))
    return run_folder(root, session, record)


# The Board's page when this folder has no checked step yet (ASAG-304): the nothing-agreed line leads (ASAG-360:
# the agreed words — what is missing and what makes the page count), the next step, and the built-in demo collapsed
# under it, marked as an example. Nothing above the demo's block is a number.
NO_TASK = "Nothing agreed in this folder yet — agree terms and this page counts your task."
NO_STEP = "No step of this task has been checked yet."  # a record is here (band-words.md row 1)
NEXT_STEP = ("Next step: give your agent the task with its limit or its date. As-Agreed writes down what was agreed, "
             "checks each step against it, and this page then shows your own task.")
DEMO_HEADING = "The built-in demo: an example, not your task"


def _own_json(path: str) -> Any:
    with os.fdopen(_own_file(None, path, os.O_RDONLY), encoding="utf-8") as f:
        return json.load(f)


def no_task_page(line: str = NO_TASK) -> str:
    """The no-task page, with the demo's outcome view, run in a temporary folder of its own that is then removed."""
    import contextlib
    import io
    from . import outcome
    from .demo import run_outcome_demo
    with tempfile.TemporaryDirectory(prefix="as-agreed-board-demo-") as work, \
            contextlib.redirect_stdout(io.StringIO()):
        run_outcome_demo(out_dir=work, quiet=True)
        folder = os.path.join(work, FOLDER)
        rec, binding = _own_json(os.path.join(folder, "record.json")), _own_json(os.path.join(folder, "binding.json"))
        receipts = read_rows(os.path.join(folder, "runs", "example", outcome.RECEIPTS), own=True)
        demo = outcome.body(rec, outcome.classify(rec, receipts, root=work, binding=binding), receipts, top="h3")
    # at 390 px nothing is wider than the screen: each table scrolls in its own box, as the drawing does (walk 3)
    demo = [x.replace("<table", '<div class="scroll"><table').replace("</table>", "</table></div>") for x in demo]
    e = lambda s: html.escape(s, quote=True)  # noqa: E731
    return outcome.page("As-Agreed Board", [
        '<p class="sub">As-Agreed &middot; Board</p>', f"<h1>{e(line)}</h1>", f"<p>{e(NEXT_STEP)}</p>",
        # ASAG-360: the demo is collapsed under the agreed line — an example, opened only on the reader's click
        '<details><summary class="demo">', e(DEMO_HEADING), "</summary>",
        '<p class="sub">Every term, hand-off and amount below belongs to the demo\'s invented order, run on its own '
        "in a temporary folder. None of it is yours.</p>", *demo, "</details>"],
        style="body{overflow-wrap:anywhere}")


def board_page(ledger: str, rows: Sequence[Mapping[str, Any]] = ()) -> str:
    """The page the Board button opens (ASAG-304), for the run folder that holds `ledger`: the designer's Sankey
    (`board_html`, M3, on Yuri's yes to ASAG-298's design), fed by the ledger the button already reads; before any
    checked term, the no-task page with the demo (no step yet when the project has a record). Nothing else of the run
    folder is read: not its receipts, not its own pages."""
    run = os.path.dirname(os.path.abspath(ledger))
    folder = os.path.dirname(os.path.dirname(run))
    if state(rows)["terms"]:
        return board_html(rows, title=ledger, **_version_surfaces(folder))  # ASAG-368
    return no_task_page(NO_STEP if os.path.lexists(os.path.join(folder, "record.json")) else NO_TASK)


def board_temp(rows: Iterable[Mapping[str, Any]], ledger: Optional[str] = None) -> str:
    """The Board page in a new private file (0o600) of the system's temporary folder; its path. The Board button
    opens this, built at the click, never the run folder's `board.html` or `statement.html`, which the agent can
    rewrite. With `ledger`, the page is `board_page`'s."""
    rows = list(rows)
    text = board_page(ledger, rows) if ledger is not None else board_html(rows)
    fd, path = tempfile.mkstemp(prefix="as-agreed-board-", suffix=".html")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def main(path: str, board: Optional[str] = None, board_temp_: bool = False,
         check_root: Optional[str] = None, disk_facts: Optional[str] = None) -> int:
    """`board_temp_` (the button's own call): the ledger is read only as a regular file, never through a link, and the
    page goes to a new private file whose path the JSON gives as `board`; with no ledger yet, the page is the no-task
    page (ASAG-309, ASAG-304). `check_root` (0.4.0, ASAG-427): the rows are replayed first (`band.replay`), each
    criterion with a record check re-measured on the disk under that folder, so a copied ledger renders on what was
    owed, not on what the agent said. `disk_facts`: a JSON file of `{path: bool}` — what the disk held when the
    obligee verified it — for ledgers whose disk is gone; rows graded from it cite it."""
    try:
        try:
            rows = read_rows(path, own=board_temp_)
            if check_root is not None or disk_facts is not None:
                disk, source = None, ""
                if disk_facts is not None:
                    with open(disk_facts, encoding="utf-8") as f:
                        facts = json.load(f)
                    disk = {k: bool(v) for k, v in (facts.get("fields") or facts.get("paths") or {}).items()}
                    source = str(facts.get("source") or disk_facts)
                rows = replay(rows, root=check_root, disk=disk, disk_source=source)
        except FileNotFoundError:
            if not board_temp_:
                print(f"as-agreed band: {path} cannot be read: no such file", file=sys.stderr)
                return 2
            rows = []  # the record is drafted, no call was checked yet: the page says so (ASAG-309)
        out = state(rows)
        out.update(_version_surfaces(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(path))))))
        if board_temp_:
            out["board"] = board_temp(rows, ledger=path)
        page = board_page(path, rows) if board else ""
    except OSError as e:
        why = "a link, not a regular file" if e.errno == errno.ELOOP else (e.strerror or str(e))
        print(f"as-agreed band: {path} cannot be read: {why}", file=sys.stderr)
        return 2
    except ValueError as e:  # a record or receipt that is not JSON: the button's toast says the page was not built
        print(f"as-agreed band: the Board page for {path} was not built: {e}", file=sys.stderr)
        return 2
    if board:
        with open(board, "w", encoding="utf-8") as f:
            f.write(page)
    print(json.dumps(out, ensure_ascii=False))
    return 0
