"""The Statement, the decision maker's first view (0.2.0, design-ledger part 8; D-261).

CORNERSTONE.md line 36: "The receipt is what the person who answers for the result can hand to the other side." Per
order, the Statement shows what was owed, what was proven and what could not be, and what the local Hold did before
the effect: held, stopped to ask a person, or passed with each term's grade written. It carries no score: each owed
line is named with the grade agreed, the grade code found, and what that does.

`render(results)` gives one HTML page that opens offline: inline style only, no script, no outside asset, every
value escaped. `write(path, results)` writes it as a new private file, then renames it onto the name, so it never
writes through a link or into another file (security review 1, finding 2). `run_folder(folder, ...)` is
`as-agreed statement <folder>`: it reads `commitments.json` and the folder's commit stage (the stage with the highest
prefix) as one hand-off, screens that stage's own text for typed values, and never cuts the prose into claims (S2d
finding 5). Its exit code: 0 lets the effect go ahead; any other code stops it. 1 is the Hold's stop, and a record or
stage that cannot be read is a stop too, with its page written (finding 4); 2 is a usage error.
Standard library only; no network.
"""
from __future__ import annotations

import html
import json
import os
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .band import _AT, _own_dir, _own_file
from .hold_local import HoldResult, held, hold_local
from .receipt import DELIVERY_KEYS, load_terms
from .setting import ASK, HOLD, PASS, RECORD

__all__ = ["counts", "render", "write", "run_folder", "STRUCTURED_VALUE_LINE"]

HEADLINE = {HOLD: "Held before the effect: a term owed was lost, changed, or could not be read.",
            ASK: "Stopped before the effect: a person is asked, because the proof is below the agreed grade and the "
                 "effect cannot be undone.",
            RECORD: "Passed. What could not be proven is written below, with its grade.",
            PASS: "Passed. Every owed term is proven at its agreed grade."}
ACTION_WORDS = {HOLD: "holds", ASK: "a person is asked", RECORD: "written on the receipt", PASS: "proven"}
STRUCTURED_VALUE_LINE = ("A value given as a structure under its field, such as {\"value\": true, \"at\": ...}, reads "
                         "as not stated, and so short of its grade. A hold or a question it causes may be a false "
                         "alarm; it is never a pass that should not have been.")
STYLE = """
body{font:15px/1.45 -apple-system,"Segoe UI",Helvetica,Arial,sans-serif;color:#1d1d1f;margin:2rem auto;max-width:72rem;
padding:0 1rem}
h1{font-size:1.5rem;margin:0 0 .25rem}h2{font-size:1.15rem;margin:2rem 0 .25rem}
.sub{color:#555;margin:0 0 1rem}.headline{font-weight:600;margin:.5rem 0}
.counts span{display:inline-block;margin-right:1.25rem}
table{border-collapse:collapse;width:100%;margin:.5rem 0 1rem}
th,td{border-bottom:1px solid #ddd;padding:.35rem .5rem;text-align:left;vertical-align:top}
th{font-weight:600;background:#f5f5f7}
.held{color:#a40e26}.ask{color:#8a5100}.record{color:#444}.pass{color:#1d6b2f}
.why{color:#555;font-size:.9em}.note{color:#555;font-size:.9em}
"""


