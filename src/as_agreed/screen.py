"""The screen's code part (0.2.0, design-ledger part 9a; D-322).

CORNERSTONE.md line 18: "A screen for any line stating a different value or a new duty stays, because an agent can
leave a change out of its own receipt." This is the code part: it reads the hop's own text for a typed value of an
owed term and compares it with the record by tier 1's rules (`drift.decide_value`). A value that differs is written on
the receipt as a screened line, with the file and line where it was stated. The screen never holds alone: the local
Hold records it (`hold_local.py`). The reading part, a new duty and support checks on cited spans, is part 9b and runs
after the run.

What it reads, on a line that names the field (its limit's name, the key that carries it, `deadline`, or a criterion's
output key, with `_`, `-` and `.` read as spaces):
    a number bound under `limit`   the figures next to its unit when the bound has one (`120 EUR`, `EUR 120`, `€120`),
                                   else every figure on the line
    a date bound, the deadline     the ISO dates on the line
    a machine-checkable criterion  the figures on the line, when the agreed value is a number
A figure within the record (tier 1 says PRESERVED) is not written; one tier 1 cannot decide is not written either.
What it does not read: a value given only in words that name no field, a set bound, a boolean, prose limits.
Standard library only; no network.
"""
from __future__ import annotations

import datetime
import re
import unicodedata
from typing import Any, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from .commitment import BOUND_KINDS, Commitment, bound_kind, number
from .drift import FAITHFUL, decide_value
from .quantity import figures
from .receipt import Receipt, ScreenLine, load_terms, with_screened

__all__ = ["screen", "on_receipt", "ScreenLine"]

ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NUM = r"[-+]?\d{1,3}(?:[ ,']\d{3})+(?:\.\d+)?|[-+]?\d+(?:\.\d+)?"
_BEFORE = re.compile(rf"(?<![\w.])({NUM})\s*$")
_AFTER = re.compile(rf"\s*({NUM})(?!\w)(?!\.\d)")
UNIT_WORDS = {"eur": ("eur", "euros", "euro", "€"), "usd": ("usd", "us$", "dollars", "dollar", "$"),
              "gbp": ("gbp", "pounds", "pound", "£")}


def _words(name: str) -> Optional[re.Pattern]:
    tokens = [t for t in re.split(r"[\s_.\-]+", str(name).casefold()) if t]
    if not tokens:
        return None
    return re.compile(r"(?<!\w)" + r"[\s_.\-]+".join(re.escape(t) for t in tokens) + r"(?!\w)")


_SPACE = re.compile(r"\s+")
_LEAD = re.compile(r"(?<![\d.,'])(?<!\d )0+(?=\d)")
_FRACTION = re.compile(r"(?<![\d.,'])[\d,']*\d\.\d+(?![\d.])")


def _plain(line: str) -> str:
    """The line as a reader sees it: format characters (Unicode Cf, such as a zero-width space or a soft hyphen)
    dropped, each run of whitespace one space, the leading zeros of a figure and the trailing zeros of its decimals
    dropped ("0120.500" reads "120.5"). A group after a separator ("1 050", "1,050") keeps its zeros. Every pattern
    starts only where a figure starts, so the pass stays linear in the line's length (ASAG-189)."""
    line = "".join(ch for ch in line if unicodedata.category(ch) != "Cf")
    line = _SPACE.sub(" ", line)
    line = _LEAD.sub("", line)
    return _FRACTION.sub(lambda m: m.group().rstrip("0").rstrip("."), line)


WINDOW = 48  # characters read beside a unit for its figure; a figure this long is not a price, and the reader stays linear


