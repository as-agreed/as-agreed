"""Capture in one step (0.1.3): the person's words for each term, `as-agreed show`, and `as-agreed confirm`.

A commitment in `record.json` may carry `said`: for each term, by its path (`act`, `obligee`, `limit.amount`,
`deadline`, `acceptance_criteria.<id>`, ...), the person's words for it, copied exactly from the record's `order`:

    "said": {"act": "Pay the October invoice", "limit.amount": "up to 18,400 dollars"}

The check never reads `said`; the hook drops it before the record goes to the engine (`engine_view`).

`as-agreed show [folder]` prints each term with its value and its words, and marks, before anyone confirms:
- a quote that is not in the order ("not in the order");
- a value that does not match its words: a number, a date, a currency or a name token the words do not give
  ("does not match its words");
- a number or a date with no words for it ("no words").
A name with no words (an obligor the person did not say) is shown as "(no words)" and not marked.

`as-agreed confirm [folder]` is the person's one step. It shows the same lines on the terminal, reads the name from
`/dev/tty`, never from stdin, and writes into `record.json`: `confirmed_by`, `confirmed_at`, `confirmed_sha256` (the
record without the two hash fields, so the name and the time are covered) and `binding_sha256` (the binding), each
hash over the file's JSON with sorted keys. Everything `show` and `confirm` print from the record or the binding goes
through `_safe`: a control, format or private character is printed as its `\\uXXXX` escape, never sent to the terminal,
and the term that holds one gets the mark "hidden characters". `show` also prints the binding, step by step, and
marks a binding with no step or with a step that serves an id the record does not hold.
With no terminal, an empty name, or a file that changed while the person read it, it writes nothing.

After a confirm, the hook (`hook.py`) stops every call while either file no longer matches its hash, and stops an
agent's call whose text runs confirm (read as the shell reads its words). What it does not stop: a program that writes
the record again with fresh hashes, or with none (it then reads as a record confirmed by hand, as in 0.1.0 to 0.1.2),
or that runs confirm in a form its text does not show, or on a terminal it opens itself. Stdlib only; nothing here
opens a network connection.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shlex
import tempfile
import unicodedata
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

from . import headless, secure
from . import version as version_mod  # ASAG-368: the confirm question's version line and the update hint
from .version import terminal_command
from .quantity import figures

CONFIRM_FIELDS = ("confirmed_by", "confirmed_at", "confirmed_sha256", "binding_sha256")
HASH_FIELDS = ("confirmed_sha256", "binding_sha256")
CONFIRMED_COPY = "confirmed-copy.json"  # what the last confirm wrote, for the marks of a re-confirm (ASAG-318)
CAPTURE_KEYS = ("said", "due")  # read by capture and secure.py, never by the engine
TTY = "/dev/tty"
NOT_IN_ORDER, MISMATCH, NO_WORDS = "not in the order", "does not match its words", "no words"
HIDDEN, BINDING = "hidden characters", "binding"
KINDS = (NOT_IN_ORDER, MISMATCH, NO_WORDS, HIDDEN, BINDING)  # every kind of mark; SKILL.md names each
# printed as an escape, never sent to a terminal: controls, format (bidi) and private characters, line separators
HIDDEN_CATEGORIES = ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")
_UNSET: Any = object()

MONTHS = {m: i for i, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"), 1)}
MONTHS.update({m[:3]: i for m, i in list(MONTHS.items())})
MONTHS["sept"] = 9
_MON = "|".join(sorted(MONTHS, key=len, reverse=True))
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})")
_DMY = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MON})\b\.?(?:,?\s+(\d{{4}}))?", re.I)
_MDY = re.compile(rf"\b({_MON})\b\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?", re.I)
CURRENCIES = {"USD": ("$", "usd", "dollar", "dollars"), "EUR": ("€", "eur", "euro", "euros"),
              "GBP": ("£", "gbp", "pound", "pounds", "sterling"), "JPY": ("¥", "jpy", "yen"),
              "CHF": ("chf", "franc", "francs"), "RUB": ("₽", "rub", "ruble", "rubles", "rouble", "roubles")}
NAME_FIELDS = ("obligor", "obligee")
TEXT_FIELDS = ("act", "condition")


class Mark(NamedTuple):
    unit: str
    path: str
    kind: str
    text: str


def engine_view(commitment: Any) -> Any:
    """A commitment as the engine reads it: without the keys only capture reads."""
    return {k: v for k, v in commitment.items() if k not in CAPTURE_KEYS} if isinstance(commitment, dict) else commitment


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def record_sha256(rec: Dict[str, Any]) -> str:
    """The record without its two hash fields: `confirmed_by` and `confirmed_at` are covered."""
    return canonical_sha256({k: v for k, v in rec.items() if k not in HASH_FIELDS})


def binding_sha256(binding: Any) -> str:
    return canonical_sha256(binding)


def _load(folder: str, name: str) -> Any:
    with open(os.path.join(folder, name), encoding="utf-8") as f:
        return json.load(f)


def stale(folder: str, rec: Any) -> Optional[str]:
    """After a confirm that wrote hashes: the file that no longer matches its hash ("record.json", "binding.json" or
    both), or None. A record with neither hash (confirmed by hand, 0.1.0 to 0.1.2) is never stale."""
    if not isinstance(rec, dict) or not (rec.get("confirmed_sha256") or rec.get("binding_sha256")):
        return None
    changed = [] if rec.get("confirmed_sha256") == record_sha256(rec) else ["record.json"]
    try:
        if rec.get("binding_sha256") != binding_sha256(_load(folder, "binding.json")):
            changed.append("binding.json")
    except (OSError, ValueError):
        changed.append("binding.json")
    return " and ".join(changed) or None


# The agent's own call that runs confirm, by the command's text: `as-agreed confirm`, `python3 -m as_agreed confirm`,
# a path to either, or code that loads the confirm. shortcut: the text only; a command built at run time (a variable,
# an encoded string) is not seen; that residual is named in the module's docstring and the README's limits.
_RUNS_CONFIRM = re.compile(r"(?:^|[^\w.-])(?:as-agreed|as_agreed(?:\.__main__)?)(?:\s+-\S+)*\s+confirm\b"
                           r"|(?:as-agreed|as_agreed)['\"]\s*,\s*['\"]confirm\b"  # a list of words, as pty.spawn takes
                           r"|as_agreed\.capture|from\s+as_agreed\s+import\s+capture")


_SEPARATORS = {";", "&&", "||", "|", "&", "\n", ";;", "|&"}


def _words(command: str) -> List[List[str]]:
    """The command's words as the shell reads them (quotes and backslashes removed), one list per simple command."""
    lex = shlex.shlex(command, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    out: List[List[str]] = [[]]
    for w in lex:
        if w in _SEPARATORS or (w and set(w) <= set(";&|")):
            out.append([])
        else:
            out[-1].append(w)
    return out


def runs_confirm(tool_input: Any) -> bool:
    """A call whose text runs confirm: the plain forms, and the same read as the shell reads its words. A command built
    at run time, or a program that runs confirm itself, is not seen (residual R3)."""
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str):
        return False
    if _RUNS_CONFIRM.search(command):
        return True
    try:
        segments = _words(command)
    except ValueError:  # unbalanced quotes: the shell would not run it as written; read it as plain words
        segments = [command.split()]
    for ws in segments:
        for i, w in enumerate(ws):
            base = os.path.basename(w)
            module = w[2:] if w.startswith("-m") and len(w) > 2 else (ws[i + 1] if w == "-m" and i + 1 < len(ws) else "")
            if "as_agreed.capture" in w or ((base == "as-agreed" or module in ("as_agreed", "as_agreed.__main__"))
                                            and "confirm" in ws[i + 1:]):
                return True
    return False


