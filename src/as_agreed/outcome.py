"""The outcome view (0.3.0, ASAG-250; D-395): what arrived as agreed, and what was lost between agents and where.

The hook (`hook.py`) writes one receipt per bound hand-off into `runs/<session>/receipts.jsonl`, each holding only
the terms its step owes (`secure.owed_at`). At the end of a turn (Claude Code's Stop event) it calls `write_session`,
which reads those receipts against the confirmed record and writes `runs/<session>/statement.html`.

Each term of the record gets one outcome, by code, never by a reader:
    kept         every line the hand-offs owed for it was kept, or, for a term due at the end, its check met
    changed      first held as changed at a hand-off (the hand-off is named)
    lost         first held as lost at a hand-off, or its check at the end found nothing
    not checked  no hand-off owed it and no check code runs at the end (a judge's grade waits for the judge), or
                 its step never ran
A term due at the end, or with no due step, is never owed at a hand-off: at the end, a criterion's `check` runs
(`evidence.run_check`) under the project folder, except `command_exit`, which the hook never runs.

The page opens offline: inline style, an inline SVG, no script, no outside asset, every value escaped. Above the
Sankey (agreed terms -> kept, changed, lost, not checked), the conclusion in two parts: what you got as agreed and what
was lost between agents; where the record names its `purpose`, one line for the manager. The words follow the
one-page wording of ASAG-239 (`core-one-page.md`): the Experience designer's spec (ASAG-251) was not there when this
was built.
Standard library only; no network.
"""
from __future__ import annotations

import html
import json
import os
from typing import Any, Dict, List, Optional, Sequence

from . import secure

__all__ = ["KEPT", "CHANGED", "LOST", "NOT_CHECKED", "AT_END", "classify", "render", "write_session"]

KEPT, CHANGED, LOST, NOT_CHECKED = "kept", "changed", "lost", "not checked"
OUTCOMES = (KEPT, CHANGED, LOST, NOT_CHECKED)
AT_END = "the end"
LABELS = {KEPT: "Kept as agreed", CHANGED: "Changed", LOST: "Lost", NOT_CHECKED: "Not checked"}
COLOURS = {KEPT: "#2e7d4f", CHANGED: "#b26a00", LOST: "#b3261e", NOT_CHECKED: "#8a8a8e"}
RECEIPTS, PAGE = "receipts.jsonl", "statement.html"


def _e(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _end_check(c: Dict[str, Any], root: Optional[str]) -> Dict[str, Any]:
    from .evidence import run_check, same
    for a in c.get("acceptance_criteria") or []:
        if not isinstance(a, dict) or not isinstance(a.get("check"), dict):
            continue
        if a["check"].get("kind") == "command_exit":
            return {"status": NOT_CHECKED, "where": None, "reason": "its check runs a command, which the hook never "
                                                                   "runs; run it yourself"}
        try:
            m = run_check(a["check"], root=root)
        except Exception as e:  # noqa: BLE001 (a check that cannot run proves nothing)
            return {"status": NOT_CHECKED, "where": None, "reason": f"its check could not run: {type(e).__name__}"}
        if not m.ran:
            return {"status": NOT_CHECKED, "where": None, "reason": f"its check did not run: {m.reason}"}
        want = a.get("equals", True)
        if same(m.value, want):
            return {"status": KEPT, "where": AT_END, "reason": f"checked at the end by code ({m.kind}): {m.reason}"}
        return {"status": LOST, "where": AT_END, "reason": f"checked at the end by code ({m.kind}): found "
                                                           f"{json.dumps(m.value, default=str)}, agreed {want}"}
    route = secure.proof_route(c)
    why = f"proven by {route}; no code checks it at the end" if route else "no proof route"
    return {"status": NOT_CHECKED, "where": None, "reason": why}


def classify(record: Dict[str, Any], receipts: Sequence[Dict[str, Any]], *, root: Optional[str] = None,
             binding: Any = None) -> List[Dict[str, Any]]:
    """One outcome per term of the record, in record order. `receipts`: the rows of receipts.jsonl, in order."""
    out = []
    for c in record.get("commitments") or []:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("commitment_id"))
        lines = [(r.get("step"), x) for r in receipts for x in (r.get("receipt") or {}).get("lines") or []
                 if x.get("commitment_id") == cid]
        held = next(((s, x) for s, x in lines if x.get("status") in (CHANGED, LOST)), None)
        kept = [(s, x) for s, x in lines if x.get("status") in ("kept", "carried_by_other")]
        row = {"commitment_id": cid, "act": str(c.get("act") or cid), "due": c.get(secure.DUE_KEY)}
        if held:
            row.update(status=held[1]["status"], where=held[0], reason=held[1].get("reason", ""))
        elif kept and len(kept) == len(lines):
            row.update(status=KEPT, where=kept[-1][0], reason=kept[-1][1].get("reason", ""))
        elif lines:
            row.update(status=NOT_CHECKED, where=None, reason="; ".join(sorted({str(x.get("reason")) for _, x in lines
                                                                               if x.get("status") == "unchecked"})))
        elif secure.due_step(c, binding)[0] in (None, secure.END):
            row.update(_end_check(c, root))
        else:
            row.update(status=NOT_CHECKED, where=None, reason="its step never ran")
        out.append(row)
    return out


