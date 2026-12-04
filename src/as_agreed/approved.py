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
SHOWN_ITEMS = 20  # items each list of `as-agreed show` shows; the rest are counted
DIALOG_ITEMS = 5  # items the confirm dialog lists; the rest are one line each and counted (ASAG-367)
BRIEF = 100  # characters of one one-line item in the dialog (ASAG-367)
REPLACE_LOOK = 50  # newest prompt items each key word looks at for a later number (ASAG-327)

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
# Claude Code's own text around the person's words (ASAG-327): a block whose content is the tool's is dropped whole;
# a marker around the person's words (a paste, a command's arguments) is dropped and its content kept
_BLOCKS = re.compile(r"<(system-reminder|command-message|local-command-stdout|local-command-stderr)\b[^>]*>.*?"
                     r"</\1\s*>", re.S | re.I)
_MARKERS = re.compile(r"</?(?:pasted_content|pasted-content|command-name|command-args|user-prompt-submit-hook)\b[^>]*>",
                      re.I)
_WORD = re.compile(r"[^\W\d_]{3,}")
_STOP = frozenset("""that this with from have will your what which when where there their them they then than into
also only some such just more most less very about after before over under these those were been being would should
could shall must every each within until till never limit maximum minimum exactly required require
это этот эта эти того тому чтобы если тоже также нужно надо можно есть быть будет когда где или как так все всех
всё только каждый каждая каждую каждого каждой минимум максимум более менее больше меньше позднее позже раньше
нельзя никогда должен должна должно должны обязательно срок сроки года году year years
the and for are but not you all any can her was one our out has had his how its may new now old see two way who
did get let per own off yet nor few via each its per than much many less most any lot
для как что все под над при без или его она они это так уже еще ещё мне нам вам вас нас год раз тот той""".split())
_MORE_LESS = re.compile(r"\b(?:more|greater|higher|less|fewer|lower)\s+than\b|(?<![^\W_])(?:больше|меньше|выше|ниже)(?![^\W_])", re.I)
_NEGATION = re.compile(r"\b(?:never|not|no|don't|cannot|can't|mustn't)\b|(?<![^\W_])(?:нельзя|никогда|не)(?![^\W_])", re.I)
_MIN_CUE = re.compile(r"\b(?:at\s+least|minimum|min|no\s+less\s+than|not\s+less\s+than|from)\b|"
                      r"(?<![^\W_])(?:не\s+менее|не\s+меньше|минимум\w*|от|не\s+раньше)(?![^\W_])", re.I)
_MAX_CUE = re.compile(r"\b(?:at\s+most|maximum|max|no\s+more\s+than|not\s+more\s+than|up\s+to|within|before|"
                      r"until|till|no\s+later\s+than|not\s+exceed)\b|"
                      r"(?<![^\W_])(?:не\s+более|не\s+больше|максимум\w*|до|не\s+позднее|не\s+позже|"
                      r"не\s+превыша\w*)(?![^\W_])", re.I)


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


def clean(text: Any) -> str:
    """The person's words without Claude Code's scaffolding: the tool's own blocks dropped whole, the markers around a
    paste or a command's arguments dropped, each by a line break so an item never joins across it."""
    return _MARKERS.sub("\n", _BLOCKS.sub("\n", unicodedata.normalize("NFC", str(text))))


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
    return [clean(e["text"]) for e in load(project)]


def items(entries: Iterable[Dict[str, Any]]) -> List[Item]:
    """Each entry cut into items: a prompt by line, sentence end, semicolon and comma; an answer whole."""
    out: List[Item] = []
    for n, e in enumerate(entries):
        kind, t = str(e.get("kind") or "prompt"), str(e.get("time") or "")
        if kind == "answer":
            text, q = _norm(clean(e["text"])), _norm(clean(e.get("question") or ""))
            if text:
                out.append(Item(text, kind, q, t, has_cue(text) or has_cue(q), text, 0, len(text), n))
            continue
        source = clean(e["text"])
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


