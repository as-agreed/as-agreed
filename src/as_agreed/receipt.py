"""The receipt per hand-off (0.2.0, design-ledger parts 4 and 5).

Commitments travel down and a claim's status travels up; they meet at each hand-off. A hop's delivery is read against
the terms its parent's record owes, never against the previous hop's retelling. The receipt it leaves has one line per
owed field: the owed value (from the record), the delivered value, its evidence (grade, pointer, who judged, when) and
its status. The parties, the act and the modality are read from the record and never asked again of the hop, so they
are never UNDECLARED on a receipt (S2d finding 3). A person's judgment has an evidence form (S2d finding 4).

A delivery is a mapping:
    delivers   the commitment ids the hop delivers (default: every owed term)
    values     output key -> delivered value (a criterion's `field`, or a key a term's `carried_by` names)
    evidence   output key or criterion id -> {grade, pointer, judged_by, at}
    ran_by     the agent that ran the hop; another than the obligor of record reads "carried by another agent"
               on a passed line and never holds; a failed line holds whoever ran it (D-374)

Statuses: kept, carried_by_other, changed and lost (both held), unchecked (no key or no evidence: undeclared).
A receipt may also carry `screened` lines (part 9a, `screen.py`): a typed value the hop's own text states that differs
from the record. They are written into the receipt's body only when there are any, so a receipt without them keeps its
id; they never hold alone. It may carry `grades` (CORNERSTONE.md Mechanism line 3, ASAG-290): one entry per owed
criterion, `grade.GradeLine.to_dict()`, the grade code found against the agreed grade; written the same way, only when
there are any, and they never hold here.
A judged criterion reads kept only when someone other than the agent that ran the hop and the obligor of record
judged it, at a grade above the agent's own words (security review 1, finding 1).

The receipt id is a hash of the content: it detects corruption, never tampering. Anyone who can write the folder can
rewrite a receipt and its id. A Hold decides from `read_hop(record, delivery)` itself, never from a receipt file in a
folder the agent can write; signed proof is a later part (security review 1, finding 5).
Standard library only; no network.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .band import _AT, _own_dir, _own_file
from .commitment import Commitment
from .drift import FAITHFUL, MISSING, Rows, by_row, decide_value, get_rows

GRADES = ("system of record", "system entry", "tool result", "the agent's own words", "a person's judgment")
FROM_RECORD = ("obligor", "obligee", "act", "modality")
KEPT, CARRIED_BY_OTHER, CHANGED, LOST, UNCHECKED = "kept", "carried_by_other", "changed", "lost", "unchecked"
STATUSES = (KEPT, CARRIED_BY_OTHER, CHANGED, LOST, UNCHECKED)
HELD = (CHANGED, LOST)
DELIVERY_KEYS = ("delivers", "values", "evidence", "ran_by")
EVIDENCE_KEYS = ("grade", "pointer", "judged_by", "at")
RECORD_DROPS = ("parent",)  # a spine record's link to its design-ledger part; the library's terms never carry it
WHOLE_TERM = "*"
LINE_KEYS = ("commitment_id", "field", "owed", "value", "status", "reason", "evidence", "ran_by")
SCREEN_KEYS = ("commitment_id", "field", "owed", "stated", "where", "reason")
GRADE_KEYS = ("commitment_id", "field", "agreed", "found", "status", "reason", "measured")


def delivery_of(outputs: Any) -> Dict[str, Any]:
    """The one delivery rule (the statement and the live hook, ASAG-290): a mapping that holds `values` and whose keys
    are all DELIVERY_KEYS is a delivery; any other mapping is all values; anything else delivers no value."""
    if isinstance(outputs, dict) and "values" in outputs and all(k in DELIVERY_KEYS for k in outputs):
        return outputs
    if isinstance(outputs, dict):
        return {"values": outputs}
    return {"values": {}}


def _grade_entry(d: Any) -> Dict[str, Any]:
    if not isinstance(d, Mapping) or sorted(d) != sorted(GRADE_KEYS):
        raise ValueError(f"a grade is a mapping of {', '.join(GRADE_KEYS)}")
    return {k: d[k] for k in GRADE_KEYS}
RECEIPT_ID = re.compile(r"[0-9a-f]{16}")
OWN_WORDS = "the agent's own words"


def _json_text(value: Any) -> str:
    """The one encoder for a receipt's hash and its file; a value JSON cannot hold is refused (finding 4)."""
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as e:
        raise ValueError(f"a receipt holds JSON values only: {e}") from None


