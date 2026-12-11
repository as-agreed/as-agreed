"""Which version the person has, and the one plain line that says why to update (ASAG-368).

The version shows where the person already looks: the band (`band.json`, drawn by `hooks/band/register.tsx`), the
Board page header (`band.board_html`), and the first line of the confirm question (`capture.confirm_text`). When a
newer published version is known, one line under it: "You have 0.3.7. 0.3.8 is out; it fixes <what the changelog
says>. To update: <the update commands, the marketplace refresh first>."

Nothing here opens a network connection: that a newer version exists is known only from the local cache
`.as-agreed/update.json` in the record folder (beside `mode.json`), holding `latest`, `fixes` (a row of the newer
version's changelog, verbatim, capped) and `checked_at` (a cache older than 30 days hints nothing). The cache
carries no provenance until the cache-writer card lands, so the update command is never read from it — the line
always names the documented one. Its writer is an explicit, person-run check (the documented update path); with no
cache, or one that cannot be read, the version still renders and no line shows. Stdlib only.
"""
from __future__ import annotations

import datetime
import json
import os
import re
from typing import Any, Mapping, Optional

LOCAL = "local build"
DEFAULT_COMMAND = "python3 -m pip install -U as-agreed"  # ASAG-360's documented terminal line
PLUGIN_COMMAND = "claude plugin update as-agreed"  # the plugin updates in a terminal, never in the chat
MARKETPLACE_COMMAND = "claude plugin marketplace update as-agreed"  # refreshes the marketplace's local copy; run
# before PLUGIN_COMMAND, which alone answers "already at the latest version" and updates nothing (ASAG-434)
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
    if not (latest is None or isinstance(latest, str)) or not (fixes is None or isinstance(fixes, str)):
        return None
    return data


FIXES_CAP = 140  # characters of the cache's fixes text, as the line shows it (security review of ASAG-368, finding 1)
CHECKED_FOR = datetime.timedelta(days=30)  # a cache checked longer ago hints nothing


def _fresh(checked_at: Any) -> bool:
    """Whether the cache may hint: no `checked_at` yet (the cache-writer card is later) is accepted; one that does
    not parse as a time, or that is older than `CHECKED_FOR`, is not (a stale planted cache stops hinting)."""
    if not isinstance(checked_at, str) or not checked_at.strip():
        return True
    try:
        when = datetime.datetime.fromisoformat(checked_at.strip().replace("Z", "+00:00"))
    except ValueError:
        return False
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.timezone.utc)
    return datetime.datetime.now(datetime.timezone.utc) - when <= CHECKED_FOR


def hint(have: str, cache: Optional[Mapping[str, Any]]) -> str:
    """The plain line, or "" when nothing newer is known: installed = newest (counterexample 3), no cache, an
    unreadable or lower cached version, a stale or unparseable `checked_at`, or a local build (it cannot be
    compared). The fixes clause is the cache's text verbatim, capped at `FIXES_CAP`; with none, the line claims no
    fix (counterexample 5: never invented). The command is always the documented one: the cache cannot choose it
    (security review of ASAG-368, finding 1 — the cache carries no provenance until the cache-writer card lands)."""
    if not cache:
        return ""
    if have == LOCAL:
        return ""
    latest = str(cache.get("latest") or "").strip()
    if not _VERSION.fullmatch(latest) or _key(latest) <= _key(have) or not _fresh(cache.get("checked_at")):
        return ""
    fixes = " ".join(str(cache.get("fixes") or "").split())
    if len(fixes) > FIXES_CAP:
        fixes = fixes[: FIXES_CAP - 1].rstrip() + "…"
    out = f"You have {have}. {latest} is out"
    if fixes:
        out += f"; it fixes {fixes}"
    return f"{out}. To update: {DEFAULT_COMMAND}, then {MARKETPLACE_COMMAND}, then {PLUGIN_COMMAND}, " \
           f"all in a terminal."