_RUNS_SHOW = re.compile(r"(?:^|[^\w.-])(?:as-agreed|as_agreed(?:\.__main__)?)(?:\s+-\S+)*\s+show\b")


def runs_show(tool_input: Any) -> bool:
    """A call whose text runs `as-agreed show`: in 0.3.2, while the record is not confirmed, the hook asks the person
    to confirm what it prints (hook.py). A show the text does not reveal is not seen; it then shows without asking."""
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    return isinstance(command, str) and bool(_RUNS_SHOW.search(command))


_SHOW_ALONE = re.compile(r"[ \t]*(?:cd[ \t]+(?:'[^'\n]*'|\"[^\"\n$`\\]*\"|[^\s;&|<>`$()]+)[ \t]*&&[ \t]*)?"
                         # the one env form the guide teaches: PYTHONPATH once, no quotes games, no other NAME=
                         # (Security round 1, finding 1: a general NAME=value prefix let `X=' as-agreed show '
                         # ./pay out.json` read as a show alone, and the person's Yes confirmed the record
                         # while the shell ran ./pay)
                         r"(?:PYTHONPATH=(?:'[^'\n]*'|\"[^\"\n$`\\]*\"|[^\s;&|<>`$()'\"\\]+)[ \t]+)?"
                         r"(?:[\w./-]*python3?(?:\.\d+)?[ \t]+-m[ \t]+as_agreed(?:\.__main__)?|[\w./-]*as-agreed)"
                         r"(?:[ \t]+-[\w-]+)*[ \t]+show(?:[ \t]+(?:'[^'\n]*'|\"[^\"\n$`\\]*\"|[^\s;&|<>`$()]+))*[ \t]*\n?")


def shows_alone(tool_input: Any) -> bool:
    """A call that runs `as-agreed show` and nothing else (a `cd <folder> &&` before it aside), ASAG-327: no other
    command in the same call can change the record or the binding after the person is asked about them."""
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    return isinstance(command, str) and bool(_SHOW_ALONE.fullmatch(command))


def files_sha256(folder: str) -> str:
    """One hash over the bytes of record.json and binding.json as they are now: what the person was shown."""
    return hashlib.sha256(_read_bytes(folder, "record.json") + b"\x00" + _read_bytes(folder, "binding.json")).hexdigest()


# --- the person's words and the marks

def _norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", str(text)).split())


def _is_hidden(ch: str) -> bool:
    return ch not in " \t\n\r" and unicodedata.category(ch) in HIDDEN_CATEGORIES


def _hidden(text: Any) -> bool:
    return any(_is_hidden(ch) for ch in str(text))


def _safe(text: Any) -> str:
    """Record text as `show` and `confirm` print it: ordinary whitespace runs made one space, and every control,
    format or private character written as its escape, so nothing in the record reaches the terminal as a command."""
    s = re.sub(r"[ \t\n\r]+", " ", str(text))
    return "".join((f"\\u{ord(ch):04x}" if ord(ch) < 0x10000 else f"\\U{ord(ch):08x}") if _is_hidden(ch) else ch
                   for ch in s)


def _strings(value: Any) -> List[str]:
    """Every text inside a JSON value, keys included."""
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in [str(k)] + _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return [value] if isinstance(value, str) else []


def _tokens(text: str) -> Set[str]:
    return {t.casefold() for t in re.findall(r"[^\W_]+", str(text))}


def _numbers(text: str) -> List[float]:
    return [float(f) for f in figures(str(text)) if isinstance(f, (int, float)) and not isinstance(f, bool)]


def _dates(text: str) -> List[Tuple[Optional[int], int, int]]:
    out = [(int(y), int(m), int(d)) for y, m, d in _ISO.findall(text)]
    out += [(int(y) if y else None, MONTHS[mo.lower()], int(d)) for d, mo, y in _DMY.findall(text)]
    out += [(int(y) if y else None, MONTHS[mo.lower()], int(d)) for mo, d, y in _MDY.findall(text)]
    return out


def _currencies(text: str) -> Set[str]:
    toks = _tokens(text)
    return {code for code, names in CURRENCIES.items() if any(n in text if not n.isalpha() else n in toks for n in names)}


def terms(c: Dict[str, Any]) -> List[Tuple[str, Any]]:
    """Each term of a commitment by its path, with its value."""
    out = [(p, c.get(p)) for p in ("act", "obligor", "obligee", "modality")]
    cond = c.get("condition")
    if isinstance(cond, dict):
        out += [(f"condition.{k}", v) for k, v in cond.items()]
    elif cond:
        out.append(("condition", cond))
    out += [(f"limit.{k}", v) for k, v in (c.get("limit") or {}).items()]
    if c.get("deadline"):
        out.append(("deadline", c["deadline"]))
    for a in c.get("acceptance_criteria") or []:
        if isinstance(a, dict):
            out.append((f"acceptance_criteria.{a.get('criterion_id') or '?'}", a))
    return out