def _e(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _v(value: Any) -> str:
    if value is None:
        return "not given"
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def counts(result: HoldResult) -> Dict[str, int]:
    """Owed, proven and not proven lines, and the screened lines, of one hand-off."""
    screened = len(result.receipt.screened) if result.receipt is not None else 0
    if result.error is not None:
        return {"owed": result.owed_terms, "proven": 0, "not_proven": result.owed_terms, "screened": screened}
    rows = result.rows
    proven = sum(1 for r in rows if r["action"] == PASS)
    return {"owed": len(rows), "proven": proven, "not_proven": len(rows) - proven, "screened": screened}


def _grade_cell(r: Dict[str, Any]) -> str:
    if r["agreed"] is None:
        return "no grade agreed"
    return f"agreed: {_e(r['agreed'])}<br>found: {_e(r['found'] or 'nothing')}"


def _section(result: HoldResult) -> List[str]:
    c = counts(result)
    name = result.order or result.hop
    cls = {HOLD: "held", ASK: "ask", RECORD: "record", PASS: "pass"}.get(result.action, "held")
    out = [f'<section><h2>{_e(name)}</h2>',
           f'<p class="sub">hand-off {_e(result.hop)}; the effect '
           f'{"cannot" if result.irreversible else "can"} be undone'
           + (f"; receipt {_e(result.receipt.receipt_id)}" if result.receipt is not None else "") + "</p>",
           f'<p class="headline {cls}">{_e(HEADLINE.get(result.action, result.action))}</p>',
           f'<p class="counts"><span data-owed="{c["owed"]}">{c["owed"]} owed</span>'
           f'<span data-proven="{c["proven"]}">{c["proven"]} proven</span>'
           f'<span data-not-proven="{c["not_proven"]}">{c["not_proven"]} could not be proven</span></p>']
    if result.error is not None:
        out.append(f'<p class="held">The delivery could not be read: {_e(result.error)}. Nothing in it counts as '
                   f'proven.</p>')
    rows = result.rows
    if rows:
        out.append("<table><tr><th>term</th><th>owed</th><th>arrived</th><th>grade</th><th>what it does</th></tr>")
        for r in rows:
            what = ACTION_WORDS.get(r["action"], r["action"])
            k = {HOLD: "held", ASK: "ask", RECORD: "record", PASS: "pass"}.get(r["action"], "held")
            out.append(f'<tr><td>{_e(r["act"] or r["commitment_id"])}<br><span class="why">{_e(r["field"])}</span>'
                       f'</td><td>{_e(_v(r["owed"]))}</td><td>{_e(_v(r["value"]))}</td><td>{_grade_cell(r)}</td>'
                       f'<td class="{k}">{_e(what)}</td></tr>')
        out.append("</table>")
        missing = [r for r in rows if r["action"] != PASS]
        if missing:
            out.append("<h3>What could not be proven, and why</h3><ul>")
            for r in missing:
                out.append(f'<li><b>{_e(r["act"] or r["commitment_id"])}</b> ({_e(r["field"])}): '
                           f'{_e(r["reason"])}</li>')
            out.append("</ul>")
    screened = result.receipt.screened if result.receipt is not None else ()
    if screened:
        out.append("<h3>Stated in the hand-off's own text, different from the record</h3><ul>")
        for s in screened:
            out.append(f'<li>{_e(s.commitment_id)} ({_e(s.field)}): stated {_e(_v(s.stated))} where '
                       f'{_e(_v(s.owed))} was agreed, at {_e(s.where)}. Written on the receipt; it does not hold '
                       f'alone.</li>')
        out.append("</ul>")
    for n in result.notes:
        out.append(f'<p class="note">{_e(n)}</p>')
    out.append("</section>")
    return out


def render(results: Sequence[HoldResult], *, title: str = "Statement: what was owed, and what was proven") -> str:
    """One HTML page, one section per order, in the order given."""
    body = [f"<h1>{_e(title)}</h1>",
            '<p class="sub">Read from the agreed record and each hand-off by code. Each owed line shows the grade of '
            'proof the parties agreed, the grade code found, and what that does.</p>']
    for r in results:
        body.extend(_section(r))
    body.append('<h2>How to read this page</h2><ul class="note">'
                "<li>Proven: the entry is there, the value matches the record, and the evidence reaches the agreed "
                "grade.</li>"
                "<li>A person is asked only where the effect cannot be undone; everywhere else a shortfall is "
                "written here with its grade.</li>"
                f"<li>{_e(STRUCTURED_VALUE_LINE)}</li></ul>")
    return ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            f"<title>{_e(title)}</title><style>{STYLE}</style></head><body>\n" + "\n".join(body)
            + "\n</body></html>\n")