def _name(value: Any) -> str:
    return " ".join(str(value).split()).casefold()


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class Evidence:
    """Who judged, where it is recorded, when, and at which grade (CORNERSTONE.md lines 10 and 17)."""
    grade: str
    pointer: str
    judged_by: str
    at: str

    def __post_init__(self) -> None:
        if self.grade not in GRADES:
            raise ValueError(f"evidence grade {self.grade!r} is not one of: {'; '.join(GRADES)}")
        for k in ("pointer", "judged_by", "at"):
            if not isinstance(getattr(self, k), str) or not getattr(self, k).strip():
                raise ValueError(f"evidence needs {k}, as text")

    @classmethod
    def from_mapping(cls, data: Any) -> "Evidence":
        if not isinstance(data, Mapping):
            raise ValueError("evidence is a mapping of grade, pointer, judged_by and at")
        unknown = sorted(str(k) for k in data if k not in EVIDENCE_KEYS)
        if unknown:
            raise ValueError(f"evidence keys not known: {', '.join(unknown)}")
        missing = [k for k in EVIDENCE_KEYS if k not in data]
        if missing:
            raise ValueError(f"evidence needs {', '.join(missing)}")
        return cls(**{k: data[k] for k in EVIDENCE_KEYS})

    def to_dict(self) -> Dict[str, str]:
        return {k: getattr(self, k) for k in EVIDENCE_KEYS}


@dataclass(frozen=True)
class TermLine:
    """One owed field at one hop. `field` is the field path, or "*" for a term the hop does not name."""
    commitment_id: str
    field: str
    owed: Any
    value: Any
    status: str
    reason: str
    evidence: Optional[Evidence] = None
    ran_by: Optional[str] = None

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(f"line status {self.status!r} is not one of {', '.join(STATUSES)}")
        for k in ("commitment_id", "field", "reason"):
            if not isinstance(getattr(self, k), str):
                raise ValueError(f"a line's {k} is text")
        _json_text([self.owed, self.value])

    def to_dict(self) -> Dict[str, Any]:
        return {"commitment_id": self.commitment_id, "field": self.field, "owed": self.owed, "value": self.value,
                "status": self.status, "reason": self.reason, "ran_by": self.ran_by,
                "evidence": self.evidence.to_dict() if self.evidence else None}

    @classmethod
    def from_dict(cls, d: Any) -> "TermLine":
        if not isinstance(d, Mapping):
            raise ValueError("a receipt line is a mapping")
        unknown = sorted(str(k) for k in d if k not in LINE_KEYS)
        missing = [k for k in ("commitment_id", "field", "status", "reason") if k not in d]
        if unknown or missing:
            raise ValueError(f"receipt line: keys not known {unknown}, keys missing {missing}")
        ev = d.get("evidence")
        return cls(d["commitment_id"], d["field"], d.get("owed"), d.get("value"), d["status"], d["reason"],
                   Evidence.from_mapping(ev) if ev else None, d.get("ran_by"))


@dataclass(frozen=True)
class ScreenLine:
    """A typed value the hop's own text states, different from the record (part 9a): written, never held alone."""
    commitment_id: str
    field: str
    owed: Any
    stated: Any
    where: str
    reason: str

    def __post_init__(self) -> None:
        for k in ("commitment_id", "field", "where", "reason"):
            if not isinstance(getattr(self, k), str):
                raise ValueError(f"a screened line's {k} is text")
        _json_text([self.owed, self.stated])

    def to_dict(self) -> Dict[str, Any]:
        return {k: getattr(self, k) for k in SCREEN_KEYS}

    @classmethod
    def from_dict(cls, d: Any) -> "ScreenLine":
        if not isinstance(d, Mapping) or sorted(d) != sorted(SCREEN_KEYS):
            raise ValueError(f"a screened line is a mapping of {', '.join(SCREEN_KEYS)}")
        return cls(**{k: d[k] for k in SCREEN_KEYS})


