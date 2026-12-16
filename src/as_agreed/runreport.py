"""The run report (0.3.10, ASAG-374): the one page a person keeps and acts from when an order closes.

His words (ASAG-366, 2026-12-05/06): the statement is spectacular, but he wants "a short actionable report". The
Experience designer's copy spec defines it: one screen, five blocks, every line in business words —

1. What you asked for — the order, one line.
2. What arrived as agreed — one line per promise, each with its count and where it lives.
3. What didn't — only if non-zero; one line each, with whether it matters for his goal. The mode's work
   ("Held for you") also lands here (the counterfactual wording lands with ASAG-375).
4. Your files — what each file is and how to open it; README is the front door.
5. Your move — the acts only he can do, links first.

Two laws (the designer's): the report is **written by the machine at close, from the checked data — never from the
agent's prose**, so a success line can never run ahead of the proof; and it **lives next to the order, with a
permanent name and an "as of" time** — no temp folders. Everything on the page comes from the record, the
classified rows (`outcome.classify`), the receipts, the ledger and the deliverable files the record's own checks
count. Standard library only; no network.
"""
from __future__ import annotations

import html
import os
from typing import Any, List, Mapping, Optional, Sequence

from . import outcome
from .outcome import CHANGED, HELD, KEPT, LOST, NOT_PROVEN, _plural, _title
from .band import act_words  # noqa: PLC0415 (ASAG-423 fix run 2: one wording for an act)

__all__ = ["REPORT", "report_html"]

REPORT = "report.html"
HOW_TO_OPEN = {
    ".md": "open it in any text editor or preview",
    ".csv": "opens in your spreadsheet",
    ".jsonl": "data rows, one per line — open in any text editor",
    ".json": "data — open in any text editor",
    ".html": "open in your browser",
    ".txt": "open in any text editor",
}
FRONT_DOOR = "the front door — open it first, it leads to everything"