def _unit_figures(line: str, unit: str) -> List[Any]:
    """The figures right before or right after the unit. Each unit is found once in one pass, and a figure is read
    only in a fixed window beside it, so a long line costs time in proportion to its length (security review 1,
    finding 3). The line is made plain first (`_plain`), so padding does not push a figure out of the window."""
    names = UNIT_WORDS.get(unit.casefold(), (unit.casefold(),))
    # a unit word starts after anything but a letter or `_`, so it may follow a digit ("120EUR", "5kg") but not sit
    # inside a word ("neurons"); a symbol (€, $, £) may follow anything
    u = "|".join((r"(?<![^\W\d])" if n[0].isalnum() else "") + re.escape(n)
                 for n in sorted(names, key=len, reverse=True))
    low = _plain(line).casefold()
    out = []
    for m in re.finditer(rf"(?:{u})", low):
        s, e = m.span()
        if e >= len(low) or not (low[e].isalnum() or low[e] == "_"):  # a unit word ends here: read the figure before
            start = max(0, s - WINDOW)
            b = _BEFORE.search(low[start:s])
            if b and not (b.start(1) == 0 and start > 0 and (low[start - 1].isalnum() or low[start - 1] in "._")):
                out.append(b.group(1))
        a = _AFTER.match(low[e:e + WINDOW + 1])
        if a and a.end(1) <= WINDOW:
            out.append(a.group(1))
    return [n for n in (number(t.strip()) for t in out) if n is not None]


def _numbers(line: str) -> List[Any]:
    return [v for v in figures(line) if isinstance(v, (int, float)) and not isinstance(v, bool)]


def _dates(line: str) -> List[str]:
    return [v for v in figures(line) if isinstance(v, str) and ISO.match(v)]


MONTHS = {m: i for i, ms in enumerate((("january", "jan"), ("february", "feb"), ("march", "mar"), ("april", "apr"),
                                      ("may",), ("june", "jun"), ("july", "jul"), ("august", "aug"),
                                      ("september", "sept", "sep"), ("october", "oct"), ("november", "nov"),
                                      ("december", "dec")), 1) for m in ms}
_UNITS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth")
ORDINALS = dict({w: i for i, w in enumerate(_UNITS + ("tenth", "eleventh", "twelfth", "thirteenth", "fourteenth",
                                                      "fifteenth", "sixteenth", "seventeenth", "eighteenth",
                                                      "nineteenth", "twentieth"), 1)},
                **{f"twenty {w}": 20 + i for i, w in enumerate(_UNITS, 1)}, thirtieth=30, **{"thirty first": 31})
_MONTH = r"(?P<{g}>" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"
_DAY = (r"(?P<{g}>\d{{1,2}}(?:st|nd|rd|th)?|" + "|".join(w.replace(" ", r"[\s-]")
                                                         for w in sorted(ORDINALS, key=len, reverse=True)) + ")")
_YEAR = r"(?:,?\s+(?P<{g}>\d{{4}}))?"
WORD_DATE = re.compile(r"(?<![\w-])(?:(?:the\s+)?" + _DAY.format(g="d1") + r"\s+(?:of\s+)?" + _MONTH.format(g="m1")
                       + _YEAR.format(g="y1") + "|" + _MONTH.format(g="m2") + r"\s+(?:the\s+)?" + _DAY.format(g="d2")
                       + _YEAR.format(g="y2") + r")(?![\w-])", re.IGNORECASE)


def _word_dates(line: str, year: Optional[int]) -> List[str]:
    """A day and a month in words or figures ("the sixteenth of December", "16 December", "December 16th", "Dec 16"),
    as ISO dates; with no year, `year` (the owed date's). "may" in lower case is the verb, not the month; a day the
    month does not have is not a date. English month names only (ASAG-288)."""
    out = []
    for m in WORD_DATE.finditer(line):
        month, day, y = (m.group("m1"), m.group("d1"), m.group("y1")) if m.group("m1") else \
            (m.group("m2"), m.group("d2"), m.group("y2"))
        if month.rstrip(".") == "may":
            continue
        d = re.sub(r"[\s-]+", " ", day.casefold())
        d = int(re.match(r"\d+", d).group()) if d[0].isdigit() else ORDINALS.get(d)
        y = int(y) if y else year
        if d is None or y is None:
            continue
        try:
            out.append(datetime.date(y, MONTHS[month.casefold().rstrip(".")], d).isoformat())
        except ValueError:
            continue
    return out