# --- the page

def _sankey(terms: Sequence[Dict[str, Any]]) -> str:
    n = len(terms)
    counts = {k: sum(1 for t in terms if t["status"] == k) for k in OUTCOMES}
    w, h, pad, node_w, gap = 720, 260, 20, 14, 14
    usable = h - 2 * pad - gap * (len(OUTCOMES) - 1)
    unit = usable / max(n, 1)
    left_x, right_x = 150, w - 230
    parts = [f'<svg class="sankey" role="img" aria-label="Agreed terms and what became of them" viewBox="0 0 {w} {h}" '
             f'width="100%" style="max-width:{w}px">']
    left_h = unit * n
    left_y = pad + (usable + gap * (len(OUTCOMES) - 1) - left_h) / 2
    parts.append(f'<rect x="{left_x - node_w}" y="{left_y:.1f}" width="{node_w}" height="{max(left_h, 2):.1f}" '
                 f'fill="#3a3a3c"/>')
    parts.append(f'<text x="{left_x - node_w - 8}" y="{left_y + left_h / 2:.1f}" text-anchor="end" '
                 f'dominant-baseline="middle">Agreed: {n} term{"s" if n != 1 else ""}</text>')
    y_left, y_right = left_y, pad
    for k in OUTCOMES:
        v = counts[k]
        bh = unit * v
        node_h = max(bh, 2)
        colour = COLOURS[k]
        if v:
            mid = (left_x + right_x) / 2
            parts.append(f'<path d="M{left_x},{y_left:.1f} C{mid},{y_left:.1f} {mid},{y_right:.1f} {right_x},'
                         f'{y_right:.1f} L{right_x},{y_right + bh:.1f} C{mid},{y_right + bh:.1f} {mid},'
                         f'{y_left + bh:.1f} {left_x},{y_left + bh:.1f} Z" fill="{colour}" fill-opacity="0.35"/>')
        parts.append(f'<rect x="{right_x}" y="{y_right:.1f}" width="{node_w}" height="{node_h:.1f}" fill="{colour}"/>')
        parts.append(f'<text x="{right_x + node_w + 8}" y="{y_right + node_h / 2:.1f}" dominant-baseline="middle">'
                     f'{_e(LABELS[k])}: {v}</text>')
        y_left += bh
        y_right += node_h + gap
    parts.append("</svg>")
    return "".join(parts)


STYLE = """
body{font:15px/1.45 -apple-system,"Segoe UI",Helvetica,Arial,sans-serif;color:#1d1d1f;margin:2rem auto;max-width:60rem;
padding:0 1rem}
h1{font-size:1.5rem;margin:0 0 .25rem}h2{font-size:1.15rem;margin:1.5rem 0 .25rem}
.sub,.note{color:#555;font-size:.92em}.got{border-left:4px solid #2e7d4f;padding:.25rem .75rem;margin:.75rem 0}
.lost{border-left:4px solid #b3261e;padding:.25rem .75rem;margin:.75rem 0}
.manager{font-weight:600;margin:1rem 0}
svg text{font:13px -apple-system,"Segoe UI",Helvetica,Arial,sans-serif;fill:#1d1d1f}
table{border-collapse:collapse;width:100%;margin:.5rem 0 1rem}
th,td{border-bottom:1px solid #ddd;padding:.35rem .5rem;text-align:left;vertical-align:top}th{background:#f5f5f7}
"""


def _where(t: Dict[str, Any]) -> str:
    if t["where"] == AT_END:
        return f"{t['status']} at the end"
    return f"{t['status']} at the hand-off {t['where']}"


def _plural(n: int, word: str = "term") -> str:
    return f"{n} {word}{'s' if n != 1 else ''}"


