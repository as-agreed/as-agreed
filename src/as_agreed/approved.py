"""What the person approved, kept by code (ASAG-316), and shown beside the record at confirm.

The plugin's UserPromptSubmit command keeps each prompt of the person, and its PostToolUse command on AskUserQuestion
keeps each question with the answer the person chose or typed, as one JSON line each in the project's ledger. The
ledger is outside the project, in the person's own `~/.as-agreed/approved/` (folder 0700, file 0600, never written
through a link), named by a hash of the project's path (`ledger_path`), so no copy of the project carries it. Prompts
are always kept, a prompt after a confirm too (it is shown at the next confirm); answers are not kept once the record
is confirmed; a confirm empties the ledger it showed. Nothing is sent anywhere.

At confirm, `as-agreed show` and the confirm question cut each kept prompt into items (by line, sentence and
semicolon or comma) and list each item that carries a must cue (a number, a date, a limit or must word, in English or
Russian) beside the term whose `said` quotes it. A term whose words stand in a kept prompt or answer is not marked
"not in the order". A question card the person dismisses with typed words keeps those words as an answer. An item
no term quotes, or whose number no quote holds, reads "approved, not in the record", at the top. The confirm is built
inside the hook's time: only the ledger's newest MAX_READ bytes are read, each quote is found once per entry, and each
list shows at most SHOWN_ITEMS items and a count of the rest. Code only shows: nothing here decides a call or holds one, and the check
never reads this file. Stdlib only.
"""
from __future__ import annotations

import bisect
import datetime
import hashlib
import json
import os
import re
import stat
import sys
import unicodedata
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Tuple

HOME_FOLDER = ".as-agreed"  # in the person's home folder, never in the project
MAX_TEXT = 20000  # characters kept of one prompt or answer
MAX_READ = 256 * 1024  # bytes of the ledger read at confirm: its newest part
SHOWN = 160  # characters of one item the confirm shows
SHOWN_ITEMS = 20  # items each list of the confirm shows; the rest are counted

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
    answer, `time` when it was kept, `must` when it carries a must cue; `source`, `start` and `end` place it in its
    entry, `entry` the entry's place in the ledger."""
    text: str
    kind: str
    question: str
    time: str
    must: bool
    source: str
    start: int
    end: int
    entry: int


def _norm(text: Any) -> str:
    return " ".join(unicodedata.normalize("NFC", str(text)).split())


def has_cue(text: str) -> bool:
    """A number, a date, an amount, a limit word or a must or must-not word, in English or Russian."""
    return bool(NUMBER.search(text) or CUE.search(text))


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ledger_path(project: str) -> str:
    """The project's ledger, outside the project (security review of 714446a, finding 2): in the person's own
    `~/.as-agreed/approved/`, named by the first 16 hex of the SHA-256 of the project's real path, as Claude Code keys
    its transcripts. A copy of the project (an image, a zip, a synced folder) never carries it."""
    key = hashlib.sha256(os.path.realpath(project).encode("utf-8", "surrogateescape")).hexdigest()[:16]
    return os.path.join(os.path.expanduser("~"), HOME_FOLDER, "approved", key + ".jsonl")


def _open(path: str, flags: int) -> int:
    """The ledger opened never through a link, and made 0600."""
    fd = os.open(path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0), 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("not a regular file")
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
    except OSError:
        os.close(fd)
        raise
    return fd


def _append(project: str, rows: List[Dict[str, Any]]) -> bool:
    """Append `rows` to the project's ledger: its folders made 0700 when missing, the file 0600, never through a
    link; False when it cannot be written."""
    if not rows:
        return False
    path = ledger_path(project)
    folder = os.path.dirname(path)
    try:
        os.makedirs(folder, mode=0o700, exist_ok=True)
        if os.path.islink(folder) or os.path.islink(os.path.dirname(folder)):
            return False
        fd = _open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT)
    except OSError:
        return False
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    return True


def clear(project: str) -> None:
    """Empty the project's ledger: the person's confirm showed it (`as-agreed confirm`, or Allow on the hook's
    question). Words kept after it show at the next confirm."""
    try:
        os.close(_open(ledger_path(project), os.O_WRONLY | os.O_TRUNC))
    except OSError:
        pass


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