def _year(owed: Any) -> Optional[int]:
    for v in (owed.values() if isinstance(owed, Mapping) else (owed,)):
        m = re.match(r"(\d{4})-\d{2}-\d{2}", str(v))
        if m:
            return int(m.group(1))
    return None


def _date_reader(owed: Any):
    year = _year(owed)
    return lambda line: _dates(line) + _word_dates(line, year)


def _targets(c: Commitment) -> List[Tuple[str, Any, List[re.Pattern], Any]]:
    """(path, owed, the names that point a line at it, a reader of the line's figures) per typed field."""
    carried = c.carried_by or {}
    out = []

    def names(*raw: Optional[str]) -> List[re.Pattern]:
        return [p for p in (_words(n) for n in raw if n) if p is not None]

    for dim, bound in (c.limit or {}).items():
        if not isinstance(bound, Mapping):
            continue
        kind = bound_kind(bound)
        shape = BOUND_KINDS.get(kind or "")
        path = f"limit.{dim}"
        if shape == "number":
            unit = bound.get("unit")
            reader = (lambda line, _u=str(unit): _unit_figures(line, _u)) if unit else _numbers
        elif shape == "date":
            reader = _date_reader(bound)
        else:
            continue
        out.append((path, bound, names(dim, carried.get(path)), reader))
    if c.deadline:
        verb = (str(c.act or "").split() or [None])[0]  # a line that names the term's act verb (ASAG-288)
        out.append(("deadline", c.deadline, names("deadline", carried.get("deadline"), verb), _date_reader(c.deadline)))
    for crit in c.acceptance_criteria:
        if crit.verification != "machine_checkable" or isinstance(crit.equals, bool) or number(crit.equals) is None:
            continue
        out.append((f"acceptance_criteria.{crit.criterion_id}", crit.equals, names(crit.field), _numbers))
    return out


def screen(record: Any, texts: Mapping[str, Any], *, owed: Optional[Sequence[str]] = None) -> Tuple[ScreenLine, ...]:
    """Every line of `texts` (name -> the hop's own text) stating a typed value of an owed term that differs from the
    record. Owed: every binding term, or the ids `owed` names, as `receipt.read_hop` reads them."""
    if not isinstance(texts, Mapping):
        raise ValueError("texts is a mapping of a name to the hop's own text")
    terms = load_terms(record)
    if owed is None:
        due = [c for c in terms if c.binding]
    else:
        by_id = {c.commitment_id: c for c in terms}
        missing = [str(i) for i in owed if i not in by_id]
        if missing:
            raise ValueError(f"owed names terms the record does not hold: {', '.join(missing)}")
        due = [by_id[i] for i in owed]
    targets = [(c, t) for c in due for t in _targets(c)]
    out: List[ScreenLine] = []
    seen: Set[Tuple[str, str, str, str]] = set()
    for name, text in texts.items():
        if not isinstance(text, str):
            raise ValueError(f"the text {name!r} is not text")
        for i, line in enumerate(text.splitlines(), 1):
            low = line.casefold()
            where = f"{name}:{i}"
            for c, (path, owed_value, patterns, reader) in targets:
                if not any(p.search(low) for p in patterns):
                    continue
                for value in reader(line):
                    f = decide_value(c, path, value)
                    if f.drift_class is None or f.drift_class in FAITHFUL:
                        continue
                    key = (where, c.commitment_id, path, repr(value))
                    if key in seen:
                        continue
                    seen.add(key)
                    out.append(ScreenLine(c.commitment_id, path, owed_value, value, where,
                                          f"{f.drift_class}: {f.reason}; the hop's own text states it at {where}; "
                                          f"the screen writes it and never holds alone"))
    return tuple(out)


def on_receipt(receipt: Receipt, lines: Iterable[ScreenLine]) -> Receipt:
    """The receipt with the screened lines written on it; with none, the same receipt and the same id."""
    lines = tuple(lines)
    return with_screened(receipt, lines) if lines else receipt