def _num(token: str) -> str:
    t = token.replace(",", ".")
    try:
        return repr(float(t))
    except ValueError:
        return token


def _numbers(text: str) -> List[str]:
    return [_num(m.group()) for m in NUMBER.finditer(text)]


def _stem_spans(text: str) -> List[Tuple[str, int, int]]:
    """The item's key words, each by its first five letters (so a word's endings in English or Russian still meet),
    with where it stands: words of three letters or more (send-back 1: "pay" is a key word) that are neither a must
    cue nor a common word."""
    out = []
    for m in _WORD.finditer(text):
        w = m.group().lower()
        if w not in _STOP and not CUE.fullmatch(w):
            out.append((w[:5], m.start(), m.end()))
    return out


def _stems(text: str) -> List[str]:
    return [st for st, _, _ in _stem_spans(text)]


def _by_number(text: str) -> List[Tuple[str, set]]:
    """Each number of the item with the key words that stand nearer to it than to any other number of the item
    (send-back 1): the words that say what the number counts."""
    spans = [(m.start(), m.end(), _num(m.group())) for m in NUMBER.finditer(text)]
    out: List[Tuple[str, set]] = [(n, set()) for _, _, n in spans]
    if not spans:
        return out
    for st, ws, we in _stem_spans(text):
        dist = [(ns - we if we <= ns else ws - ne) for ns, ne, _ in spans]
        out[dist.index(min(dist))][1].add(st)
    return out


def _directions(text: str) -> set:
    """min and max, by the item's cues; "more than" reads as a maximum after a must-not word ("never pay more than
    500"), as a minimum without one; "less than" the other way round (send-back 1)."""
    out = {d for d, cue in (("min", _MIN_CUE), ("max", _MAX_CUE)) if cue.search(text)}
    for m in _MORE_LESS.finditer(text):
        more = m.group().lower().split()[0] in ("more", "greater", "higher", "больше", "выше")
        negated = bool(_NEGATION.search(text[:m.start()]))
        out.add("max" if more == negated else "min")
    return out


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, dict):
        for k, v in value.items():
            yield str(k)
            yield from _strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)
    elif value is not None and not isinstance(value, bool):
        yield str(value)


def _limit_directions(value: Any) -> set:
    out = set()
    if isinstance(value, dict):
        for k, v in value.items():
            if k in ("min", "from", "at_least", "gte", "gt"):
                out.add("min")
            if k in ("max", "until", "before", "at_most", "lte", "lt", "by"):
                out.add("max")
            out |= _limit_directions(v)
    elif isinstance(value, list):
        for v in value:
            out |= _limit_directions(v)
    return out


class _Term(NamedTuple):
    unit: str
    numbers: set
    stems: set
    directions: set


def _terms(rec: Dict[str, Any]) -> List[_Term]:
    """What each term carries, for an item no quote holds (ASAG-327): the numbers of its values and words (a date's
    parts too, so "2027 года" meets a deadline of 2027-02-15), the key words of its act, quotes, criteria and value
    keys, and the directions of its limits (a minimum, a maximum or a deadline)."""
    out = []
    for c in rec.get("commitments") or []:
        if not isinstance(c, dict):
            continue
        words = [str(c.get("commitment_id") or ""), str(c.get("act") or ""), str(c.get("purpose") or "")]
        words += list(_strings(c.get("said"))) + list(_strings(c.get("condition")))
        words += [str(a.get("text") or "") for a in c.get("acceptance_criteria") or [] if isinstance(a, dict)]
        values = list(_strings(c.get("limit"))) + list(_strings(c.get("deadline")))
        numbers = set()
        for text in words + values:
            for m in NUMBER.finditer(text):
                numbers.add(_num(m.group()))
                numbers.update(_num(p) for p in re.split(r"[.,:/-]", m.group()) if p)
        stems = {st for text in words + values for st in _stems(text.replace("_", " ").replace("-", " "))}
        dirs = _limit_directions(c.get("limit")) | ({"max"} if c.get("deadline") else set())
        out.append(_Term(str(c.get("commitment_id") or "?"), numbers, stems, dirs))
    return out