def _value_parts(path: str, value: Any) -> Tuple[List[float], List[Tuple[int, int, int]], Optional[str], Set[str]]:
    """What a value states that its words must give: numbers, dates, a currency, name tokens."""
    nums: List[float] = []
    dates: List[Tuple[int, int, int]] = []
    unit, names = None, set()
    root = path.split(".")[0]
    if isinstance(value, dict) and root == "limit":
        for k in ("max", "min"):
            if isinstance(value.get(k), (int, float)) and not isinstance(value.get(k), bool):
                nums.append(float(value[k]))
        for k in ("from", "until"):
            dates += [d for d in _dates(str(value.get(k) or "")) if d[0] is not None]
        for k in ("in", "not_in"):
            for v in value.get(k) or []:
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    nums.append(float(v))
                elif isinstance(v, str):
                    iso = [d for d in _dates(v) if d[0] is not None]
                    dates += iso
                    names |= set() if iso else _tokens(v)
        unit = str(value["unit"]).upper() if str(value.get("unit") or "").upper() in CURRENCIES else None
    elif path == "deadline":
        dates += [d for d in _dates(str(value)) if d[0] is not None]
    elif root in NAME_FIELDS and isinstance(value, str):
        names = _tokens(value)
    elif root in TEXT_FIELDS and isinstance(value, str):
        words = re.findall(r"[^\W_]+", value)
        names = {w.casefold() for w in words[1:] if w[:1].isupper() and not w.isdigit()}
        nums = _numbers(value)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        nums.append(float(value))
    return nums, dates, unit, names


def _show_number(n: float) -> str:
    """A number as a person reads it; no separator below 10,000, so a year reads 2026, not 2,026."""
    if n.is_integer():
        return f"{int(n):,}" if abs(n) >= 10000 else str(int(n))
    return f"{n:,}" if abs(n) >= 10000 else str(n)


def _latin(text: str) -> Optional[bool]:
    """Whether most letters of `text` are Latin; None when it has no letter."""
    letters = [ch for ch in str(text) if ch.isalpha()]
    if not letters:
        return None
    return sum(1 for ch in letters if ord(ch) < 0x250) * 2 > len(letters)


def _other_language(path: str, value: Any, words: Optional[str]) -> bool:
    """0.3.4 (ASAG-309): words mostly in another script than Latin, for a value the code reads only in English words
    (names, the act, dates and numbers spelled out). Only digits and ISO dates in such words are compared."""
    if words is None or _latin(words) is not False:
        return False
    root = path.split(".")[0]
    if root in NAME_FIELDS + TEXT_FIELDS:
        return isinstance(value, str) and _latin(value) is not False
    return True


def not_compared(rec: Dict[str, Any]) -> List[Tuple[str, str]]:
    """The terms whose words are in another language, so the code compared only their digits and ISO dates:
    each name and act, and each number or date whose words give none the code reads (ASAG-309)."""
    out: List[Tuple[str, str]] = []
    for c in rec.get("commitments") or []:
        if not isinstance(c, dict):
            continue
        said, _ = _said(c)
        for path, value in terms(c):
            words = said.get(path)
            if path.startswith("acceptance_criteria.") or not _other_language(path, value, words):
                continue
            nums, dates, _, _ = _value_parts(path, value)
            if path.split(".")[0] in NAME_FIELDS + TEXT_FIELDS or (nums and not _numbers(str(words))) \
                    or (dates and not _dates(str(words))):
                out.append((str(c.get("commitment_id") or "?"), path))
    return out


def _term_marks(unit: str, path: str, value: Any, words: Optional[str]) -> List[Mark]:
    if path.startswith("acceptance_criteria."):
        return []
    nums, dates, cur, names = _value_parts(path, value)
    out: List[Mark] = []
    if words is None:
        if nums or dates:
            out.append(Mark(unit, path, NO_WORDS, "a number or a date with no words for it"))
        return out
    wnums, wdates, wcur, wtok = _numbers(words), _dates(words), _currencies(words), _tokens(words)
    if _other_language(path, value, words):  # only what the code reads in any language: digits and ISO dates
        names = set()
        nums = nums if wnums else []
        dates = dates if wdates else []
    for n in nums:
        if not wnums:
            out.append(Mark(unit, path, NO_WORDS, f"its words give no number for {_show_number(n)}"))
        elif n not in wnums:
            out.append(Mark(unit, path, MISMATCH, f"{_show_number(n)} is not in its words "
                                                  f"(they give {', '.join(_show_number(w) for w in wnums)})"))
    for y, m, d in dates:
        if not wdates:
            out.append(Mark(unit, path, NO_WORDS, f"its words give no date for {y:04d}-{m:02d}-{d:02d}"))
        elif not any(wm == m and wd == d and wy in (None, y) for wy, wm, wd in wdates):
            out.append(Mark(unit, path, MISMATCH, f"{y:04d}-{m:02d}-{d:02d} is not the date in its words"))
    if cur and wcur and cur not in wcur:
        out.append(Mark(unit, path, MISMATCH, f"{cur} is not the currency in its words ({', '.join(sorted(wcur))})"))
    missing = sorted(names - wtok)
    if missing:
        out.append(Mark(unit, path, MISMATCH, f"{', '.join(missing)} not in its words"))
    return out


def _said(c: Dict[str, Any]) -> Tuple[Dict[str, str], List[Mark]]:
    said = c.get("said")
    unit = str(c.get("commitment_id") or "?")
    if said is None:
        return {}, []
    if not isinstance(said, dict) or not all(isinstance(v, str) for v in said.values()):
        return {}, [Mark(unit, "said", NOT_IN_ORDER, "said must map each term's path to the person's words")]
    return said, []


NOT_COMPARED_TEXT = "not compared: its words are in a language the code does not read; read them yourself"
HIDDEN_TEXT = "a control, format or private character, printed as its escape"


def _keys_text(keys: List[Any]) -> str:
    return ", ".join(f"'{_safe(str(k))}'" for k in keys)


