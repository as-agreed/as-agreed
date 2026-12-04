"""Which version the person has, and the one plain line that says why to update (ASAG-368).

The version shows where the person already looks: the band (`band.json`, drawn by `hooks/band/register.tsx`), the
Board page header (`band.board_html`), and the first line of the confirm question (`capture.confirm_text`). When a
newer published version is known, one line under it: "You have 0.3.7. 0.3.8 is out; it fixes <what the changelog
says>. To update: <one command>."

Nothing here opens a network connection: that a newer version exists is known only from the local cache
`.as-agreed/update.json` in the record folder (beside `mode.json`), holding `latest`, `fixes` (a row of the newer
version's changelog, verbatim), optional `command` and `checked_at`. Its writer is an explicit, person-run check
(the documented update path); with no cache, or one that cannot be read, the version still renders and no line
shows. Stdlib only.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Mapping, Optional

LOCAL = "local build"
DEFAULT_COMMAND = "python3 -m pip install -U as-agreed"  # ASAG-360's documented terminal line
_VERSION = re.compile(r"^[0-9][0-9A-Za-z.+-]{0,30}$")
_NUMBERS = re.compile(r"\d+")


def installed(module: Any = None) -> str:
    """The version marker of the running package; `local build` when the package names none, or names one
    that is not a version."""
    if module is None:
        import as_agreed as module  # noqa: PLC0415 (the package, read late so a stub can be passed)
    v = getattr(module, "__version__", "")
    v = v.strip() if isinstance(v, str) else ""
    return v if _VERSION.fullmatch(v) else LOCAL


def _key(v: str) -> tuple:
    """The dot-numeric key a comparison sorts by: `0.3.10` after `0.3.9`; anything else ties at zero."""
    return tuple(int(x) for x in _NUMBERS.findall(v))


def read_cache(folder: str) -> Optional[Mapping[str, Any]]:
    """The update cache in the record folder, read like the band reads its own files: a regular file, never through
    a link; None when it is missing, unreadable, or not a JSON object (the version still renders, no line)."""
    from .band import _own_file  # noqa: PLC0415 (the band's own-file read, loaded late to keep the import acyclic)
    try:
        with os.fdopen(_own_file(None, os.path.join(folder, "update.json"), os.O_RDONLY), encoding="utf-8") as f:
            data = json.load(f)
    except Exception:  # noqa: BLE001 (a cache that cannot be read must not stop the version)
        return None
    if not isinstance(data, dict):
        return None
    latest = data.get("latest")
    fixes = data.get("fixes")
    command = data.get("command")
    if not (latest is None or isinstance(latest, str)) or not (fixes is None or isinstance(fixes, str)) \
            or not (command is None or isinstance(command, str)):
        return None
    return data


def hint(have: str, cache: Optional[Mapping[str, Any]]) -> str:
    """The plain line, or "" when nothing newer is known: installed = newest (counterexample 3), no cache, an
    unreadable or lower cached version, or a local build (it cannot be compared). The fixes clause is the cache's
    text verbatim; with none, the line claims no fix (counterexample 5: never invented)."""
    if not cache:
        return ""
    if have == LOCAL:
        return ""
    latest = str(cache.get("latest") or "").strip()
    if not _VERSION.fullmatch(latest) or _key(latest) <= _key(have):
        return ""
    fixes = " ".join(str(cache.get("fixes") or "").split())
    command = str(cache.get("command") or "").strip() or DEFAULT_COMMAND
    out = f"You have {have}. {latest} is out"
    if fixes:
        out += f"; it fixes {fixes}"
    return f"{out}. To update: {command}."


def surfaces(folder: str, module: Any = None) -> Mapping[str, str]:
    """What the three surfaces add for one record folder: its version and, when a newer one is cached, the line."""
    have = installed(module)
    return {"version": have, "update": hint(have, read_cache(folder))}
