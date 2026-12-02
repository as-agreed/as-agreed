"""What the person approved, kept by code (ASAG-316), and shown beside the record at confirm.

The plugin's UserPromptSubmit command keeps each prompt of the person, and its PostToolUse command on AskUserQuestion
keeps each question with the answer the person chose or typed, as one JSON line each in the project's
`.as-agreed/approved.jsonl` (the file is the person's own, 0600, and `.as-agreed/.gitignore` names it). Prompts are
always kept, a prompt after a confirm too (it is shown at the next confirm); answers are not kept once the record is
confirmed. Nothing is sent anywhere.

At confirm, `as-agreed show` and the confirm question cut each kept prompt into items (by line, sentence and
semicolon or comma) and list each item that carries a must cue (a number, a date, a limit or must word, in English or
Russian) beside the term whose `said` quotes it. A term whose words stand in a kept prompt or answer is not marked
"not in the order". A question card the person dismisses with typed words keeps those words as an answer. An item no term quotes, or whose number no quote holds, reads
"approved, not in the record", at the top. Code only shows: nothing here decides a call or holds one, and the check
never reads this file. Stdlib only.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys
import unicodedata
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Tuple

LEDGER = "approved.jsonl"
FOLDER = ".as-agreed"
MAX_TEXT = 20000  # characters kept of one prompt or answer
MAX_READ = 2_000_000  # bytes of the ledger read at confirm
SHOWN = 160  # characters of one item the confirm shows

_EN = (r"must|mustn't|shall|never|only|required?|exactly|every|each|within|before|until|till|deadline|limit|"
       r"maximum|minimum|max|min|at\s+most|at\s+least|no\s+more\s+than|no\s+less\s+than|no\s+later\s+than|"
       r"not\s+more\s+than|not\s+less\s+than|up\s+to|do\s+not|don't|cannot|can't|forbidden|not\s+exceed|"
       r"january|february|march|april|may|june|july|august|september|october|november|december|"
       r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec|"
       r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|today|tomorrow")
_RU = (r"должн\w*|обязательн\w*|нельзя|никогда|только|ровно|кажд\w*|максимум\w*|минимум\w*|лимит\w*|срок\w*|"
       r"запрещ\w*|до|не\s+более|не\s+больше|не\s+менее|не\s+меньше|не\s+позднее|не\s+позже|не\s+раньше|"
       r"не\s+превыша\w*|январ\w*|феврал\w*|март\w*|апрел\w*|ма[йя]|июн\w*|июл\w*|август\w*|сентябр\w*|"
       r"октябр\w*|ноябр\w*|декабр\w*|понедельник\w*|вторник\w*|сред[ауы]|четверг\w*|пятниц\w*|суббот\w*|"
       r"воскресень\w*|сегодня|завтра")
CUE = re.compile(rf"(?<![^\W_])(?:{_EN}|{_RU})(?![^\W_])", re.I)
NUMBER = re.compile(r"\d+(?:[.,:/-]\d+)*")
_CUT = re.compile(r"\n+|(?<=[.!?;])\s+|;\s*|,\s+")


class Item(NamedTuple):
    """One approved item: `text` as the person wrote it (spaces made one), `kind` prompt or answer, `question` for an
    answer, `time` when it was kept, `must` when it carries a must cue; `source` and `start` place it in its entry."""
    text: str
    kind: str
    question: str
    time: str
    must: bool
    source: str
    start: int


def _norm(text: Any) -> str:
    return " ".join(unicodedata.normalize("NFC", str(text)).split())


def has_cue(text: str) -> bool:
    """A number, a date, an amount, a limit word or a must or must-not word, in English or Russian."""
    return bool(NUMBER.search(text) or CUE.search(text))


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _append(project: str, rows: List[Dict[str, Any]]) -> bool:
    """Append `rows` to the project's ledger: the folder made 0700 when missing, the file 0600, never through a link."""
    if not rows:
        return False
    folder = os.path.join(os.path.abspath(project), FOLDER)
    if os.path.islink(folder):
        return False
    if not os.path.isdir(folder):
        os.makedirs(folder, mode=0o700, exist_ok=True)
    ignore = os.path.join(folder, ".gitignore")
    if not os.path.lexists(ignore):
        with open(ignore, "w", encoding="utf-8") as f:
            f.write(f"# the person's own words, kept on this machine (as-agreed)\n{LEDGER}\n")
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(os.path.join(folder, LEDGER), flags, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    return True


def keep_prompt(event: Dict[str, Any], project: str, now: Optional[str] = None) -> bool:
    """Keep the person's prompt; True when one was written."""
    text = event.get("prompt") if isinstance(event, dict) else None
    if not isinstance(text, str) or not text.strip():
        return False
    return _append(project, [{"time": now or _now(), "kind": "prompt", "text": text[:MAX_TEXT]}])


def _answers(event: Dict[str, Any]) -> Dict[str, str]:
    """AskUserQuestion's answers by question text: from the tool's response, else its input."""
    for where in (event.get("tool_response"), event.get("tool_input")):
        if isinstance(where, str):
            try:
                where = json.loads(where)
            except ValueError:
                continue
        got = where.get("answers") if isinstance(where, dict) else None
        if isinstance(got, dict) and got:
            out = {}
            for q, a in got.items():
                if isinstance(a, list):
                    a = ", ".join(str(x) for x in a)
                if isinstance(a, (str, int, float)) and str(a).strip():
                    out[str(q)] = str(a)
            return out
    return {}


def _dismissed(event: Dict[str, Any]) -> str:
    """The words the person typed when they dismissed the question card: a top-level `response`, in the tool's
    response or its input."""
    for where in (event.get("tool_response"), event.get("tool_input")):
        if isinstance(where, str):
            try:
                where = json.loads(where)
            except ValueError:
                continue
        got = where.get("response") if isinstance(where, dict) else None
        if isinstance(got, str) and got.strip():
            return got
    return ""


def keep_answers(event: Dict[str, Any], project: str, now: Optional[str] = None) -> int:
    """Keep each question the person answered, with its options and the answer; nothing once the record is
    confirmed. The count of answers written."""
    if not isinstance(event, dict) or event.get("tool_name") != "AskUserQuestion":
        return 0
    answers = _answers(event)
    typed = _dismissed(event)
    if not answers and not typed:
        return 0
    from .prompt import confirmed
    if confirmed(project):
        return 0
    asked = (event.get("tool_input") or {}).get("questions") if isinstance(event.get("tool_input"), dict) else None
    options: Dict[str, List[str]] = {}
    for q in asked if isinstance(asked, list) else []:
        if isinstance(q, dict) and isinstance(q.get("question"), str):
            options[q["question"]] = [str(o.get("label")) for o in q.get("options") or [] if isinstance(o, dict)]
    t = now or _now()
    rows = [{"time": t, "kind": "answer", "question": q[:MAX_TEXT], "options": options.get(q, []), "text": a[:MAX_TEXT]}
            for q, a in answers.items()]
    if typed and typed not in answers.values():
        q = " / ".join(options) or "the questions, dismissed"
        rows.append({"time": t, "kind": "answer", "question": q[:MAX_TEXT], "options": [], "dismissed": True,
                     "text": typed[:MAX_TEXT]})
    return len(rows) if _append(project, rows) else 0


def load(folder: str, project: Optional[str] = None) -> List[Dict[str, Any]]:
    """The kept entries from `folder`'s ledger and the project's, when that is another file; unreadable lines are
    skipped."""
    paths = [os.path.join(folder, LEDGER)]
    if project:
        other = os.path.join(os.path.abspath(project), FOLDER, LEDGER)
        if os.path.realpath(other) != os.path.realpath(paths[0]):
            paths.append(other)
    out: List[Dict[str, Any]] = []
    for p in paths:
        try:
            fd = os.open(p, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        except OSError:
            continue
        with os.fdopen(fd, "rb") as f:
            raw = f.read(MAX_READ)
        for line in raw.decode("utf-8", "replace").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and isinstance(row.get("text"), str):
                out.append(row)
    return out


def texts(folder: str, project: Optional[str] = None) -> List[str]:
    """Each kept prompt and answer whole: what the person approved besides the order, for capture.marks."""
    return [str(e["text"]) for e in load(folder, project)]


def items(entries: Iterable[Dict[str, Any]]) -> List[Item]:
    """Each entry cut into items: a prompt by line, sentence end, semicolon and comma; an answer whole."""
    out: List[Item] = []
    for e in entries:
        kind, t = str(e.get("kind") or "prompt"), str(e.get("time") or "")
        if kind == "answer":
            text, q = _norm(e["text"]), _norm(e.get("question") or "")
            if text:
                out.append(Item(text, kind, q, t, has_cue(text) or has_cue(q), text, 0))
            continue
        source = unicodedata.normalize("NFC", e["text"])
        pos = 0
        for m in list(_CUT.finditer(source)) + [None]:
            end = m.start() if m else len(source)
            piece = source[pos:end]
            lead = len(piece) - len(piece.lstrip())
            text = _norm(piece)
            if text:
                out.append(Item(text, kind, "", t, has_cue(text), source, pos + lead))
            if m:
                pos = m.end()
    return out


def _quotes(rec: Dict[str, Any]) -> List[Tuple[str, str, str]]:
    """Each `said` quote of the record: (commitment id, term path, the words)."""
    out = []
    for c in rec.get("commitments") or []:
        said = c.get("said") if isinstance(c, dict) else None
        if isinstance(said, dict):
            out += [(str(c.get("commitment_id") or "?"), str(p), w) for p, w in said.items()
                    if isinstance(w, str) and w.strip()]
    return out


def _spans(text: str, words: str) -> List[Tuple[int, int]]:
    """Where `words` stand in `text`, case and runs of spaces aside."""
    parts = [re.escape(w) for w in words.split()]
    if not parts:
        return []
    return [(m.start(), m.end()) for m in re.finditer(r"\s+".join(parts), text, re.I)]


def coverage(rec: Dict[str, Any], kept: List[Item]) -> Tuple[List[Item], List[Tuple[Item, str, str]]]:
    """The must items no term quotes, and each quoted must item with the first term that quotes it. An item is quoted
    when a term's `said` stands in it, or overlaps it, and every number of the item lies inside such a quote."""
    quotes = _quotes(rec)
    missing: List[Item] = []
    covered: List[Tuple[Item, str, str]] = []
    for it in kept:
        if not it.must:
            continue
        start = it.start
        end = len(it.source) if it.kind == "answer" else _end(it)
        hits: List[Tuple[int, int, str, str]] = []
        for unit, path, words in quotes:
            for a, b in _spans(it.source, words):
                if a < end and b > start:
                    hits.append((a, b, unit, path))
        numbers = [(m.start() + start, m.end() + start) for m in NUMBER.finditer(it.source[start:end])]
        held = all(any(a <= n0 and n1 <= b for a, b, _, _ in hits) for n0, n1 in numbers)
        if hits and held:
            covered.append((it, hits[0][2], hits[0][3]))
        else:
            missing.append(it)
    return missing, covered


def _end(it: Item) -> int:
    """The end of a prompt item in its source: its words, matched again from its start."""
    spans = [s for s in _spans(it.source[it.start:], it.text) if s[0] == 0]
    return it.start + (spans[0][1] if spans else len(it.text))


def _shown(it: Item, esc) -> str:
    text = it.text if len(it.text) <= SHOWN else it.text[:SHOWN] + "..."
    if it.kind == "answer":
        return f'"{esc(text)}" (your answer to "{esc(it.question[:SHOWN])}")'
    return f'"{esc(text)}" (your prompt{", " + esc(it.time) if it.time else ""})'


def lines(folder: str, rec: Dict[str, Any], esc, project: Optional[str] = None) -> Tuple[List[str], List[str]]:
    """The lines for the top (approved, not in the record) and for after the terms (approved and quoted); both empty
    when nothing was kept. `esc` writes record text safely for the terminal (capture._safe)."""
    kept = items(load(folder, project))
    if not kept:
        return [], []
    missing, covered = coverage(rec, kept)
    top: List[str] = []
    if missing:
        top = [f"Approved, not in the record ({len(missing)}): what you approved in this folder that no term quotes. "
               f"Add a term, or confirm without it:"]
        top += [f" - {_shown(it, esc)}: approved, not in the record" for it in missing]
    after: List[str] = []
    if covered:
        after = [f"Approved and quoted ({len(covered)}):"]
        after += [f" - {_shown(it, esc)} -> {esc(unit)} {esc(path)}" for it, unit, path in covered]
    return top, after


def project_dir() -> str:
    return os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


def main(stdin: str) -> int:
    """The plugin's PostToolUse command on AskUserQuestion: keep the answers; print nothing; always exit 0."""
    try:
        keep_answers(json.loads(stdin or "{}"), project_dir())
    except Exception:  # noqa: BLE001: keeping the person's words never stops a call
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.stdin.read()))