def load(project: str) -> List[Dict[str, Any]]:
    """The kept entries of the project's ledger, from its newest MAX_READ bytes only (the confirm is built inside the
    hook's time); unreadable lines are skipped."""
    try:
        fd = os.open(ledger_path(project), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        return []
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode):
            return []
        cut = st.st_size > MAX_READ
        if cut:
            f.seek(st.st_size - MAX_READ)
        raw = f.read(MAX_READ)
    if cut:
        raw = raw[raw.find(b"\n") + 1:] if b"\n" in raw else b""  # the first line read is a part of one
    out: List[Dict[str, Any]] = []
    for line in raw.decode("utf-8", "replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and isinstance(row.get("text"), str):
            out.append(row)
    return out


def texts(project: str) -> List[str]:
    """Each kept prompt and answer whole: what the person approved besides the order, for capture.marks."""
    return [str(e["text"]) for e in load(project)]


def items(entries: Iterable[Dict[str, Any]]) -> List[Item]:
    """Each entry cut into items: a prompt by line, sentence end, semicolon and comma; an answer whole."""
    out: List[Item] = []
    for n, e in enumerate(entries):
        kind, t = str(e.get("kind") or "prompt"), str(e.get("time") or "")
        if kind == "answer":
            text, q = _norm(e["text"]), _norm(e.get("question") or "")
            if text:
                out.append(Item(text, kind, q, t, has_cue(text) or has_cue(q), text, 0, len(text), n))
            continue
        source = unicodedata.normalize("NFC", e["text"])
        pos = 0
        for m in list(_CUT.finditer(source)) + [None]:
            end = m.start() if m else len(source)
            piece = source[pos:end]
            text = _norm(piece)
            if text:
                lead = len(piece) - len(piece.lstrip())
                out.append(Item(text, kind, "", t, has_cue(text), source, pos + lead, pos + len(piece.rstrip()), n))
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
    found: Dict[int, Tuple[List[int], List[Tuple[int, int, str, str]], int]] = {}
    for it in kept:
        if not it.must:
            continue
        if it.entry not in found:  # each quote is looked for once per entry, not once per item (finding 1)
            hits = sorted((a, b, unit, path) for unit, path, words in quotes for a, b in _spans(it.source, words))
            found[it.entry] = ([h[0] for h in hits], hits, max((h[1] - h[0] for h in hits), default=0))
        starts, hits, longest = found[it.entry]
        start, end = it.start, it.end
        near = [h for h in hits[bisect.bisect_left(starts, start - longest):bisect.bisect_left(starts, end)]
                if h[0] < end and h[1] > start]
        numbers = [(m.start() + start, m.end() + start) for m in NUMBER.finditer(it.source[start:end])]
        held = all(any(a <= n0 and n1 <= b for a, b, _, _ in near) for n0, n1 in numbers)
        if near and held:
            covered.append((it, near[0][2], near[0][3]))
        else:
            missing.append(it)
    return missing, covered


def _shown(it: Item, esc) -> str:
    text = it.text if len(it.text) <= SHOWN else it.text[:SHOWN] + "..."
    if it.kind == "answer":
        return f'"{esc(text)}" (your answer to "{esc(it.question[:SHOWN])}")'
    return f'"{esc(text)}" (your prompt{", " + esc(it.time) if it.time else ""})'


def lines(rec: Dict[str, Any], esc, project: str) -> Tuple[List[str], List[str]]:
    """The lines for the top (approved, not in the record) and for after the terms (approved and quoted), each list
    at most SHOWN_ITEMS items and a count of the rest; both empty when nothing was kept. `esc` writes record text
    safely for the terminal (capture._safe)."""
    kept = items(load(project))
    if not kept:
        return [], []
    missing, covered = coverage(rec, kept)
    top: List[str] = []
    if missing:
        top = [f"Approved, not in the record ({len(missing)}): what you approved in this folder that no term quotes. "
               f"Add a term, or confirm without it:"]
        top += [f" - {_shown(it, esc)}: approved, not in the record" for it in missing[:SHOWN_ITEMS]]
        if len(missing) > SHOWN_ITEMS:
            top.append(f" - and {len(missing) - SHOWN_ITEMS} more not in the record (`as-agreed show` lists the "
                       f"first {SHOWN_ITEMS} too)")
    after: List[str] = []
    if covered:
        after = [f"Approved and quoted ({len(covered)}):"]
        after += [f" - {_shown(it, esc)} -> {esc(unit)} {esc(path)}" for it, unit, path in covered[:SHOWN_ITEMS]]
        if len(covered) > SHOWN_ITEMS:
            after.append(f" - and {len(covered) - SHOWN_ITEMS} more quoted")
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