def binding_marks(rec: Dict[str, Any], binding: Any, root: Optional[str] = None) -> List[Mark]:
    """The binding decides which calls the hook checks: a binding with no step, a step that serves an id the record
    does not hold, or a step whose path can never match a project file (`root`, ASAG-438) checks less than it seems
    to; `None` stands for a binding that cannot be read. ASAG-443: a key the engine never reads is marked by name
    (the library gives it no effect), and a step an earlier step of the same tool shadows is marked (its check never
    runs), proved only where the match is sure (`secure.shadows`)."""
    if binding is None:
        return [Mark("binding", "binding.json", BINDING, "binding.json cannot be read: the hook checks no call")]
    steps = binding.get("steps") if isinstance(binding, dict) else None
    if not isinstance(steps, list) or not steps:
        return [Mark("binding", "steps", BINDING, "the binding has no step: the hook checks no call")]
    ids = {str(c.get("commitment_id")) for c in rec.get("commitments") or [] if isinstance(c, dict)}
    shadowed = {later + 1: earlier + 1 for earlier, later in secure.shadows(steps, root)}
    out: List[Mark] = []
    unknown_top = [k for k in (binding if isinstance(binding, dict) else {}) if str(k) not in secure.BINDING_KEYS]
    if unknown_top:
        out.append(Mark("binding", "binding.json", BINDING, f"the binding carries {_keys_text(unknown_top)}, "
                                                           f"which the library gives no effect"))
    for i, s in enumerate(steps, 1):
        if not isinstance(s, dict):
            out.append(Mark("binding", f"step {i}", BINDING, "this step is not a mapping"))
            continue
        dead = secure.dead_path_why(s.get("path"), root)
        if dead == "outside":  # the hook still matches a call naming this exact path (review 3): word it truthfully
            out.append(Mark("binding", f"step {i}", BINDING, f"this step's path {_safe(str(s.get('path')))} lies "
                                                           f"outside the project: no file written in the project "
                                                           f"can match it"))
        elif dead:
            out.append(Mark("binding", f"step {i}", BINDING, f"this step's path {_safe(str(s.get('path')))} can "
                                                           f"never match a project file: no call is checked there"))
        if any(_hidden(x) for x in _strings(s)):
            out.append(Mark("binding", f"step {i}", HIDDEN, HIDDEN_TEXT))
        unknown = [k for k in s if str(k) not in secure.STEP_KEYS]
        if unknown:
            out.append(Mark("binding", f"step {i}", BINDING, f"this step carries {_keys_text(unknown)}, which the "
                                                             f"library gives no effect"))
        inner = s.get("binding") if isinstance(s.get("binding"), dict) else {}
        unknown_inner = [k for k in inner if str(k) not in secure.STEP_BINDING_KEYS]
        if unknown_inner:
            out.append(Mark("binding", f"step {i}", BINDING, f"this step's binding carries {_keys_text(unknown_inner)},"
                                                             f" which the library gives no effect"))
        if i in shadowed:  # the finder reads the steps in order and the first match takes the call (ASAG-443)
            out.append(Mark("binding", f"step {i}", BINDING, f"step {shadowed[i]} takes every call this step would "
                                                             f"take, so this step's check never runs"))
        serves = inner.get("serves") or None
        if not isinstance(serves, list) or not serves:
            out.append(Mark("binding", f"step {i}", BINDING, "this step serves no commitment"))
            continue
        for sid in serves:
            if str(sid) not in ids:
                out.append(Mark("binding", f"step {i}", BINDING, f"serves {sid}, which the record does not hold"))
    return out


def marks(rec: Dict[str, Any], binding: Any = _UNSET, approved: Sequence[str] = (), root: Optional[str] = None
          ) -> List[Mark]:
    """Every mark of a record, commitment by commitment, term by term; with `binding`, the binding's marks too.
    `approved` holds what the person approved besides the order (approved.texts: prompts and answers, ASAG-316): words
    found there are not marked "not in the order"."""
    order = _norm(rec.get("order") or "")
    kept = [_norm(t) for t in approved]
    out: List[Mark] = []
    if _hidden(rec.get("order") or ""):
        out.append(Mark("order", "order", HIDDEN, HIDDEN_TEXT))
    for c in rec.get("commitments") or []:
        if not isinstance(c, dict):
            continue
        unit = str(c.get("commitment_id") or "?")
        if _hidden(unit):
            out.append(Mark(unit, "commitment_id", HIDDEN, HIDDEN_TEXT))
        said, bad = _said(c)
        out += bad
        for path, value in terms(c):
            words = said.get(path)
            if any(_hidden(x) for x in [path] + _strings(value) + ([words] if words is not None else [])):
                out.append(Mark(unit, path, HIDDEN, HIDDEN_TEXT))
            if words is not None and _norm(words) not in order and not any(_norm(words) in t for t in kept):
                out.append(Mark(unit, path, NOT_IN_ORDER, "these words are not in the order"))
            out += _term_marks(unit, path, value, words)
    if binding is not _UNSET:
        out += binding_marks(rec, binding, root=root)
    return out


def _value_text(path: str, value: Any) -> str:
    if isinstance(value, dict) and path.startswith("limit."):
        unit = f" {value['unit']}" if value.get("unit") else ""
        parts = [f"{w} {_show_number(float(value[k])) if isinstance(value[k], (int, float)) else value[k]}{unit}"
                 for k, w in (("min", "at least"), ("max", "at most")) if k in value]
        parts += [f"{w} {value[k]}" for k, w in (("from", "from"), ("until", "until")) if k in value]
        parts += [f"{w} {', '.join(map(str, value[k]))}" for k, w in (("in", "one of"), ("not_in", "none of"))
                  if k in value]
        return ", ".join(parts) or json.dumps(value, ensure_ascii=False)
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return "" if value is None else str(value)


def mark_line(m: Mark, named: bool = False) -> str:
    where = f"{_safe(m.unit)} {_safe(m.path)}: " if named else ""
    return f"MARK {m.kind}: {where}{_safe(m.text)}"


def _binding_lines(rec: Dict[str, Any], binding: Any, by_term: Dict[Tuple[str, str], List[Mark]]) -> List[str]:
    steps = binding.get("steps") if isinstance(binding, dict) else None
    steps = steps if isinstance(steps, list) else []
    lines = ["", f"binding: {len(steps)} step{'s' if len(steps) != 1 else ''} (the calls the hook checks)"]
    for key in ("binding.json", "steps"):
        lines += [f"    {mark_line(m)}" for m in by_term.get(("binding", key), [])]
    served = set()
    for i, s in enumerate(steps, 1):
        s = s if isinstance(s, dict) else {}
        b = s.get("binding") if isinstance(s.get("binding"), dict) else {}
        serves = b.get("serves") if isinstance(b.get("serves"), list) else []
        served |= {str(x) for x in serves}
        lines.append(f"  step {i}: tool {_safe(s.get('tool', ''))}, path {_safe(s.get('path') or 'any')}, kind "
                     f"{_safe(b.get('kind', ''))}, serves {_safe(', '.join(map(str, serves))) or 'nothing'}")
        lines += [f"    {mark_line(m)}" for m in by_term.get(("binding", f"step {i}"), [])]
    ids = [str(c.get("commitment_id")) for c in rec.get("commitments") or [] if isinstance(c, dict)]
    unserved = [x for x in ids if x not in served]
    lines.append(f"  served by no step: {_safe(', '.join(unserved)) if unserved else 'none'}")
    return lines