def _put(where: Any, name: str, data: bytes) -> None:
    """`data` as a new 0o600 file beside `name` in the folder `where` (a handle or a checked path), then renamed onto
    `name`: a link or a hard link at `name` is replaced as a name, and what it pointed to is never written."""
    tmp = f".{name}.{os.urandom(6).hex()}.tmp"
    fd = _own_file(where, tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        if _AT:
            os.replace(tmp, name, src_dir_fd=where, dst_dir_fd=where)
        else:
            os.replace(os.path.join(where, tmp), os.path.join(where, name))
    except BaseException:
        try:
            os.unlink(tmp, dir_fd=where) if _AT else os.unlink(os.path.join(where, tmp))
        except OSError:
            pass
        raise


def _in_folder(folder: str, sub: Optional[str], name: str, data: bytes) -> None:
    """Write `name` in `folder` (as the caller named it), or in its own subfolder `sub`, which is made 0o700 and
    refused when it is a link."""
    root = os.open(folder, os.O_RDONLY | os.O_DIRECTORY) if _AT else folder
    inner = None
    try:
        inner = _own_dir(root, sub, make=True) if sub else root
        _put(inner, name, data)
    finally:
        if _AT:
            if inner is not None and inner != root:
                os.close(inner)
            os.close(root)


def write(path: str, results: Sequence[HoldResult], **kw: Any) -> str:
    """Write the page to `path`, never through a link; the path written."""
    parent, name = os.path.split(os.path.abspath(path))
    if not name:
        raise ValueError(f"{path} names a folder, not a file")
    _in_folder(parent, None, name, render(results, **kw).encode("utf-8"))
    return path


def _delivery(outputs: Any) -> Dict[str, Any]:
    if isinstance(outputs, dict) and "values" in outputs and all(k in DELIVERY_KEYS for k in outputs):
        return outputs
    if isinstance(outputs, dict):
        return {"values": outputs}
    return {"values": {}}


def run_folder(folder: str, *, irreversible: bool, out: Optional[str] = None,
               root: Optional[str] = None) -> Tuple[int, List[str]]:
    """`as-agreed statement <folder>`: exit 1 when the Hold stops the effect, 0 when it passes, and the lines to
    print. A record or a commit stage that cannot be read holds (exit 1, its page written). A folder without
    `commitments.json` or a commit stage is a ValueError (a usage error, exit 2). Any exit but 0 stops the effect."""
    from .importers.stages import COMMITMENTS_FILE, PROSE, read_json, stage_files, stage_name, stage_outputs
    path = os.path.join(folder, COMMITMENTS_FILE)
    if not os.path.isfile(path):
        raise ValueError(f"no {COMMITMENTS_FILE} in {folder}")
    stages = stage_files(folder)
    if len(stages) < 2:
        raise ValueError(f"need the order and a commit stage in {folder} (for example 01-order.md, 02-commit.md)")
    commit = stages[-1]
    hop = stage_name(commit)
    ref = f"{os.path.basename(os.path.abspath(folder))}/{COMMITMENTS_FILE}"
    n = 0
    try:  # fail closed: what cannot be read holds, as inside hold_local (finding 4)
        record = read_json(path)
        n = len(load_terms(record))
        delivery = _delivery(stage_outputs(commit))
        texts = {}
        if commit.lower().endswith(PROSE):
            with open(commit, encoding="utf-8") as f:
                texts[os.path.basename(commit)] = f.read()
    except Exception as e:
        res = held(e, hop=hop, irreversible=irreversible, record_ref=ref, owed_terms=n)
    else:
        res = hold_local(record, delivery, hop=hop, irreversible=irreversible, record_ref=ref, root=root, texts=texts)
    data = render([res]).encode("utf-8")
    if out is None:
        _in_folder(folder, "as-agreed", "statement.html", data)
        out = os.path.join(folder, "as-agreed", "statement.html")
    else:
        parent, name = os.path.split(os.path.abspath(out))
        if not name:
            raise ValueError(f"{out} names a folder, not a file")
        _in_folder(parent, None, name, data)
    c = counts(res)
    lines = [f"commitments {n} read from {COMMITMENTS_FILE}; claims 0 read (the commit stage's text is screened for "
             f"typed values, never cut into claims)",
             f"commit stage {os.path.basename(commit)}: owed {c['owed']}, proven {c['proven']}, "
             f"not proven {c['not_proven']}, screened {c['screened']}",
             f"the Hold: {res.action}" + (" (the effect is stopped)" if res.stopped else "")]
    if res.error:
        lines.append(f"could not be read: {res.error}")
    for r in res.rows:
        lines.append(f"  {r['action']:<6} {r['commitment_id']} {r['field']}: {r['reason']}")
    lines.append(f"statement: {out}")
    return (1 if res.stopped else 0), lines