def terminal_command(args: str) -> str:
    """The command the person runs in their own terminal (Review of ASAG-454, finding 1): a plugin's `bin/` is on
    the Bash tool's path only inside Claude Code, so where the running code ships `bin/as-agreed` the line names
    that file, run by python3 with its real path; a pip copy keeps the plain name, which its install puts on the
    path. No process starts: the plugin root is read from this file's own location."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    shim = os.path.join(root, "bin", "as-agreed")
    if os.path.isfile(shim):
        return f'python3 "{shim}" {args}'.strip()
    return f"as-agreed {args}".strip()


def terminal_version() -> Optional[str]:
    """The version of the as-agreed copy first on PATH, read from its own files (ASAG-360 must 2: two copies on
    one Mac are never silent). The console script names its interpreter on the shebang line; the interpreter's
    prefix (and the script's own prefix) hold the package's `__init__.py`, which names the version. None when the
    command is not on PATH, its shebang names no direct interpreter, or no readable file names a version. No
    process starts and no network opens: the person's own files are read, nothing runs."""
    import glob as _glob
    import shutil
    exe = shutil.which("as-agreed")
    if not exe:
        return None
    try:
        with open(exe, encoding="utf-8", errors="replace") as f:
            shebang = f.readline().strip()
    except OSError:
        return None
    if not shebang.startswith("#!"):
        return None
    tokens = shebang[2:].strip().split()  # the first token names the interpreter whatever else follows (flags)
    if not tokens:
        return None
    # ASAG-360 review, finding 2: the interpreter is the first token after "#!" even alone (a plain pip shebang
    # is one token; a pipx-style script outside its venv is found only through it). An `env` line names no
    # readable interpreter — nothing is guessed from its own prefix.
    interpreter = "" if os.path.basename(tokens[0]) == "env" else tokens[0]
    candidates = [os.path.dirname(os.path.dirname(exe)), os.path.dirname(os.path.dirname(interpreter))]
    mark = re.compile(r"^__version__\s*=\s*['\"]([^'\"]+)['\"]", re.M)
    for prefix in candidates:
        if not prefix:
            continue
        for shape in ("lib", "lib/python3.*", "lib/python"):
            for init in _glob.glob(os.path.join(prefix, shape, "site-packages", "as_agreed", "__init__.py")):
                try:
                    m = mark.search(open(init, encoding="utf-8", errors="replace").read())
                except OSError:
                    continue
                if m and _VERSION.fullmatch(m.group(1).strip()):
                    return m.group(1).strip()
    return None


def align_line(have: str, other: Optional[str], other_label: str = "the terminal's as-agreed") -> str:
    """The one line that names two copies at different versions and how to align them, with the check that reads
    both (Mika's test 3: `as-agreed --version` and the band's version agree). "" when the copies agree, when no
    other copy is found, or when this one is a local build — a developer tree aligns on its own terms, and the
    update hint already stays silent for it."""
    if not other or other == have or have == LOCAL:
        return ""
    return (f"Two copies of As-Agreed disagree: this one is {have}, {other_label} is {other}. Align both in a "
            f"terminal: {MARKETPLACE_COMMAND}, then {PLUGIN_COMMAND} and {DEFAULT_COMMAND}; then as-agreed "
            f"--version and the band's version agree.")


def commands_refusal(have: str, band: Optional[str]) -> str:
    """The align line the shell commands (`show`, `confirm`) refuse with, or "": they refuse only while the
    folder's band was written by a plugin copy newer than this one — a terminal copy older than what the plugin
    ran here would serve older rules under the folder's newest band. A band older than this copy says only that
    the folder has not run under the plugin since the plugin updated (ASAG-360 review, finding 1): refusing
    there would block the first-run confirm in every folder used before an update, on a line following which
    changes nothing — only the plugin's own next run rewrites the band."""
    if not band or have == LOCAL or _key(band) <= _key(have):
        return ""
    return align_line(have, band, "the plugin's copy")


def plugin_version(folder: str) -> Optional[str]:
    """The version the plugin's copy wrote for this folder: the newest band.json under <folder>/runs (the hook
    rewrites it at every checked call, ASAG-368). None when no band.json is readable or names no version — the
    plugin has not run here, so there is nothing to compare against. Reads the folder's own regular files, never
    through a link."""
    newest: Optional[str] = None
    at = 0.0
    try:
        runs = os.path.join(folder, "runs")
        names = os.listdir(runs)
    except OSError:
        return None
    from .band import _own_file
    for name in names:
        path = os.path.join(runs, name, "band.json")
        try:
            if not os.path.isfile(path) or os.path.islink(path) or os.path.getmtime(path) <= at:
                continue
            with os.fdopen(_own_file(None, path, os.O_RDONLY), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        v = data.get("version") if isinstance(data, dict) else None
        if isinstance(v, str) and _VERSION.fullmatch(v.strip()):
            newest, at = v.strip(), os.path.getmtime(path)
    return newest


def surfaces(folder: str, module: Any = None) -> Mapping[str, str]:
    """What the three surfaces add for one record folder: its version, the update line when a newer one is cached,
    and the align line when a second copy of As-Agreed on this machine sits at another version (ASAG-423 item 1:
    two copies are never silent — the band.json field the idle and active bands draw under themselves)."""
    have = installed(module)
    return {"version": have, "update": hint(have, read_cache(folder)),
            "align": align_line(have, terminal_version())}