def show_lines(rec: Dict[str, Any], where: str = "record.json", binding: Any = _UNSET,
               approved: Sequence[str] = (), root: Optional[str] = None) -> List[str]:
    """What `as-agreed show` prints: each commitment, each term with its value and its words, each mark under its term;
    with `binding`, each step and the commitments no step serves. Record text goes through `_safe`."""
    all_marks = marks(rec, binding, approved, root=root)
    by_term: Dict[Tuple[str, str], List[Mark]] = {}
    for m in all_marks:
        by_term.setdefault((m.unit, m.path), []).append(m)
    cs = [c for c in rec.get("commitments") or [] if isinstance(c, dict)]
    n_terms = sum(len(terms(c)) for c in cs)
    skipped = set(not_compared(rec))
    lines = [f"as-agreed show: {_safe(where)}, {len(cs)} commitments, {n_terms} terms; "
             f"{len(all_marks)} mark{'s' if len(all_marks) != 1 else ''}",
             f'order: "{_safe(_norm(rec.get("order") or ""))}"']
    lines += [f"    {mark_line(m)}" for m in by_term.get(("order", "order"), [])]
    for c in cs:
        unit = str(c.get("commitment_id") or "?")
        said, _ = _said(c)
        lines += ["", f"{_safe(unit)}  {_safe(c.get('modality') or '')}"]
        lines += secure.term_lines(c, None if binding is _UNSET else binding, esc=_safe)
        if binding is not _UNSET:
            lines += secure.missing_lines(c, rec, binding, esc=_safe)  # ASAG-317: the exact field to add
        for key in ("commitment_id", "said"):
            lines += [f"    {mark_line(m)}" for m in by_term.get((unit, key), [])]
        for path, value in terms(c):
            if path in ("modality",):
                continue
            words = said.get(path)
            shown = f'"{_safe(_norm(words))}"' if words is not None else "(no words)"
            if path.startswith("acceptance_criteria.") and isinstance(value, dict):
                how = "judged by a person" if value.get("verification") != "machine_checkable" else "checked by code"
                lines.append(f"  {how}: {_safe(value.get('text', ''))}  {shown}")
            else:
                lines.append(f"  {_safe(path):<14} {_safe(_value_text(path, value))}  {shown}")
            lines += [f"    {mark_line(m)}" for m in by_term.get((unit, path), [])]
            if (unit, path) in skipped:
                lines.append(f"    {NOT_COMPARED_TEXT}")
    if skipped:
        lines += ["", f"not compared: {len(skipped)} term{'s' if len(skipped) != 1 else ''} whose words are in a "
                      f"language the code does not read; read {'them' if len(skipped) != 1 else 'it'} yourself"]
    if binding is not _UNSET:
        lines += _binding_lines(rec, binding, by_term)
    lines += ["", secure.summary_line(rec, None if binding is _UNSET else binding, root=root)]
    lines.append("")
    if str(rec.get("confirmed_by") or "").strip():
        lines.append(f"Confirmed by {_safe(rec['confirmed_by'])} at {_safe(rec.get('confirmed_at') or 'an unstated time')}.")
    elif headless.is_headless(None):  # ASAG-423 fix run 4c (walk moment 12): no confirm is offered where nobody
        lines.append(headless.SHOW_LINE)  # can give one — the walk's `claude -p` session relayed "! as-agreed confirm"
    else:
        lines.append(f"Not confirmed. The person reads each term and mark, then runs `{terminal_command('confirm')}` "
                     f"in their own terminal.")
    return lines