def conclusions(record: Dict[str, Any], terms: Sequence[Dict[str, Any]]) -> List[str]:
    """The plain conclusion, as HTML paragraphs: what you got as agreed, what was lost between agents, the manager's
    line where the record names its purpose."""
    n = len(terms)
    kept = [t for t in terms if t["status"] == KEPT]
    gone = [t for t in terms if t["status"] in (CHANGED, LOST)]
    unchecked = [t for t in terms if t["status"] == NOT_CHECKED]
    got = f"<b>What you got as agreed: {len(kept)} of {_plural(n)}</b>"
    got += (": " + "; ".join(_e(t["act"]) for t in kept) + ".") if kept else "."
    if gone:
        lost = (f"<b>What was lost between agents: {len(gone)} of {_plural(n)}</b>: "
                + "; ".join(f"{_e(t['act'])}: {_e(_where(t))}" for t in gone) + ".")
    else:
        lost = "<b>What was lost between agents: nothing</b> that code checked."
    out = [f'<p class="got">{got}</p>', f'<p class="lost">{lost}</p>']
    if unchecked:
        out.append(f'<p class="note">Not checked: {_plural(len(unchecked))}: '
                   + "; ".join(f"{_e(t['act'])} ({_e(t['reason'])})" for t in unchecked) + ".</p>")
    purpose = record.get("purpose")
    if isinstance(purpose, str) and purpose.strip():
        checked = n - len(unchecked)
        if checked == 0:
            verdict = "Nothing owed was checked, so its outcome is not known."
        elif gone:
            verdict = (f"It did not arrive as agreed: {len(gone)} of {_plural(checked)} owed by a step or at the end "
                       f"{'was' if len(gone) == 1 else 'were'} changed or lost.")
        else:
            verdict = f"It arrived as agreed: {len(kept)} of {_plural(checked)} owed by a step or at the end kept."
        out.append(f'<p class="manager">For the manager: the order was to {_e(purpose.strip())}. {_e(verdict)}</p>')
    return out


def render(record: Dict[str, Any], terms: Sequence[Dict[str, Any]], receipts: Sequence[Dict[str, Any]] = (),
           *, title: str = "Statement: what arrived as agreed, and what was lost") -> str:
    counts = {k: sum(1 for t in terms if t["status"] == k) for k in OUTCOMES}
    body = [f"<h1>{_e(title)}</h1>",
            '<p class="sub">Read by code from the confirmed record and the receipt of each hand-off. No AI reader '
            "decided any line.</p>"]
    body += conclusions(record, terms)
    body.append(f'<p class="sub" data-kept="{counts[KEPT]}" data-changed="{counts[CHANGED]}" '
                f'data-lost="{counts[LOST]}" data-not-checked="{counts[NOT_CHECKED]}">'
                + " · ".join(f"{_e(LABELS[k])}: {counts[k]}" for k in OUTCOMES) + "</p>")
    body.append(_sankey(terms))
    body.append("<h2>Each term</h2><table><tr><th>term</th><th>outcome</th><th>where</th><th>why</th></tr>")
    for t in terms:
        where = "the end" if t["where"] == AT_END else (f"hand-off {t['where']}" if t["where"] else "")
        body.append(f"<tr><td>{_e(t['act'])}<br><span class=\"note\">{_e(t['commitment_id'])}</span></td>"
                    f"<td>{_e(LABELS[t['status']])}</td><td>{_e(where)}</td><td>{_e(t['reason'])}</td></tr>")
    body.append("</table>")
    if receipts:
        body.append("<h2>Hand-offs</h2><table><tr><th>hand-off</th><th>verdict</th><th>time to verdict</th>"
                    "<th>since confirm</th><th>receipt</th></tr>")
        for r in receipts:
            since = r.get("since_confirm_s")
            body.append(f"<tr><td>{_e(r.get('step'))}</td><td>{_e(r.get('decision'))}</td>"
                        f"<td>{_e(r.get('verdict_ms'))} ms</td>"
                        f"<td>{_e('' if since is None else f'{since} s')}</td>"
                        f"<td>{_e((r.get('receipt') or {}).get('receipt_id', ''))}</td></tr>")
        body.append("</table>")
    body.append('<p class="note">Kept: the entry is there, the value matches the record, and the proof reaches the '
                "agreed grade. Changed or lost: code found another value, or none, at the hand-off named. Not checked: "
                "no step owed the term and no code checks it at the end; its grade waits for the judge agreed.</p>")
    return ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            f"<title>{_e(title)}</title><style>{STYLE}</style></head><body>\n" + "\n".join(body)
            + "\n</body></html>\n")


def write_session(root: str, session: Any, folder: str, record: Optional[str] = None) -> Optional[str]:
    """Read the session's receipts and write its Statement; the page's path, or None when no hand-off was checked.
    `folder`: where record.json is; `record`: the record folder the hook found elsewhere (as `band.py` takes it)."""
    from .band import _Run, _own_file, _replace, run_folder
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
    terms = classify(rec, rows, root=root, binding=binding)
    with _Run(root, session, make=True, record=record) as run:
        _replace(run, PAGE, render(rec, terms, rows))
    return os.path.join(run_folder(root, session, record), PAGE)