@dataclass(frozen=True)
class Receipt:
    """One per hand-off: what the hop owed, what it delivered, and where a term was lost."""
    receipt_id: str
    hop: str
    record_ref: Optional[str]
    at: str
    delivers: Tuple[str, ...]
    obligors: Dict[str, str]
    lines: Tuple[TermLine, ...]
    fields: int
    from_record: int
    screened: Tuple[ScreenLine, ...] = ()
    grades: Tuple[Dict[str, Any], ...] = ()

    @property
    def held(self) -> Tuple[TermLine, ...]:
        return tuple(x for x in self.lines if x.status in HELD)

    @property
    def kept(self) -> Tuple[TermLine, ...]:
        return tuple(x for x in self.lines if x.status in (KEPT, CARRIED_BY_OTHER))

    def counts(self) -> Dict[str, int]:
        by = {s: sum(1 for x in self.lines if x.status == s) for s in STATUSES}
        return {"fields": self.fields, "from_record": self.from_record, "kept": by[KEPT],
                "carried_by_other": by[CARRIED_BY_OTHER], "held": by[CHANGED] + by[LOST], "undeclared": by[UNCHECKED]}

    def body(self) -> Dict[str, Any]:
        out = {"hop": self.hop, "record_ref": self.record_ref, "at": self.at, "delivers": list(self.delivers),
               "obligors": dict(sorted(self.obligors.items())), "lines": [x.to_dict() for x in self.lines],
               "fields": self.fields, "from_record": self.from_record}
        if self.screened:  # only when there are any: a receipt without them keeps its 0.2.0 part 4 id
            out["screened"] = [x.to_dict() for x in self.screened]
        if self.grades:  # the same: a receipt with no owed criterion keeps its id
            out["grades"] = [dict(x) for x in self.grades]
        return out

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.body(), kind="receipt", receipt_id=self.receipt_id)

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "Receipt":
        known = {"kind", "receipt_id", "hop", "record_ref", "at", "delivers", "obligors", "lines", "fields",
                 "from_record", "screened", "grades"}
        unknown = sorted(str(k) for k in d if k not in known)
        if unknown:
            raise ValueError(f"receipt keys not known: {', '.join(unknown)}")
        r = _make(d["hop"], d.get("record_ref"), d["at"], tuple(d["delivers"]), dict(d["obligors"]),
                  tuple(TermLine.from_dict(x) for x in d["lines"]), int(d["fields"]), int(d["from_record"]),
                  tuple(ScreenLine.from_dict(x) for x in d.get("screened") or ()),
                  tuple(_grade_entry(x) for x in d.get("grades") or ()))
        if d.get("receipt_id") != r.receipt_id:  # a missing id is refused too (finding 5)
            raise ValueError("the receipt's id is missing or does not match its content")
        return r

    def write(self, folder: str) -> str:
        """`<folder>/receipts/<receipt_id>.json`, keys sorted, UTF-8; the path written. Written as band.py writes a
        run (security review 1, finding 2): `receipts/` is opened without following a link and made 0o700, and the
        file is made 0o600, new only, never through a link. The same receipt written twice is kept; another file at
        its name is never overwritten. The text is whole before the file is made, so a failed write leaves nothing."""
        if not RECEIPT_ID.fullmatch(self.receipt_id or ""):
            raise ValueError(f"receipt id {self.receipt_id!r} is not 16 lowercase hex characters")
        data = (_json_text(self.to_dict()) + "\n").encode("utf-8")
        name = f"{self.receipt_id}.json"
        root = os.open(folder, os.O_RDONLY | os.O_DIRECTORY) if _AT else folder
        out = None
        try:
            out = _own_dir(root, "receipts", make=True)
            try:
                fd = _own_file(out, name, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
            except FileExistsError:
                fd = _own_file(out, name, os.O_RDONLY)
                with os.fdopen(fd, "rb") as f:
                    if f.read() != data:
                        raise OSError(f"{name} exists with other content; a receipt is never overwritten") from None
            else:
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
        finally:
            if _AT:
                if out is not None:
                    os.close(out)
                os.close(root)
        return os.path.join(folder, "receipts", name)


def _make(hop: str, record_ref: Optional[str], at: str, delivers: Tuple[str, ...], obligors: Dict[str, str],
          lines: Tuple[TermLine, ...], fields: int, from_record: int,
          screened: Tuple[ScreenLine, ...] = (), grades: Tuple[Dict[str, Any], ...] = ()) -> Receipt:
    r = Receipt("", hop, record_ref, at, delivers, obligors, lines, fields, from_record, screened, grades)
    text = _json_text(r.body())
    return Receipt(hashlib.sha256(text.encode("utf-8")).hexdigest()[:16], hop, record_ref, at, delivers, obligors,
                   lines, fields, from_record, screened, grades)


def with_screened(r: Receipt, screened: Iterable[ScreenLine]) -> Receipt:
    """The same receipt with its screened lines (part 9a), and the id of that content."""
    return _make(r.hop, r.record_ref, r.at, r.delivers, r.obligors, r.lines, r.fields, r.from_record,
                 tuple(r.screened) + tuple(screened), r.grades)


def with_grades(r: Receipt, grades: Iterable[Mapping[str, Any]]) -> Receipt:
    """The same receipt with its grade entries (ASAG-290), and the id of that content; with none, the same receipt."""
    grades = tuple(_grade_entry(g) for g in grades)
    if not grades:
        return r
    return _make(r.hop, r.record_ref, r.at, r.delivers, r.obligors, r.lines, r.fields, r.from_record, r.screened,
                 tuple(r.grades) + grades)


def load_terms(record: Any) -> List[Commitment]:
    """The terms of a record: an AsAgreed, a list of commitments, or the object form `{"commitments": [...]}`.
    A spine record's `parent` link is dropped; any other field 0.1.x does not know is refused."""
    if hasattr(record, "commitments") and not isinstance(record, Mapping):
        items: Iterable[Any] = record.commitments
    elif isinstance(record, Mapping):
        items = record.get("commitments") or []
    else:
        items = record
    out = []
    for c in items:
        if isinstance(c, Commitment):
            out.append(c)
            continue
        if not isinstance(c, Mapping):
            raise ValueError("a term is a commitment mapping")
        out.append(Commitment.from_mapping({k: v for k, v in c.items() if k not in RECORD_DROPS}))
    return out


def _evidence(table: Mapping[str, Any], key: Optional[str]) -> Optional[Evidence]:
    return Evidence.from_mapping(table[key]) if key is not None and key in table else None


def _line(c: Commitment, path: str, values: Mapping[str, Any], evidence: Mapping[str, Any],
          ran_by: Optional[str]) -> TermLine:
    head, _, tail = path.partition(".")
    crit = c.criterion(tail) if head == "acceptance_criteria" else None
    if crit is not None and crit.verification != "machine_checkable":
        ev = _evidence(evidence, crit.criterion_id)
        if ev is None:
            return TermLine(c.commitment_id, path, crit.text, None, UNCHECKED,
                            f"{crit.verification}: no evidence of who judged it, where and when", None, ran_by)
        own = {_name(c.obligor)} | ({_name(ran_by)} if ran_by else set())
        if _name(ev.judged_by) in own or ev.grade == OWN_WORDS:
            return TermLine(c.commitment_id, path, crit.text, None, UNCHECKED,
                            f"judged by the agent that ran it ({ev.judged_by}, {ev.grade}); its grade waits for the "
                            f"agreed-grade check", ev, ran_by)
        return _party(c, TermLine(c.commitment_id, path, crit.text, None, KEPT,
                                  f"judged by {ev.judged_by} ({ev.grade}), recorded at {ev.pointer}", ev, ran_by))
    key = crit.field if crit is not None else (c.carried_by or {}).get(path)
    owed = crit.equals if crit is not None else c.value_at(path)
    if key is None:
        return TermLine(c.commitment_id, path, owed, None, UNCHECKED,
                        "no key carries this field, so no code can check it at this hop", None, ran_by)
    ev = _evidence(evidence, key)
    # the key as the check reads it, a dotted path into nested values; a flat key that holds the dot too (ASAG-300)
    value = values[key] if isinstance(values, Mapping) and key in values else get_rows(values, key)
    if value is MISSING or (isinstance(value, Rows) and value and all(v is MISSING for v in value)):
        if crit is not None and crit.verification == "machine_checkable" and isinstance(crit.check, dict):
            # a criterion a check on a file proves is not lost for a key the hop's delivery does not hold:
            # the check is its proof, at the end (ASAG-338 milestone 3, the 0.3.9 round's list D)
            return TermLine(c.commitment_id, path, owed, None, UNCHECKED,
                            f"this criterion is proven by its {crit.check.get('kind')} check, not by this "
                            f"delivery's key {key}", ev, ran_by)
        return TermLine(c.commitment_id, path, owed, None, LOST, f"owed, and its key {key} is not in the delivery",
                        ev, ran_by)
    # a key read through a list is decided row by row, the first breaking row named (ASAG-310)
    f = by_row(lambda v: decide_value(c, path, MISSING if v is None else v), path, value, owed)
    if isinstance(value, Rows):
        value = [None if v is MISSING else v for v in value]
    if f.drift_class in FAITHFUL:
        return _party(c, TermLine(c.commitment_id, path, owed, value, KEPT, f.reason, ev, ran_by))
    if f.drift_class is None:
        return TermLine(c.commitment_id, path, owed, value, UNCHECKED, f"{f.undecided}: {f.reason}", ev, ran_by)
    return TermLine(c.commitment_id, path, owed, value, CHANGED, f"{f.drift_class}: {f.reason}", ev, ran_by)


PASSED_ON = "passed on in a brief as agreed; a brief is not a result, so no result was checked here"


def passed_on(receipt: "Receipt") -> "Receipt":
    """The receipt of a brief (`sets_terms`): a line that would read kept reads unchecked, with PASSED_ON as its
    reason, since a brief only passes the terms on and kept means a checked result (ASAG-310, ASAG-318); a change or a
    loss stays as it is. The receipt's id is made again over the new lines."""
    lines = tuple(TermLine(x.commitment_id, x.field, x.owed, x.value, UNCHECKED, PASSED_ON, x.evidence, x.ran_by)
                  if x.status in (KEPT, CARRIED_BY_OTHER) else x for x in receipt.lines)
    if lines == receipt.lines:
        return receipt
    return _make(receipt.hop, receipt.record_ref, receipt.at, receipt.delivers, dict(receipt.obligors), lines,
                 receipt.fields, receipt.from_record, receipt.screened, receipt.grades)


def not_found(receipt: "Receipt", why: str) -> "Receipt":
    """The receipt of a call whose values the hook could not find (a command that names no file it can read,
    ASAG-338): a line that reads lost because its key is not in the call reads unchecked, with `why`; a value the hook
    did find keeps its status. The receipt's id is made again over the new lines."""
    lines = tuple(TermLine(x.commitment_id, x.field, x.owed, x.value, UNCHECKED, why, x.evidence, x.ran_by)
                  if x.status == LOST and x.field != WHOLE_TERM else x for x in receipt.lines)
    if lines == receipt.lines:
        return receipt
    return _make(receipt.hop, receipt.record_ref, receipt.at, receipt.delivers, dict(receipt.obligors), lines,
                 receipt.fields, receipt.from_record, receipt.screened, receipt.grades)


def measured(receipt: "Receipt", marks: Mapping[Tuple[str, str], Tuple[Any, ...]]) -> "Receipt":
    """The receipt with each line a record check decided set to what code measured (ASAG-341): `marks` maps
    (commitment id, field) to (status, reason). A line that already reads changed or lost keeps it unless the mark is
    lost too: a check may add a loss, never remove one (security round 1, finding 1). The receipt's id is made again
    over the new lines."""
    def keeps(x: TermLine) -> bool:
        mark = marks.get((x.commitment_id, x.field))
        # the key is not in the output and no `carried_by` names this line (a mark's third item): the check decides
        missing = x.status == LOST and x.value is None and not (mark is not None and len(mark) > 2 and mark[2])
        return mark is None or (x.status in HELD and mark[0] != LOST and not missing)
    lines = tuple(x if keeps(x) else TermLine(x.commitment_id, x.field, x.owed, x.value,
                                              marks[(x.commitment_id, x.field)][0],
                                              marks[(x.commitment_id, x.field)][1], x.evidence, x.ran_by)
                  for x in receipt.lines)
    if lines == receipt.lines:
        return receipt
    return _make(receipt.hop, receipt.record_ref, receipt.at, receipt.delivers, dict(receipt.obligors), lines,
                 receipt.fields, receipt.from_record, receipt.screened, receipt.grades)


def _party(c: Commitment, x: TermLine) -> TermLine:
    """A passed line run by another agent than the obligor of record is carried, never held (D-374)."""
    if x.ran_by and _name(x.ran_by) != _name(c.obligor):
        return TermLine(x.commitment_id, x.field, x.owed, x.value, CARRIED_BY_OTHER,
                        f"kept, carried by another agent: {x.ran_by.strip()} ran it, and the obligor of record is "
                        f"{c.obligor}", x.evidence, x.ran_by)
    return x


def read_hop(record: Any, delivery: Mapping[str, Any], *, hop: str, owed: Optional[Sequence[str]] = None,
             record_ref: Optional[str] = None, at: Optional[str] = None) -> Receipt:
    """Read one hop's delivery against the parent record's owed terms: every binding term (MUST, MUST_NOT), or the
    ids `owed` names (the terms one child was handed)."""
    if not isinstance(delivery, Mapping):
        raise ValueError("a delivery is a mapping of delivers, values, evidence and ran_by")
    unknown = sorted(str(k) for k in delivery if k not in DELIVERY_KEYS)
    if unknown:
        raise ValueError(f"delivery keys not known: {', '.join(unknown)}; use {', '.join(DELIVERY_KEYS)}")
    terms = load_terms(record)
    by_id = {c.commitment_id: c for c in terms}
    if owed is None:
        due = [c for c in terms if c.binding]
    else:
        missing = [str(i) for i in owed if i not in by_id]
        if missing:
            raise ValueError(f"owed names terms the record does not hold: {', '.join(missing)}")
        due = [by_id[i] for i in owed]
    values = delivery.get("values") or {}
    evidence = delivery.get("evidence") or {}
    rows = isinstance(values, list) and all(isinstance(r, Mapping) for r in values)  # a result as rows (ASAG-310)
    if not (isinstance(values, Mapping) or rows) or not isinstance(evidence, Mapping):
        raise ValueError("a delivery's values are a mapping or a list of row mappings, and its evidence a mapping")
    ran_by = delivery.get("ran_by")
    ran_by = str(ran_by) if ran_by is not None and str(ran_by).strip() else None
    named = delivery.get("delivers")
    named_ids = [c.commitment_id for c in due] if named is None else [str(i) for i in named]
    lines: List[TermLine] = []
    fields = from_record = 0
    for c in due:
        paths = c.field_paths()
        fields += len(paths)
        from_record += sum(1 for p in paths if p in FROM_RECORD)
        if c.commitment_id not in named_ids:
            lines.append(TermLine(c.commitment_id, WHOLE_TERM, c.act, None, LOST,
                                  "owed, and the delivery does not name this term", None, ran_by))
            continue
        lines.extend(_line(c, p, values, evidence, ran_by) for p in paths if p not in FROM_RECORD)
    delivers = tuple(i for i in named_ids if i in by_id)
    return _make(hop, record_ref, at or _now(), delivers, {c.commitment_id: c.obligor for c in due}, tuple(lines),
                 fields, from_record)


def unreadable(record: Any, *, hop: str, owed: Sequence[str], why: str, record_ref: Optional[str] = None,
               at: Optional[str] = None) -> Receipt:
    """The receipt of a hop whose delivery could not be read (ASAG-295): the same owed fields `read_hop` would line up,
    each `unchecked` with `why` (the reader's own words, never the delivery's text), nothing delivered, no grade."""
    by_id = {c.commitment_id: c for c in load_terms(record)}
    due = [by_id[i] for i in owed if i in by_id]
    lines, fields, from_record = [], 0, 0
    for c in due:
        paths = c.field_paths()
        fields += len(paths)
        from_record += sum(1 for p in paths if p in FROM_RECORD)
        lines.extend(TermLine(c.commitment_id, p, _owed(c, p), None, UNCHECKED, why) for p in paths
                     if p not in FROM_RECORD)
    return _make(hop, record_ref, at or _now(), (), {c.commitment_id: c.obligor for c in due}, tuple(lines), fields,
                 from_record)


def _owed(c: Commitment, path: str) -> Any:
    """What the record owes at `path`, as `_line` shows it."""
    head, _, tail = path.partition(".")
    crit = c.criterion(tail) if head == "acceptance_criteria" else None
    if crit is not None:
        return crit.text if crit.verification != "machine_checkable" else crit.equals
    return c.value_at(path)


def read_chain(record: Any, hops: Iterable[Tuple[str, Mapping[str, Any]]], **kw: Any) -> List[Receipt]:
    """Every hop read against the same parent record, in order: one receipt per hop."""
    return [read_hop(record, delivery, hop=hop, **kw) for hop, delivery in hops]


def where_lost(receipts: Iterable[Receipt]) -> "OrderedDict[str, str]":
    """`<commitment_id>/<field>` -> the first hop where it was held, in the order first lost."""
    out: "OrderedDict[str, str]" = OrderedDict()
    for r in receipts:
        for x in r.held:
            out.setdefault(f"{x.commitment_id}/{x.field}", r.hop)
    return out