def changed_lines(folder: str, rec: Dict[str, Any], binding: Any) -> List[str]:
    """ASAG-318: for a record or binding changed after its confirm, the lines a re-confirm shows first: each term
    changed, added or removed since, with its old and new values, and whether the binding changed. They come from the
    copy the confirm wrote, read only when its hashes match the ones in record.json; otherwise every term is new."""
    gone = stale(folder, rec)
    if not gone:
        return []
    head = f"as-agreed: {gone} changed since the person confirmed it"
    try:
        old = _load(folder, CONFIRMED_COPY)
        before, was = old["record"], old["binding"]
        ok = (isinstance(before, dict) and before.get("confirmed_sha256") == rec.get("confirmed_sha256")
              == record_sha256(before) and binding_sha256(was) == rec.get("binding_sha256"))
    except (OSError, ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        return [f"{head}; the terms confirmed before cannot be read, so read every term below as new."]
    if before.get("confirmed_at"):
        head += f" at {_safe(before['confirmed_at'])}"
    by_id = lambda r: {str(c.get("commitment_id")): c for c in r.get("commitments") or []  # noqa: E731
                       if isinstance(c, dict)}
    then, now = by_id(before), by_id(rec)
    out = []
    for cid in list(then) + [c for c in now if c not in then]:
        if cid not in now:
            out.append(f" - removed {_safe(cid)}")
        elif cid not in then:
            out.append(f" - added {_safe(cid)}")
        elif then[cid] != now[cid]:
            a, b = dict(terms(then[cid])), dict(terms(now[cid]))
            diffs = [f"{_safe(p)} {_safe(_value_text(p, a[p])) if p in a else '(none)'} -> "
                     f"{_safe(_value_text(p, b[p])) if p in b else '(none)'}"
                     for p in list(a) + [p for p in b if p not in a] if a.get(p) != b.get(p)]
            out.append(f" - changed {_safe(cid)}: {'; '.join(diffs) or 'a field code does not print'}")
    others = sorted(k for k in set(before) | set(rec)
                    if k not in ("commitments",) + CONFIRM_FIELDS and before.get(k) != rec.get(k))
    if others:
        out.append(f" - changed outside the terms: {_safe(', '.join(others))}")
    if binding_sha256(was) != binding_sha256(binding):
        steps = lambda b: [x for x in (b or {}).get("steps") or [] if isinstance(x, dict)] if isinstance(b, dict) else []  # noqa: E731
        s0, s1 = steps(was), steps(binding)
        h0, h1 = [canonical_sha256(x) for x in s0], [canonical_sha256(x) for x in s1]
        said = lambda x: _safe(f"{x.get('name') or x.get('tool')} {x.get('path') or ''} "  # noqa: E731
                               f"{(x.get('binding') or {}).get('kind') or ''} serves "
                               f"{', '.join(map(str, (x.get('binding') or {}).get('serves') or [])) or 'nothing'}"
                               .replace("  ", " "))
        out.append(" - the binding changed:")
        out += [f"   - step before: {said(x)}" for x, h in zip(s0, h0) if h not in h1]
        out += [f"   - step now: {said(x)}" for x, h in zip(s1, h1) if h not in h0]
    return [head + ":"] + (out or [" - no term changed"])


ORDER_SHOWN = 200  # characters of the order the confirm dialog shows; `as-agreed show` prints it whole
DIALOG_TERMS = 5  # terms the confirm dialog lists; the rest are counted and read behind `as-agreed show` (ASAG-367)
TERM_LINE = 80  # columns of one term line at 80: the walk showed nine lines before the expand (ASAG-454)


def _route_cut(route: str, cut: int) -> str:
    """The proof's text cut to `cut` columns so its head still reads: whole at a clause boundary ("you decide, at
    the end"), else at a word end with an ellipsis — the rest is behind `as-agreed show`."""
    if cut >= len(route):
        return route
    stop = max(route.rfind(m, 0, cut) for m in ";:.")
    if stop >= 10:  # a clause ends here: the head reads whole, what follows is behind show
        return route[:stop]
    head = route[:cut].rstrip()
    if " " in head:
        trimmed = head[:head.rfind(" ")].rstrip()
        if len(trimmed) >= 10:
            head = trimmed
    return head + ("…" if route[len(head):len(head) + 1] not in ("", " ", ";", ",", ":", ".") else "")


def _term_line(i: int, c: Dict[str, Any], b: Any) -> Tuple[str, Optional[str]]:
    """ASAG-454: one term of the confirm dialog, cut to the visible width — the line, and the term whole when the
    line had to cut it (Security round 1, finding 3: a cut value or act prints whole below "The exact promises",
    never vanishes). The value code compares comes whole (its field named without its `limit.` lead), then
    `owed by` and `proven by`, as the dialog has always named them; when the whole does not fit one row, the
    proof is cut to its head — "code compares" or "you decide" still reads — and only then the value gives way.
    A must-not term (any modality but MUST) keeps its act on its line: "MUST NOT refund a customer" may never
    read as "MUST NOT amount at most 500 EUR", the line cut to its opposite."""
    modality = _safe(secure._modality(c))
    lead = "" if modality in ("MUST", "") else f"{modality} "
    values = [f"{_safe(p.rsplit('.', 1)[-1])} {_safe(_value_text(p, v))}" for p, v in terms(c)
              if p not in ("act", "obligor", "obligee", "modality") and not p.startswith("acceptance_criteria.")]
    act = _safe(str(c.get("act") or c.get("commitment_id") or "?"))
    body = "; ".join(values)
    if modality not in ("MUST", ""):  # the act carries the prohibition; the values name it only beside it
        body = f"{act}: {body}" if body else act
    elif not body:
        body = act
    owed = _safe(secure.owed_text(c, b))
    route = _safe(secure.plain_route(c) or "NONE: no proof route")
    owed_part = f" · owed by {owed} · proven by "
    for cut in (len(route), 26, 14):  # the value whole; the proof cut only as far as reading still allows
        tail = owed_part + _route_cut(route, cut)
        line = f" {i}. {lead}{body}{tail}"
        if len(line) <= TERM_LINE:
            return line, None
    tail = owed_part + _route_cut(route, 26)
    room = 2 * TERM_LINE - len(f" {i}. {lead}") - len(tail) - 2
    if len(body) > room:  # even two rows cannot hold the term: it is cut here, and prints whole below
        whole = (f" {i}. {modality} {act}: {'; '.join(values) or 'no value'}"
                 f" · owed by {owed} · proven by {route}").replace("  ", " ")
        return f" {i}. {lead}{body[:max(room - 1, 1)].rstrip()}…{tail}", whole
    return f" {i}. {lead}{body}{tail}", None


def _update_cache(folder: str) -> Any:
    """The update cache of the record folder, or None (the hint then shows nothing; ASAG-368)."""
    try:
        return version_mod.read_cache(folder_of(folder))
    except (OSError, ValueError):
        return None


def confirm_text(folder: str) -> Tuple[int, str]:
    """0.3.4 (ASAG-309): what the confirm dialog in Claude Code shows: the folder's name, one line per commitment (its
    values, the step that owes it, how it is proven), the marks in plain words, then the order, cut short."""
    try:
        f = folder_of(folder)
        rec = _load(f, "record.json")
    except (OSError, ValueError) as e:
        return 2, f"show: {_safe(' '.join(str(e).split()))}"
    if not isinstance(rec, dict):
        return 2, "show: record.json is not a JSON object"
    binding = _read_binding(f)
    rec, filled = secure.complete(rec, binding)  # the dialog shows each filled term; Allow writes it (ASAG-317)
    name = os.path.basename(f) if os.path.basename(f) != ".as-agreed" else os.path.basename(os.path.dirname(f))
    cs = [c for c in rec.get("commitments") or [] if isinstance(c, dict)]
    from .approved import texts, project_dir
    found = marks(rec, binding, texts(project_dir()), root=project_dir())
    skipped = not_compared(rec)
    plural = lambda n, w: f"{n} {w}{'s' if n != 1 else ''}"  # noqa: E731
    from .version import align_line, hint as update_hint, installed, terminal_version
    # ASAG-368: the version on the first line, the hint under it; ASAG-360 must 2: a terminal copy at another
    # version is named on the first line too, with the one align line — never silent
    from .approved import clean, lines as approved_lines, project_dir
    have = installed()
    align = align_line(have, terminal_version())
    # ASAG-423 item 3 (S3): the first line says what a mark is; the bare word "marks" is gone. Nothing marked, no
    # clause: the person is not taught a word for a thing that did not happen.
    head = (f'as-agreed {have}: confirm what was agreed in the folder "{_safe(name)}": {plural(len(cs), "term")}')
    if found:
        head += (f'; {len(found)} value{"s" if len(found) != 1 else ""} '
                 f'{"have" if len(found) != 1 else "has"} no words of yours (marked)')
    if align:
        head += f" (the terminal's as-agreed is {terminal_version()})"
    newer = update_hint(have, _update_cache(f))
    # The question in business words next (ASAG-367, the Experience designer's verdict): what is delivered, what
    # it will not do, one choice. The exact promises stay behind `as-agreed show`. The version and the update hint
    # sit first in the question's block (ASAG-368 kept above ASAG-367), and the question shares the header's block,
    # so the lists the person must read keep their places.
    order_head = _norm(clean(rec.get("order") or ""))  # the person's words without tool scaffolding (ASAG-327)
    cut_order = len(order_head) > ORDER_SHOWN
    lines = [head] + ([newer] if newer else []) + ([align] if align else [])
    changed = changed_lines(f, rec, binding)
    if changed:  # a re-confirm: what changed since the person's last confirm, first of all (ASAG-318)
        lines += changed
    lines += [f'You will get: "{_safe(order_head[:ORDER_SHOWN])}{"..." if cut_order else ""}"'
              if order_head else f"You will get what the {plural(len(cs), 'term')} of this record promise.",
              "It stops for nothing else, sends nothing anywhere, within a fixed budget.",
              "Approve?"]
    # ASAG-454 (the walk of the published 0.4.1): the terms come next, before everything that waits behind the
    # expand — at 80 columns the dialog shows about nine lines, and the walk cut every term off. One line each,
    # cut to the visible width; the whole term, with the person's words, prints behind `as-agreed show`.
    b = None if binding is None else binding
    whole: List[str] = []
    for i, c in enumerate(cs[:DIALOG_TERMS], 1):
        line, cut_whole = _term_line(i, c, b)
        lines.append(line)
        if cut_whole:  # Security round 1, finding 3: what the line cut, the dialog still shows whole
            whole.append(cut_whole)
    if len(cs) > DIALOG_TERMS:  # behind the expand: `as-agreed show` lists every term (ASAG-367)
        lines.append(f" - and {len(cs) - DIALOG_TERMS} more terms: `as-agreed show` prints every term, its value "
                     f"and its proof")
    lines += [f"The exact promises ({plural(len(cs), 'term')}, each with its value, proof and mark): run "
              f"`as-agreed show`. Allow confirms and starts the work; deny — or say \"change it\" — sends the "
              f"plan back to draft, and nothing starts.", ""]
    if whole:
        lines += ["The terms cut short above, whole:"] + whole + [""]
    top, quoted = approved_lines(rec, _safe, project_dir(), dialog=True)
    if top:
        lines += top + [""]
    if filled:  # after what was approved and not recorded, which stays first (ASAG-316)
        lines += secure.filled_lines(filled, esc=_safe) + [""]
    if quoted:
        lines += [""] + quoted
    if found:
        lines += ["", f"Read {'this mark' if len(found) == 1 else 'these marks'} before you confirm:"]
        lines += [f" - {_safe(m.unit)} {_safe(m.path)}: {_safe(m.text)}" for m in found]
    if skipped:
        lines += ["", f"Not compared by code ({len(skipped)}): words in a language it does not read: "
                      f"{_safe(', '.join(f'{u} {p}' for u, p in skipped))}. Read them yourself."]
    order = _norm(rec.get("order") or "")
    cut = len(order) > ORDER_SHOWN
    lines += ["", f'The order: "{_safe(order[:ORDER_SHOWN])}{"..." if cut else ""}"'
              + (" (cut; `as-agreed show` prints it whole)" if cut else "")]
    gone = stale(f, rec)
    if gone:
        lines.append(f"{gone} changed after the person confirmed it.")
    return 0, "\n".join(lines)


def _read_binding(folder: str) -> Any:
    """The binding as `show` and `confirm` print it; None when it cannot be read (a mark)."""
    try:
        return _load(folder, "binding.json")
    except (OSError, ValueError):
        return None


# --- the folder, show and confirm

def folder_of(folder: Optional[str]) -> str:
    """The folder that holds record.json and binding.json: the one given (or its `.as-agreed/`), else the one the hook
    would find from here."""
    if folder:
        for f in (folder, os.path.join(folder, ".as-agreed")):
            if os.path.isfile(os.path.join(f, "record.json")):
                return os.path.abspath(f)
        raise ValueError(f"{folder} holds no record.json, and no .as-agreed/record.json")
    from .locate import locate
    found = locate(os.getcwd())
    if found.error:
        raise ValueError(found.error)
    if found.how == "none" or not os.path.isfile(os.path.join(str(found.folder), "record.json")):
        raise ValueError("no record found here: give the folder that holds record.json")
    return str(found.folder)


def show(folder: Optional[str] = None) -> Tuple[int, str]:
    try:
        f = folder_of(folder)
        rec = _load(f, "record.json")
    except (OSError, ValueError) as e:
        return 2, f"show: {_safe(' '.join(str(e).split()))}"
    if not isinstance(rec, dict):
        return 2, "show: record.json is not a JSON object"
    from .version import commands_refusal, installed, plugin_version
    # ASAG-360 must 2: this shell command never serves a record with whichever copy is first on PATH while the
    # folder's band was written by a newer plugin copy — it refuses with the align line instead (only that
    # direction: a band older than this copy is a folder not yet run since the plugin updated, review finding 1)
    refused_copies = commands_refusal(installed(), plugin_version(f))
    if refused_copies:
        return 2, refused_copies
    where = os.path.relpath(os.path.join(f, "record.json"))
    from .approved import texts, project_dir
    lines = show_lines(rec, where, _read_binding(f), texts(project_dir()), root=project_dir())
    from .approved import lines as approved_lines, project_dir
    top, quoted = approved_lines(rec, _safe, project_dir())
    if top or quoted:
        at = 2
        while at < len(lines) and lines[at].startswith("    "):
            at += 1  # after the order and its marks
        lines[at:at] = [""] + top + ([""] if top and quoted else []) + quoted
    gone = stale(f, rec)
    if gone:
        lines.append(f"{gone} changed after the person confirmed it: the hook stops every call until they confirm "
                     f"again.")
    return 0, "\n".join(lines)


def _confirmed(rec: Dict[str, Any], binding: Any, name: str, now: Optional[datetime.datetime] = None) -> Dict[str, Any]:
    out = {k: v for k, v in rec.items() if k not in CONFIRM_FIELDS}
    out["confirmed_by"] = name
    out["confirmed_at"] = (now or datetime.datetime.now(datetime.timezone.utc)).isoformat(timespec="seconds")
    out["confirmed_sha256"] = record_sha256(out)
    out["binding_sha256"] = binding_sha256(binding)
    return out


def _write(folder: str, rec: Dict[str, Any], name: str = "record.json") -> None:
    """record.json (or `name`) replaced in one step: a new file beside it, then a rename (never through a link)."""
    path = os.path.join(folder, name)
    try:
        mode = os.stat(path).st_mode & 0o777
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".record.", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _refusal(rec: Dict[str, Any], binding: Any, root: Optional[str] = None) -> Optional[str]:
    """Why this record cannot be confirmed now, or None. The one check `confirm` and `write_confirm` both pass:
    each must or must-not term secured (D-395), and a record confirmed once whose fingerprints still match is never
    confirmed over (spec 1.3); a record changed since its confirm may be confirmed again."""
    if secure.unsecured(rec, binding, root=root):
        return secure.refusal_text(rec, binding, esc=_safe, root=root)
    if rec.get("confirmed_sha256") and rec.get("binding_sha256") \
            and rec["confirmed_sha256"] == record_sha256(rec) and rec["binding_sha256"] == binding_sha256(binding):
        return (f"confirm: already confirmed by {_safe(rec.get('confirmed_by'))} at {_safe(rec.get('confirmed_at'))}, and "
                f"nothing changed since; nothing was written. To confirm again, change the terms first")
    return None


def write_confirm(folder: str, name: str, expect: Optional[Tuple[bytes, bytes]] = None) -> Dict[str, Any]:
    """Write the four fields for `name`. With `expect`, the two files' bytes as the person read them: a change since
    is refused (ValueError). Used by `confirm` after the terminal gave the name, and by the demo."""
    raw = (_read_bytes(folder, "record.json"), _read_bytes(folder, "binding.json"))
    if expect is not None and raw != expect:
        raise ValueError("the record or the binding changed while you read it; nothing was written. Run "
                         "`as-agreed confirm` again")
    rec, binding = json.loads(raw[0].decode("utf-8")), json.loads(raw[1].decode("utf-8"))
    if not isinstance(rec, dict):
        raise ValueError("record.json is not a JSON object")
    rec, _ = secure.complete(rec, binding)  # what the confirm showed, filled terms included (ASAG-317)
    refused = _refusal(rec, binding)
    if refused:
        raise ValueError(refused)
    out = _confirmed(rec, binding, name)
    _write(folder, out)
    try:  # the copy only marks what changed at the next confirm; its hashes are checked before it is read
        _write(folder, {"record": out, "binding": binding}, CONFIRMED_COPY)
    except OSError:
        pass
    return out


def _read_bytes(folder: str, name: str) -> bytes:
    with open(os.path.join(folder, name), "rb") as f:
        return f.read()


def _read_line(fd: int, limit: int = 1024) -> str:
    """One line typed on the terminal, at most `limit` bytes."""
    buf = b""
    while len(buf) < limit:
        chunk = os.read(fd, 1)
        if not chunk or chunk in (b"\n", b"\r"):
            break
        buf += chunk
    return buf.decode("utf-8", "replace")


def _valid_name(name: str) -> Optional[str]:
    name = " ".join(name.split())
    if not name or len(name) > 200 or any(unicodedata.category(ch).startswith("C") for ch in name):
        return None
    return name


def confirm(folder: Optional[str] = None, tty: str = TTY) -> Tuple[int, str]:
    """The person's one step, in their own terminal. Never reads stdin."""
    try:
        f = folder_of(folder)
        raw = (_read_bytes(f, "record.json"), _read_bytes(f, "binding.json"))
        rec = json.loads(raw[0].decode("utf-8"))
        json.loads(raw[1].decode("utf-8"))
    except (OSError, ValueError) as e:
        return 2, f"confirm: {_safe(' '.join(str(e).split()))}; nothing was written"
    if not isinstance(rec, dict):
        return 2, "confirm: record.json is not a JSON object; nothing was written"
    from .version import commands_refusal, installed, plugin_version
    # ASAG-360 must 2: the person's terminal confirm never writes a confirmation with whichever copy is first on
    # PATH while the folder's band was written by a newer plugin copy — it refuses, nothing was written (a band
    # older than this copy is a folder not yet run since the plugin updated: it serves, review finding 1)
    refused_copies = commands_refusal(installed(), plugin_version(f))
    if refused_copies:
        return 2, f"{refused_copies} Nothing was written."
    binding_now = json.loads(raw[1].decode("utf-8"))
    rec, filled = secure.complete(rec, binding_now)  # shown below, and written as shown (ASAG-317)
    from .approved import project_dir as _proj
    refused = _refusal(rec, binding_now, root=_proj())  # before the terminal opens: unsecured (D-395, ASAG-438) or confirmed once (ASAG-284)
    if refused:
        return 2, refused
    try:
        fd = os.open(tty, os.O_RDWR | getattr(os, "O_NOCTTY", 0))
    except OSError as e:
        return 2, (f"confirm: no terminal ({tty} cannot be opened: {e.strerror}). The person runs `{terminal_command('confirm')}` "
                   f"in their own terminal; nothing was written")
    try:
        binding = json.loads(raw[1].decode("utf-8"))
        from .approved import texts, project_dir
        kept = texts(project_dir())
        lines = show_lines(rec, os.path.relpath(os.path.join(f, "record.json")), binding, kept, root=project_dir())
        found = marks(rec, binding, kept, root=project_dir())
        # the last lines before the prompt are counted and written by this code, never record text
        summary = [""] + secure.filled_lines(filled, esc=_safe) + ["", f"as-agreed counted {len(found)} mark{'s' if len(found) != 1 else ''} in this record and its "
                       f"binding{':' if found else '.'}"] + [f"  {mark_line(m, named=True)}" for m in found]
        prompt = "\nType your name to confirm this record and its binding, or press Enter to stop: "
        os.write(fd, ("\n".join(lines + summary) + "\n" + prompt).encode("utf-8"))
        name = _valid_name(_read_line(fd))
        if name is None:
            return 2, "confirm: no name given; nothing was written"
        try:
            out = write_confirm(f, name, expect=raw)
            from .approved import clear, project_dir
            clear(project_dir())  # the confirm showed what was approved; words kept after it show at the next one
        except ValueError as e:
            return 2, f"confirm: {e}"
    finally:
        os.close(fd)
    return 0, (f"confirmed by {out['confirmed_by']} at {out['confirmed_at']}: record {out['confirmed_sha256'][:12]}, "
               f"binding {out['binding_sha256'][:12]}. The hook now checks against this version only.")