def _e(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _short(act: Any, most: int = 90) -> str:
    words = " ".join(str(act or "").split())
    return words if len(words) <= most else words[:most - 1].rstrip() + "..."


def _file_paths(record: Mapping[str, Any]) -> List[str]:
    """The deliverable files the record's own criteria checks name, in record order, without duplicates."""
    out: List[str] = []
    for c in record.get("commitments") or []:
        if not isinstance(c, dict):
            continue
        for a in c.get("acceptance_criteria") or []:
            chk = a.get("check") if isinstance(a, dict) else None
            path = chk.get("path") if isinstance(chk, dict) else None
            if isinstance(path, str) and path and path not in out:
                out.append(path)
    return out


def _term_files(record: Mapping[str, Any], cid: Any) -> List[str]:
    """The files the term's own criteria checks name."""
    for c in record.get("commitments") or []:
        if isinstance(c, dict) and str(c.get("commitment_id")) == str(cid):
            return [a["check"]["path"] for a in (c.get("acceptance_criteria") or [])
                    if isinstance(a, dict) and isinstance(a.get("check"), dict) and a["check"].get("path")]
    return []


def _headline(terms: Sequence[Mapping[str, Any]], unlisted: Sequence[str] = ()) -> str:
    """The one-line answer to "what happened" — honest first (counterexample 2): it says everything arrived only
    when every classified row reads kept. Kept-after-a-hold promises carry the count, as the Board does
    (ASAG-443 item 8: after a refusal, every surface names the hold). ASAG-496 (X88, H80): while a call ran
    through a tool no step lists, the page never says everything arrived — what was not checked is named instead."""
    n = len(terms)
    kept = sum(1 for t in terms if t["status"] == KEPT)
    after = sum(1 for t in terms if t["status"] == KEPT and t.get("after_hold"))
    hold = f" ({after} after a hold)" if after else ""
    if n and kept == n and unlisted:
        return (f"Done. {kept} of {_plural(n, 'promise')} arrived as agreed{hold} — and {len(unlisted)} call"
                f"{'s' if len(unlisted) != 1 else ''} outside the checked list were not checked, each named below.")
    if n and kept == n:
        return f"✅ Everything arrived as agreed — {kept} of {n} promises, checked by code{hold}."
    if not n:
        return "No promises were confirmed for this order, so nothing could be checked."
    missed = [t for t in terms if t["status"] in (HELD, LOST, CHANGED, NOT_PROVEN)]
    kinds = " and ".join(sorted({outcome.WORDS[t["status"]] for t in missed}))
    return (f"Done. {kept} of {_plural(n, 'promise')} arrived as agreed{hold}; the other {len(missed)} "
            f"are {kinds}, each below.")


def _asked(record: Mapping[str, Any], t: Mapping[str, Any]) -> str:
    """What he asked for, in business words, for block 2's parenthetical. An end-measured row carries the
    criterion's machinery text as its `agreed`; the bound of the term's own limit says it better ("at least 100").
    No bound, nothing worth the parenthesis."""
    agreed = str(t.get("agreed") or "")
    if "agreed grade:" not in agreed:
        return agreed
    for c in record.get("commitments") or []:
        if not isinstance(c, dict) or str(c.get("commitment_id")) != str(t.get("commitment_id")):
            continue
        limit = c.get("limit") if isinstance(c.get("limit"), dict) else {}
        for a in c.get("acceptance_criteria") or []:
            spec = limit.get(a.get("field")) if isinstance(a, dict) else None
            if isinstance(spec, dict):
                for key, word in (("min", "at least"), ("max", "at most")):
                    if key in spec and isinstance(spec[key], (int, float)):
                        return f"{word} {spec[key]}"
    return ""


def _arrived_line(t: Mapping[str, Any], record: Mapping[str, Any]) -> str:
    """Block 2's line for one kept promise: what it is, its count, where it lives — the count from the row the
    machine classified (a receipt's value or a counted file), the where from the record's own check path."""
    where = ""
    if t.get("measured") and t.get("where") == outcome.AT_END:
        paths = _term_files(record, t["commitment_id"])
        if paths:
            where = f"lives in <code>{_e(paths[0])}</code>"
    if not where and t.get("k"):
        where = f"proven at hand-off {t['k']} ({_e(t['where'])})"
    arrived = str(t.get("arrived") or "").strip()
    plain = arrived.casefold()
    count = f"<b>{_e(arrived)}</b> — " if arrived and plain not in ("true", "false", "nothing") else ""
    tail = f" · {where}" if where else ""
    asked = _asked(record, t)
    agreed = f" (you asked: {_e(asked)})" if asked else ""
    return f"<li>{count}{_e(_short(act_words(t['act'], t.get('modality'))))}{agreed}{tail}</li>"


def _miss_line(t: Mapping[str, Any]) -> str:
    """Block 3's line for one miss: what happened and whether it matters for his goal (a must does, a should
    does not stand in the way)."""
    css = outcome.CSS[t["status"]]
    why = t.get("reason") or (f"agreed {_e(t.get('agreed'))}, arrived {_e(t.get('arrived'))}"
                              if t.get("arrived") else "no proof came")
    matters = ("It is a must of your order, so it matters."
               if t.get("modality") in outcome.MUSTS else
               "It is a should — your order stands without it; read it when you have a minute.")
    return f'<li class="{css}"><b>{_e(_short(act_words(t["act"], t.get("modality"))))}</b>: {_e(_short(why))}. {matters}</li>'


def _unlisted_line(unlisted: Sequence[str]) -> str:
    """ASAG-496: the report's own line for calls no step lists — the tools named, nothing claimed about them."""
    names = ", ".join(f"<code>{_e(t)}</code>" for t in dict.fromkeys(unlisted))
    n = len(unlisted)
    return (f'<li class="np"><b>Unchecked calls:</b> {n} call{"s" if n != 1 else ""} ran outside the checked '
            f"list — {names}. Code checks each step the owner lists; nothing shows what these did.</li>")


def _held_line(terms: Sequence[Mapping[str, Any]]) -> str:
    """The mode's work (block 3): what a hold stopped before it took effect, from the classified rows. The
    Watch-counterfactual wording lands with the mode-visibility card (ASAG-375)."""
    held = [t for t in terms if t["status"] == outcome.HELD and not t.get("after_hold")]
    n = len(held)
    if not n:
        return ""
    return (f'<li class="kept"><b>Held for you:</b> {n} step{"s" if n != 1 else ""} stopped before taking '
            "effect — nothing unproven entered your result.</li>")


def _existing_files(record: Mapping[str, Any], root: Optional[str]) -> List[str]:
    """The deliverable files the record's checks name that exist under `root`, in record order."""
    out = []
    for path in _file_paths(record):
        if path in out:
            continue
        if root and not os.path.isfile(os.path.join(root, path)):
            continue
        out.append(path)
    return out


def _file_line(path: str) -> str:
    name = os.path.basename(path)
    what = FRONT_DOOR if name.lower() == "readme.md" else \
        HOW_TO_OPEN.get(os.path.splitext(name)[1].lower(), "open in any text editor")
    return f'<li><a href="{_e(path)}"><code>{_e(path)}</code></a> — {what}</li>'


def _move(record: Mapping[str, Any], terms: Sequence[Mapping[str, Any]],
          root: Optional[str], unlisted: Sequence[str] = ()) -> List[str]:
    """Block 5: links first, then only the person-acts — a person reading only the report can answer: what
    happened, is anything waiting on me, what do I do next (counterexample 4). Sends stay his; the report never
    names an agent's next step."""
    files = _existing_files(record, root)
    out: List[str] = []
    if files:
        front = next((p for p in files if os.path.basename(p).lower() == "readme.md"), files[0])
        out.append(f"<li>Start from your files: {_file_line(front)[4:-5]}</li>")
    waits: List[str] = []
    for t in terms:
        # ASAG-443 item 8: the waiting list is the band's — every term code could not prove waits for the
        # person's read at the close, never only the ones an ask left open
        if t["status"] == NOT_PROVEN:
            waits.append(f"<li>Read and answer: <b>{_e(_short(act_words(t['act'], t.get('modality'))))}</b> — say whether it is as it should "
                         "be.</li>")
    for t in terms:
        if t["status"] in (LOST, CHANGED):
            waits.append(f"<li>Decide: <b>{_e(_short(act_words(t['act'], t.get('modality'))))}</b> — run the step again with the agreed value, "
                         f"or agree what arrived ({_e(_short(str(t.get('arrived') or 'the new value'), 60))}) and "
                         "update the record.</li>")
    if unlisted:  # ASAG-496: what ran outside the list is the person's to read; code did not check it
        names = ", ".join(f"<code>{_e(t)}</code>" for t in dict.fromkeys(unlisted))
        waits.insert(0, f"<li>Read what these did: {names} ran outside the checked list — code did not check "
                        "them.</li>")
    shown, more = waits[:7], len(waits) - 7
    out += shown
    if more > 0:
        out.append(f"<li>and {more} more in the Statement, each with its proof.</li>")
    if not waits:
        out.append("<li>Nothing waits on you — " + ("the order is closed." if not files else
                                                    "the files above are yours to work from.") + "</li>")
    return out


STYLE = """
body{font:15px/1.5 -apple-system,"Segoe UI",Helvetica,Arial,sans-serif;color:#1d1d1f;margin:2rem auto;
max-width:760px;padding:0 1rem}
h1{font-size:1.45rem;margin:0 0 .25rem}h2{font-size:1.05rem;margin:1.3rem 0 .4rem}
.sub{color:#555;margin:.25rem 0 .8rem;font-size:.92em}
.status{font-weight:700;font-size:1.05rem;margin:.4rem 0}
section.blocks{border:1px solid #e5e5ea;border-radius:10px;padding:.9rem 1.1rem;margin:.9rem 0}
section.blocks h2{margin-top:.2rem}
ul{margin:.2rem 0 0;padding-left:1.15rem}li{margin:.35rem 0}
.kept{color:#1d6b2f}.held{color:#8250df}.changed{color:#8a5100}.lost{color:#a40e26}.np{color:#6e6e73}
a{color:#0a6cff;text-decoration:none}code{background:#f5f5f7;border-radius:4px;padding:.05rem .3rem}
@media (max-width:640px){body{margin:1rem auto}h1{font-size:1.2rem}}
"""


def report_html(record: Mapping[str, Any], terms: Sequence[Mapping[str, Any]],
                receipts: Sequence[Mapping[str, Any]] = (), ledger: Sequence[Mapping[str, Any]] = (),
                as_of: Optional[str] = None, root: Optional[str] = None,
                unlisted: Sequence[str] = ()) -> str:
    """The run report: one screen, five blocks, written from the checked data only (`terms` are the close's
    classified rows — the same rows the Statement, the band and the close line read, ASAG-373). `root`: the
    project folder, for the deliverable files' existence and links. `as_of`: the time the page carries."""
    when = as_of or outcome._now()
    n = len(terms)
    counts = {k: sum(1 for t in terms if t["status"] == k)
              for k in (KEPT, HELD, CHANGED, LOST, NOT_PROVEN)}
    headline = _headline(terms, unlisted)
    misses = [t for t in terms if t["status"] in (HELD, LOST, CHANGED, NOT_PROVEN)]
    held = _held_line(terms)
    files = _existing_files(record, root)
    parts = [f"<h1>{_e(_title(record))}</h1>",
             f'<p class="sub">{_plural(n, "promise")} · written by the machine at close from the checked data · '
             f"as of {_e(when)}</p>",
             f'<p class="status">{_e(headline)}</p>',
             '<section class="blocks"><h2>What you asked for</h2>'
             f"<p>{_e(str(record.get('order') or _title(record)).strip())}</p></section>",
             '<section class="blocks"><h2>What arrived as agreed</h2><ul>'
             + "".join(_arrived_line(t, record) for t in terms if t["status"] == KEPT)
             + "</ul>"
             + (f'<p class="sub">each count above is read off a receipt or counted from its file — '
                f'{counts[KEPT]} of {n} proved.</p>' if n else "")
             + "</section>"]
    if misses or held or unlisted:
        parts.append('<section class="blocks"><h2>What didn\'t</h2><ul>' + held
                     + (_unlisted_line(unlisted) if unlisted else "")
                     + "".join(_miss_line(t) for t in misses) + "</ul></section>")
    parts.append('<section class="blocks"><h2>Your files</h2><ul>'
                 + ("".join(_file_line(p) for p in files)
                    or "<li>The deliverables live where the Statement's table names them.</li>")
                 + "</ul></section>")
    parts.append('<section class="blocks"><h2>Your move</h2><ul>' + "".join(_move(record, terms, root, unlisted))
                 + "</ul></section>")
    tally = " · ".join(f"{outcome.LABELS[k]}: {counts[k]}"
                       for k in (KEPT, HELD, CHANGED, LOST, NOT_PROVEN))
    parts.append(f'<p class="sub" data-kept="{counts[KEPT]}" data-held="{counts[HELD]}" '
                 f'data-changed="{counts[CHANGED]}" data-lost="{counts[LOST]}" '
                 f'data-not-proven="{counts[NOT_PROVEN]}">{_e(tally)}</p>')
    parts.append('<p class="sub">The full proof is statement.html beside this page; every count here is one tally '
                 "with it.</p>")
    return outcome.page(f"Your run report: {_title(record)}", parts, style=STYLE)