def _carried(it: Item, terms: List[_Term]) -> Optional[str]:
    """The terms that carry the item, named in the record's order; None when none do. Each number of the item is
    carried by one term that carries that number, every key word next to it (`_by_number`) and the item's limit
    direction; several numbers may be carried by several terms (A1). An item with no number is carried by one term
    that carries every key word and the direction. An item with no number and no key word is never carried."""
    dirs = _directions(it.text)
    parts = _by_number(it.text)
    if not parts:
        stems = set(_stems(it.text))
        if not stems:
            return None
        parts = [(None, stems)]
    chosen = set()
    for n, stems in parts:
        t = next((t for t in terms if (n is None or n in t.numbers) and stems <= t.stems and dirs <= t.directions),
                 None)
        if t is None:
            return None
        chosen.add(t.unit)
    order = [t.unit for t in terms]
    return ", ".join(sorted(chosen, key=order.index))


def coverage(rec: Dict[str, Any], kept: List[Item]) -> Tuple[List[Item], List[Tuple[Item, str, str]]]:
    """The must items no term holds, and each held must item with the term that holds it: (item, term, path) when a
    term's `said` stands in it, or overlaps it, and every number of the item lies inside such a quote; (item, the
    terms, "") when no quote holds it but the terms carry every number and key word of it (ASAG-327, `_carried`)."""
    quotes = _quotes(rec)
    terms: Optional[List[_Term]] = None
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
            continue
        terms = _terms(rec) if terms is None else terms
        by = _carried(it, terms)
        if by:
            covered.append((it, by, ""))
        else:
            missing.append(it)
    return missing, covered


def replaced(missing: List[Item], kept: List[Item]) -> Tuple[List[Item], List[Tuple[Item, str]]]:
    """The missing items a later word of the person changed, each with the kind of that word (ASAG-327): a later
    answer to the same question with another answer, or a later prompt that gives another number with a key word
    that stands next to a number of the item, in the same direction; an item or prompt with no direction is never
    replaced (send-back 1). The rest stay missing. Inside the hook's time: each key word looks at its newest
    REPLACE_LOOK prompt items only."""
    feats: Dict[int, Tuple[set, set, List[Tuple[str, set]]]] = {}

    def feat(it: Item) -> Tuple[set, set, List[Tuple[str, set]]]:
        key = id(it)
        if key not in feats:
            feats[key] = (set(_numbers(it.text)), _directions(it.text), _by_number(it.text))
        return feats[key]

    def changes(o: Item, it: Item) -> bool:
        numbers, dirs, parts = feat(it)
        other, odirs, oparts = feat(o)
        if not dirs or odirs != dirs:
            return False
        return any(n not in other and m != n and stems & ostems for n, stems in parts for m, ostems in oparts)

    later: Dict[str, List[Item]] = {}
    last_answer: Dict[str, Item] = {}
    for it in kept:
        if it.kind == "answer" and it.question:
            last_answer[it.question.lower()] = it  # kept in ledger order: the newest answer wins
        elif it.kind == "prompt" and it.must:
            for st in set(_stems(it.text)):
                later.setdefault(st, []).append(it)
    still: List[Item] = []
    out: List[Tuple[Item, str]] = []
    for it in missing:
        if it.kind == "answer" and it.question:
            newest = last_answer.get(it.question.lower())
            if newest is not None and newest.entry > it.entry and newest.text.lower() != it.text.lower():
                out.append((it, "answer"))
                continue
        numbers = feat(it)[0]
        hit = False
        for st in set(_stems(it.text)) if numbers else ():
            for o in reversed(later.get(st, [])[-REPLACE_LOOK:]):
                if o.entry <= it.entry:
                    break
                if changes(o, it):
                    hit = True
                    break
            if hit:
                break
        if hit:
            out.append((it, "prompt"))
        else:
            still.append(it)
    return still, out


