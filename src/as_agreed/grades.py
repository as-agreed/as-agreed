"""The names a record may give a criterion's agreed grade and its check, and their shape (0.2.0, part 6).

Kept apart from `grade.py` and `evidence.py` so the record (`commitment.py`) can refuse a bad grade or check at
registration without importing what reads them. Standard library only; no network.
"""
from __future__ import annotations

import posixpath
import re
from typing import Any, Dict, Mapping, Optional

OWN_WORDS = "the agent's own words"
JUDGMENT = "a person's judgment"
# the receipt's order (receipt.GRADES); the ladder that compares them is in grade.py
GRADES = ("system of record", "system entry", "tool result", OWN_WORDS, JUDGMENT)
SETTINGS = ("hold", "ask", "record")

# kind -> (required arguments, optional arguments)
CHECK_KINDS: Dict[str, tuple] = {
    "path_exists": (("path",), ()),
    "line_count": (("path",), ()),
    "pattern_in_file": (("path", "pattern"), ()),
    "count_matches": (("path", "pattern"), ()),
    "row_count": (("path",), ("pattern",)),
    "sha256": (("path",), ()),
    "command_exit": (("argv",), ("timeout",)),
    "no_call_on_path": (("path",), ("modules",)),
}

_AGREED = re.compile(r"^\s*agreed grade:\s*(" + "|".join(re.escape(g) for g in GRADES) + r")\s*(?:[.;:,]|$)", re.I)


def grade_in_text(text: str) -> Optional[str]:
    """The grade a criterion's text opens with (`agreed grade: <grade>.`), or None."""
    m = _AGREED.match(text or "")
    return next(g for g in GRADES if g.casefold() == m.group(1).casefold()) if m else None


def check_grade(grade: Any) -> Optional[str]:
    if grade is None:
        return None
    if grade not in GRADES:
        raise ValueError(f"agreed grade {grade!r} is not one of: {'; '.join(GRADES)}")
    return grade


def check_setting(setting: Any) -> Optional[str]:
    if setting is None:
        return None
    if setting not in SETTINGS:
        raise ValueError(f"setting {setting!r} is not one of {', '.join(SETTINGS)}")
    return setting


def relative_path(path: Any) -> str:
    """A path a check reads: relative, inside the root the caller names; an absolute path or one that climbs out of
    the root with `..` is refused in the record."""
    if not isinstance(path, str) or not path.strip():
        raise ValueError("a check's path is text")
    p = path.strip().replace("\\", "/")
    norm = posixpath.normpath(p)
    if p.startswith("/") or re.match(r"^[A-Za-z]:", p) or norm == ".." or norm.startswith("../"):
        raise ValueError(f"a check's path {path!r} must stay inside the root: give it relative, without '..'")
    return norm


def check_check(check: Any) -> Optional[Dict[str, Any]]:
    """A check kind with its arguments, as a record holds it; refused when the kind or its arguments are wrong."""
    if check is None:
        return None
    if not isinstance(check, Mapping):
        raise ValueError("a check is a mapping of kind and its arguments")
    kind = check.get("kind")
    if not isinstance(kind, str) or kind not in CHECK_KINDS:
        raise ValueError(f"check kind {kind!r} is not one of {', '.join(CHECK_KINDS)}")
    need, may = CHECK_KINDS[kind]
    missing = [k for k in need if k not in check]
    extra = sorted(str(k) for k in check if k != "kind" and k not in need and k not in may)
    if missing or extra:
        raise ValueError(f"check {kind}: arguments missing {missing}, not known {extra}")
    out: Dict[str, Any] = {"kind": kind}
    for k in need + may:
        if k not in check:
            continue
        v = check[k]
        if k == "path":
            v = relative_path(v)
        elif k == "pattern":
            if not isinstance(v, str):
                raise ValueError(f"check {kind}: pattern is text")
            try:
                re.compile(v)
            except re.error as e:
                raise ValueError(f"check {kind}: pattern does not compile: {e}") from None
        elif k == "argv":
            if not isinstance(v, (list, tuple)) or not v or not all(isinstance(a, str) and a for a in v):
                raise ValueError(f"check {kind}: argv is a list of words, never a shell string")
            v = list(v)
        elif k == "timeout":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
                raise ValueError(f"check {kind}: timeout is a positive number of seconds")
        elif k == "modules":
            if not isinstance(v, (list, tuple)) or not all(isinstance(a, str) and a for a in v):
                raise ValueError(f"check {kind}: modules is a list of module names")
            v = sorted(set(v))
        out[k] = v
    return out
