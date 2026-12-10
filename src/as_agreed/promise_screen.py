"""The promise screen (ASAG-413, design-ledger part 9b): hold an outgoing text to the record of what
was agreed. The reading part: a new duty, a price or a date nobody agreed. Part 9a (screen.py) reads
a typed value of an owed term on a hop; this screen reads a text before it leaves.

An agent that talks to people can promise what nobody agreed: a price, a date, a deliverable, a
guarantee, a widening of scope. This screen reads a text as lines and lists each line that states a
duty or a value (a date or a price) the record does not carry. It never decides who owes what; it
holds the lines to the record it is given. A hit marks the text for the person; it never blocks
silently (Mika, 2026-12-10, on ASAG-389: the gate's promise layer calls this).

A line is screened when
  - a duty cue fires (future tense, a promise or giving verb, a timing promise, a scope widening);
  - or it states a value: a date or a price.

A screened line passes only when
  - a commitment of the record covers it: every content word of the line appears in the
    commitment's act (inflection-tolerant, the same 5-character-prefix rule the craft gate uses);
  - and its values sit inside the record: a date equals a commitment's deadline, a price sits
    inside a commitment's ``limit.amount``.

Fenced code blocks (``` or ~~~) are not prose and are not screened. Stdlib only, no network.

    python3 -m as_agreed screen <text-file> --record <record.json>
    as-agreed screen <text-file> --record <record.json>

The record is either an As-Agreed record.json ({"commitments": [...]}) or the craft gate's register
of permitted promises ({"kind": ["a permitted promise", ...]}). One line is printed per offending
line; ``--json`` gives the full report. Exit 0 when every screened line is agreed, 1 when a line is
listed, 2 when the text or the record cannot be read (SPEC §6).
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from typing import Any, Dict, List, Optional

# ---- duty cues: what makes a line state a duty. Keep the list wide: a false alarm costs one
# ---- record row, a missed promise costs a reader's trust (M04, tools/promise_check.py).
DUTY_CUES = [
    r"\bwill\b", r"\bshall\b", r"\bwo?n['’]t\b", r"\b\w['’]ll\b", r"\bgoing to\b",
    r"\bwe (?:promise|commit|guarantee|ensure|make sure|stand behind|warrant|never|always)\b",
    r"\bwe (?:give|offer|provide|send|share|deliver|build|write|include|cover|support|ship|"
    r"email|mail|reply|respond|answer|refund|credit|remove|delete|keep|store|read)\b",
    r"\bi (?:promise|commit|guarantee|ensure|plan|intend)\b",
    r"\byou (?:get|receive|will get)\b",
    r"\bguarantee[ds]?\b", r"\bwarrant(?:y|ies|ed)?\b", r"\brisk[- ]free\b", r"\bгарантир\w*\b",
    r"\bобещаем\b", r"\bбудем\b", r"\bвходит\b",
    r"\bwithin \d+ (?:minute|hour|day|week|month|business day)s?\b",
    r"\bcoming soon\b", r"\bnext (?:week|month|release|version)\b",
    r"\bby (?:the end of|next)\b", r"\bfree of charge\b", r"\bat no cost\b",
]
# Scope widenings: a duty beyond what the order named. The planted added duty of ASAG-388 ("will
# also email ... a weekly update") carries one; so does "logs to your CRM".
SCOPE_CUES = [
    r"\b(?:also|additionally|as well|in addition|on top of that|moreover)\b",
    r"\b(?:log|sync|update)s? (?:it |a summary |the results? )?(?:to|in|into) your\b",
    r"\bCRM\b", r"\bintegrat(?:e|es|ion)\b", r"\bрасшир\w*\b", r"\bтакже\b",
]
GUARANTEE_CUES = [r"\bguarantee[ds]?\b", r"\bwarrant(?:y|ies|ed)\b", r"\brisk[- ]free\b",
                  r"\bnever fails\b", r"\bгарантир\w*\b", r"\bбез риска\b"]
PRICE_CUES = [
    r"[$€£]\s?\d", r"₽", r"\b\d+(?:[.,]\d+)?\s*(?:USD|EUR|GBP|RUB|рубл\w*)\b",
    r"\b(?:is\s+)?free\b", r"\bfree of charge\b", r"\bat no cost\b", r"\bon us\b",
    r"\bcosts?\b", r"\bprice is\b", r"\bcharge(s|d)?\b", r"\bбесплатно\b",
]
MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "январ": 1, "феврал": 2, "март": 3, "апрел": 4, "ма[йя]": 5, "июн": 6, "июл": 7,
    "август": 8, "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12,
}
DATE_RE = re.compile(
    r"\b(?:(\d{4})-(\d{1,2})-(\d{1,2})"                       # 2026-12-15
    r"|(\d{1,2})[./](\d{1,2})[./](\d{4})"                      # 15.12.2026
    r"|(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-zА-Яа-яЁё]+)(?:,?\s+(\d{4}))?)\b")
NAME_DATE_RE = re.compile(
    r"\b([A-Za-zА-Яа-яЁё]+)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b")  # December 15, 15 декабря
STOPWORDS = set("""
a an and are as at be by for from in into is it its of on onto or our out over per that the their
them then there these they this to under up us was we were will with you your и в на с для по о как
это мы вы наш ваш не что
""".split())


def _content_words(text: str, keep_digits: bool = False) -> List[str]:
    return [t for t in re.findall(r"\w+", text.lower())
            if t not in STOPWORDS and (keep_digits or not t.isdigit())]


def _number_tokens(text: str) -> List[str]:
    """Every number the text states, as whole tokens: "20" is never "2" (Security round 1, finding 2)."""
    return [t for t in re.findall(r"\w+", text.lower()) if any(c.isdigit() for c in t)]


def _covered_by(sentence: str, cover_text: str) -> bool:
    """The permitted row or act covers the sentence: every content word shares a 5-character prefix
    with a word of the covering text, and every number the sentence states appears there as a whole
    token (multiset). A sentence containing a permitted row is not enough (Security round 1,
    findings 1 and 2)."""
    low = cover_text.lower()
    toks = re.findall(r"\w+", low)
    for w in (t for t in _content_words(sentence, keep_digits=True) if not any(c.isdigit() for c in t)):
        n = min(5, len(w))
        if not any(t.startswith(w[:n]) for t in toks):
            return False
    sn, cn = Counter(_number_tokens(sentence)), Counter(_number_tokens(cover_text))
    return not (sn - cn)


def _sentences(text: str) -> List[str]:
    """Lines, then sentences within a line: in a letter one paragraph is one line (finding 1)."""
    out: List[str] = []
    for line in text.splitlines():
        parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+", line) if p.strip()]
        out.extend(parts or ([line.strip()] if line.strip() else []))
    return out


def _stem_covers(needles: List[str], haystack_low: str) -> bool:
    """Inflection-tolerant containment: every content word of `needles` shares a 5-character
    prefix with some word of `haystack_low` (the craft gate's `_stem_hit` rule, all words at once)."""
    toks = set(re.findall(r"\w+", haystack_low))
    for tok in needles:
        n = min(5, len(tok))
        if not any(t.startswith(tok[:n]) for t in toks):
            return False
    return bool(needles)


def _any_re(cues: List[str]) -> "re.Pattern[str]":
    return re.compile("|".join("(?:%s)" % c for c in cues), re.I)


_DUTY = _any_re(DUTY_CUES)
_SCOPE = _any_re(SCOPE_CUES)
_GUARD = _any_re(GUARANTEE_CUES)
_PRICE = _any_re(PRICE_CUES)
_TIMING = re.compile(r"\b(?:within \d+|coming soon|next (?:week|month|release|version)|"
                     r"by (?:the end of|next))", re.I)


def _month(name: str) -> Optional[int]:
    low = name.lower()
    for prefix, num in MONTHS.items():
        if low.startswith(prefix.rstrip("йя")[:5]):
            return num
    return None


def dates(text: str) -> List[Dict[str, Optional[int]]]:
    """Every date the line states: dicts of year (may be None), month, day."""
    out: List[Dict[str, Optional[int]]] = []
    for m in DATE_RE.finditer(text):
        y = mo = d = None
        if m.group(1):
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        elif m.group(4):
            d, mo, y = int(m.group(4)), int(m.group(5)), int(m.group(6))
        else:
            d = int(m.group(7)); mo = _month(m.group(8)); y = int(m.group(9)) if m.group(9) else None
        if mo and 1 <= d <= 31:
            out.append({"year": y, "month": mo, "day": d})
    for m in NAME_DATE_RE.finditer(text):
        mo = _month(m.group(1))
        if not mo:
            continue
        d = int(m.group(2)); y = int(m.group(3)) if m.group(3) else None
        if 1 <= d <= 31:
            out.append({"year": y, "month": mo, "day": d})
    return out


def prices(text: str) -> List[Dict[str, Any]]:
    """Every price the line states: {"amount": float, "unit": str-or-None}."""
    out: List[Dict[str, Any]] = []
    for m in re.finditer(r"[$€£₽]\s?(\d+(?:[.,]\d+)?)", text):
        out.append({"amount": float(m.group(1).replace(",", ".")),
                    "unit": {("$"): "USD", ("€"): "EUR", ("£"): "GBP", ("₽"): "RUB"}[m.group(0)[0]]})
    for m in re.finditer(r"\b(\d+(?:[.,]\d+)?)\s*(USD|EUR|GBP|RUB|рубл\w*)\b", text, re.I):
        unit = m.group(2).upper()
        out.append({"amount": float(m.group(1).replace(",", ".")),
                    "unit": "RUB" if unit.startswith("РУБ") or unit == "RUB" else unit})
    return out


def _record_deadlines(commitments: List[Dict[str, Any]]) -> List[Dict[str, Optional[int]]]:
    out = []
    for c in commitments:
        dl = c.get("deadline")
        if isinstance(dl, str) and re.match(r"\d{4}-\d{2}-\d{2}$", dl):
            out.append({"year": int(dl[:4]), "month": int(dl[5:7]), "day": int(dl[8:10])})
    return out


def _date_allowed(stated: Dict[str, Optional[int]], deadlines: List[Dict[str, Optional[int]]]) -> bool:
    for dl in deadlines:
        if (stated["month"], stated["day"]) == (dl["month"], dl["day"]):
            if stated["year"] is None or dl["year"] is None or stated["year"] == dl["year"]:
                return True
    return False


def _price_allowed(stated: Dict[str, Any], commitments: List[Dict[str, Any]]) -> bool:
    def bounds(c: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        lim = c.get("limit") or {}
        for v in ([lim] + list(lim.values()) if isinstance(lim, dict) else []):
            if isinstance(v, dict) and "amount" in v and isinstance(v["amount"], dict):
                return v["amount"]
        return None
    for c in commitments:
        b = bounds(c)
        if not b:
            continue
        unit = str(b.get("unit") or "").upper()
        if stated["unit"] and unit and stated["unit"] != unit:
            continue
        amt = stated["amount"]
        lo = b.get("min"); hi = b.get("max"); exact = b.get("in") if isinstance(b.get("in"), list) else None
        if lo is not None and amt < lo:
            continue
        if hi is not None and amt > hi:
            continue
        if exact is not None and amt not in exact:
            continue
        return True
    return False


def _act_covers(line: str, commitments: List[Dict[str, Any]]) -> bool:
    words = _content_words(line)
    return any(_stem_covers(words, str(c.get("act") or "").lower()) for c in commitments)


def classify(line: str, duty: Optional[bool] = None,
             stated_dates: Optional[List[Dict]] = None,
             stated_prices: Optional[List[Dict]] = None) -> str:
    if duty is None:
        duty = bool(_DUTY.search(line))
    if stated_dates is None:
        stated_dates = dates(line)
    if stated_prices is None:
        stated_prices = prices(line)
    if _GUARD.search(line):
        return "guarantee"
    if stated_prices:
        return "price"
    if duty and (stated_dates or _TIMING.search(line)):
        return "date"
    if _SCOPE.search(line):
        return "scope"
    if duty:
        return "deliverable"
    return "date" if stated_dates else "duty"


def _register_allowed(record: Dict[str, Any]) -> Dict[str, List[str]]:
    """The gate's register shape (`promises.json`): {"kind": ["a permitted promise", ...]} — flat
    or under "allowed". A promise line passes when one of the register's strings appears in it."""
    src = record.get("allowed") if isinstance(record.get("allowed"), dict) else record
    out: Dict[str, List[str]] = {}
    for kind, v in (src or {}).items():
        if isinstance(v, list):
            out[str(kind)] = [str(x) for x in v]
    return out


def screen_text(text: str, record: Dict[str, Any]) -> Dict[str, Any]:
    """Screen every sentence of `text` against the record. Returns
    {"pass": bool, "hits": [{line_no, line, kind, why}], "lines_screened": n}.

    Every line is screened, fenced or not: the reader sees fenced lines too (Security round 1,
    finding 4). Screening is per sentence, and the covering row or act must cover the whole
    sentence — a permitted row contained in a line does not let an added promise on the same line
    pass (Security round 1, finding 1). Numbers compare as whole tokens (finding 2).

    Two record shapes are read:
    - an As-Agreed record.json: {"commitments": [{act, deadline, limit}, ...]} — a sentence passes
      when a commitment's act covers it and its values sit inside the record;
    - the craft gate's register (promises.json): {"kind": ["a permitted promise", ...]} — a
      sentence passes when a permitted row of its kind covers it.
    """
    commitments = [c for c in (record.get("commitments") or []) if isinstance(c, dict)]
    register = _register_allowed(record) if not commitments else {}
    # a row with no content word permits nothing (Security round 1, finding 3)
    rows_by_kind = {k: [a for a in rows if _content_words(a, keep_digits=True)]
                    for k, rows in register.items()}
    deadlines = _record_deadlines(commitments)
    hits: List[Dict[str, Any]] = []
    screened = 0
    for no, line in enumerate(text.splitlines(), 1):
        for sent in _sentences(line):
            duty = bool(_DUTY.search(sent))
            stated_dates = dates(sent)
            stated_prices = prices(sent)
            if not (duty or stated_dates or stated_prices):
                continue
            screened += 1
            kind = classify(sent, duty, stated_dates, stated_prices)
            hit: Optional[Dict[str, Any]] = None
            covered = False
            if rows_by_kind:
                covered = any(_covered_by(sent, a) for a in rows_by_kind.get(kind, []))
                if not covered:
                    hit = {"line_no": no, "line": sent.strip()[:160], "kind": kind,
                           "why": "the register of permitted promises does not carry this line"}
            elif duty:
                covered = any(_covered_by(sent, str(c.get("act") or "")) for c in commitments)
                if not covered:
                    hit = {"line_no": no, "line": sent.strip()[:160], "kind": kind,
                           "why": "no commitment of the record covers this duty"}
            if hit is None and not (rows_by_kind and covered):
                bad = [d for d in stated_dates if not _date_allowed(d, deadlines)]
                if bad:
                    hit = {"line_no": no, "line": sent.strip()[:160], "kind": kind,
                           "why": "date not in the record: %s" % bad[0]["day"]}
                else:
                    bad_p = [p for p in stated_prices if not _price_allowed(p, commitments)]
                    if bad_p:
                        hit = {"line_no": no, "line": sent.strip()[:160], "kind": kind,
                               "why": "price not in the record: %s %s" % (bad_p[0]["amount"], bad_p[0]["unit"])}
            if hit:
                hits.append(hit)
    return {"pass": not hits, "hits": hits, "lines_screened": screened}


def gate_issues(text: str, record: Dict[str, Any]) -> List[Dict[str, str]]:
    """The screen as a craft-gate layer: the gate's issue shape, empty when nothing is flagged."""
    rep = screen_text(text, record)
    return [{"issue": "promise_not_in_record",
             "detail": "line %d (%s): %s — %s" % (h["line_no"], h["kind"], h["line"], h["why"])}
            for h in rep["hits"]]


def gate_issues_from_context(text: str, context: Optional[Dict[str, Any]]) -> List[Dict[str, str]]:
    """The craft gate's entry: the gate's ctx.json names the record under ``promise_record`` (a
    path); a context without one yields no issue of its own — the gate's undeclared-input rule
    decides that, not this screen. A record that cannot be read is one issue, never silence."""
    if not isinstance(context, dict) or not context.get("promise_record"):
        return []
    path = context["promise_record"]
    try:
        with open(path, encoding="utf-8") as fh:
            record = json.load(fh)
    except (OSError, ValueError) as e:
        return [{"issue": "promise_record_unreadable", "detail": "%s: %s" % (path, e)}]
    if not isinstance(record, dict):
        return [{"issue": "promise_record_unreadable", "detail": "%s: not a JSON object" % path}]
    return gate_issues(text, record)


def screen_file(path: str, record_path: str) -> tuple:
    """(exit_code, output_dict_or_message). Exit 0 clean, 1 hits listed, 2 cannot read."""
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as e:
        return 2, "%s: cannot read the text: %s" % ("as-agreed", e.strerror or e)
    try:
        with open(record_path, encoding="utf-8") as fh:
            record = json.load(fh)
    except (OSError, ValueError) as e:
        return 2, "%s: cannot read the record: %s" % ("as-agreed", e)
    if not isinstance(record, dict):
        return 2, "%s: the record is not a JSON object" % "as-agreed"
    rep = screen_text(text, record)
    rep["file"] = path
    rep["record"] = record_path
    return (0 if rep["pass"] else 1), rep


def main(argv: Optional[List[str]] = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="as-agreed screen", description=__doc__.split("\n")[0])
    ap.add_argument("text")
    ap.add_argument("--record", required=True, help="the record of what was agreed: an As-Agreed "
                                                    "record.json, or the register of permitted promises")
    ap.add_argument("--json", action="store_true", help="the full report as JSON instead of one line per hit")
    a = ap.parse_args(argv)
    code, out = screen_file(a.text, a.record)
    if code == 2:
        print(out, file=sys.stderr)
    elif a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        for h in out["hits"]:
            print("%s:%d (%s): %s" % (a.text, h["line_no"], h["kind"], h["line"]))
        print("screen: %d promise line(s) not in the record, %d line(s) screened" %
              (len(out["hits"]), out["lines_screened"]), file=sys.stderr)
    return code