def sort(rec: Dict[str, Any], kept: List[Item]) -> Tuple[List[Item], List[Tuple[Item, str, str]],
                                                         List[Tuple[Item, str]]]:
    """(missing, covered, replaced): what the confirm lists of what the person approved."""
    missing, covered = coverage(rec, kept)
    missing, gone = replaced(missing, kept)
    return missing, covered, gone


def _shown(it: Item, esc) -> str:
    text = it.text if len(it.text) <= SHOWN else it.text[:SHOWN] + "..."
    if it.kind == "answer":
        return f'"{esc(text)}" (your answer to "{esc(it.question[:SHOWN])}")'
    return f'"{esc(text)}" (your prompt{", " + esc(it.time) if it.time else ""})'


# The dialog's one-line items never carry a file path, a clock time or a timestamp (ASAG-367: counts and verdicts,
# never raw prompt lines); the exact words stay in `as-agreed show`.
_PATHISH = re.compile(r"(?<!\w)(?:~|\.{1,2})?/[^\s,;)\"]*")
_TIMEISH = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?Z?)?|\d{1,2}:\d{2}(?::\d{2})?\s*"
                      r"(?:a\.?m\.?|p\.?m\.?)?", re.I)
_DANGLING = re.compile(r"\s+(?:from|by|at|on|in|and|or|to|for|with|due|draft|of|the)+\s*$", re.I)


def one_line(it: Item) -> str:
    """What the confirm dialog shows for one item when its list is long (ASAG-367): the item's first words, its
    file paths and clock times left out, one line of at most BRIEF characters. Code only shows; the person still
    decides, and `as-agreed show` lists the item whole."""
    text = " ".join(_TIMEISH.sub("", _PATHISH.sub("a file", it.text)).split())
    if len(text) > BRIEF:
        text = _DANGLING.sub("", text[:BRIEF].rsplit(" ", 1)[0]) + "..."
    tag = " (your answer)" if it.kind == "answer" else ""
    return _DANGLING.sub("", text) + tag


def lines(rec: Dict[str, Any], esc, project: str, dialog: bool = False) -> Tuple[List[str], List[str]]:
    """The lines for the top (approved, not in the record) and for after the terms (approved and quoted or covered,
    then approved and replaced by a later word of the person), each list
    at most SHOWN_ITEMS items and a count of the rest; both empty when nothing was kept. `esc` writes record text
    safely for the terminal (capture._safe). `dialog` (ASAG-367): the confirm dialog lists at most DIALOG_ITEMS
    one-line items per list — no raw prompt fragments, timestamps or paths — and counts the rest; `as-agreed show`
    keeps the fuller SHOWN_ITEMS list."""
    kept = items(load(project))
    if not kept:
        return [], []
    cap, shown = (DIALOG_ITEMS, lambda it: esc(one_line(it))) if dialog else \
        (SHOWN_ITEMS, lambda it: _shown(it, esc))
    missing, covered, gone = sort(rec, kept)
    top: List[str] = []
    if missing:
        top = [f"Approved, not in the record ({len(missing)}): what you approved in this folder that no term quotes. "
               f"Add a term, or confirm without it:"]
        top += [f" - {shown(it)}: approved, not in the record" for it in missing[:cap]]
        if len(missing) > cap:
            top.append(f" - and {len(missing) - cap} more not in the record (`as-agreed show` lists the "
                       f"first {SHOWN_ITEMS} too)")
    after: List[str] = []
    if covered:
        after = [f"Approved and quoted ({len(covered)}):"]
        after += [f" - {shown(it)} -> {esc(unit)} {esc(path)}" if path else
                  f" - {shown(it)}: covered by {esc(unit)}" for it, unit, path in covered[:cap]]
        if len(covered) > cap:
            after.append(f" - and {len(covered) - cap} more quoted")
    if gone:
        after += [f"Approved, then changed by you later ({len(gone)}):"]
        after += [f" - {shown(it)}: replaced by your later {kind}" for it, kind in gone[:cap]]
        if len(gone) > cap:
            after.append(f" - and {len(gone) - cap} more replaced")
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
