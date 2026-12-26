"""The mode switch (0.3.1, ASAG-271): one mode per record, chosen by the person, read by the hook.

What the hook does once code has found a break (a binding term changed or lost); what counts as a break is unchanged:
    proactive  deny the call with the reason and ask the agent to redo the step; after 2 denied tries of
               the same step, Claude Code's `ask`, so the person decides
    ask        Claude Code's `ask` on every break: the person keeps the term or accepts the change
    watch      the default (D-402): allow the call; the break is written to the run's ledger and counted on the band. A
               step that cannot be undone still asks the person when its proof falls short (the hook's `_short`)
A term's own `setting` in the record (hold, ask, record; `setting.py`) overrides the mode for that term.

The mode is `mode.json` beside `record.json`: `{"mode": "<word>"}`. No file, or one that cannot be read or names no
known mode: Watch (D-402; the examples carry `mode.json` set to Proactive, so they show a stop). A folder with no
record yet keeps the person's switch in its own `.as-agreed/mode.json`, read by the record drafted there (ASAG-326),
and the hook refuses the agent's switch there too. Only the person
changes it, with `/as-agreed <mode>` or a click on the band in Claude Code (both
run `as-agreed mode`, `hooks/band/register.tsx`), or by running `as-agreed mode <word>` in their own terminal. The
hook refuses an agent's file tool aimed at `mode.json` and a shell call that runs the switch or writes that file
(`agent_switches`); naming the file without writing it — a copy to a backup — is not a switch (ASAG-549); as for
confirm, a command built at run time is not seen.
Stdlib only; nothing here opens a network connection.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, Optional, Tuple

__all__ = ["MODES", "DEFAULT", "CAP", "FILE", "LABELS", "NAMES", "HELP", "help_text", "read", "write", "next_of",
           "agent_switches", "cli", "stage", "stage_state"]

MODES = ("proactive", "ask", "watch")  # the band's click cycles in this order
DEFAULT = "watch"
CAP = 2  # Proactive's denied tries of one step before the person is asked
FILE = "mode.json"
NAMES = {"proactive": "Proactive", "ask": "Ask me", "watch": "Watch"}
LABELS = {"proactive": "Proactive · fixes breaks", "ask": "Ask me · you decide each break",
          "watch": "Watch · nothing stopped"}

ONLY_THE_PERSON = "as-agreed: only the person changes the mode, with /as-agreed <mode> or the band."
WATCH_ON = ("as-agreed: Watch is on. Changes are not stopped; they are counted on the band and shown on the Board. "
            "A step that cannot be undone, such as a payment, still asks you when its proof falls short.")


def read(folder: str) -> str:
    """The record's mode; Watch when none is set or the file cannot be read (D-402)."""
    try:
        with open(os.path.join(folder, FILE), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return DEFAULT
    m = data.get("mode") if isinstance(data, dict) else None
    return m if m in MODES else DEFAULT


def write(folder: str, mode: str) -> None:
    """The person's switch: written whole under a new name, then moved in place, never through a link."""
    if mode not in MODES:
        raise ValueError(f"the mode is one of {', '.join(MODES)}, not {mode!r}")
    tmp = os.path.join(folder, f".{FILE}.{os.urandom(8).hex()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps({"mode": mode}) + "\n")
        os.replace(tmp, os.path.join(folder, FILE))
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def next_of(mode: str) -> str:
    return MODES[(MODES.index(mode) + 1) % len(MODES)] if mode in MODES else DEFAULT


# The switch run from a shell: `as-agreed mode <word>`, `-m as_agreed mode --next`, and any code that imports this
# module's writer. A bare `as-agreed mode` only prints the mode and is not refused.
_SWITCH = re.compile(r"(?:as-agreed|as_agreed(?:\.__main__)?)['\"]?(?:\s+-\S+)*\s+['\"]?mode['\"]?\s+['\"]?"
                     r"(?:proactive|ask|watch|--next)\b"
                     r"|as_agreed\.mode|from\s+as_agreed\s+import\s+(?:[\w\s,]*\b)?mode\b")


def agent_switches(tool_input: Any, folder: Optional[str] = None, named: str = FILE, root: str = "") -> bool:
    """A shell call whose text runs the switch, or writes the mode file: a write target that, resolved against
    the call's own working folder (`root`, the event's cwd — ASAG-549 send-back finding 1), is the record's
    `mode.json` (a `cd .as-agreed` prefix resolved; ASAG-549 — a copy that only names mode.json, or writes a
    same-named file elsewhere, no longer reads as a switch), or, when the targets cannot be read (an
    interpreter, a script), a command whose own text names the file inside the record's folder
    (`.as-agreed/mode.json`, or the file alone after the folder is named). Its words are read with the quotes
    the shell removes, so `as-agreed  mode  'watch'` and `mode.js""on` are seen; a command built at run time is
    not (as for confirm). `named` is what a call must name: in a folder with no record, `.as-agreed/mode.json`,
    so a project's own file called mode.json is not refused (ASAG-326)."""
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str):
        return False
    plain = re.sub(r"\s+", " ", command.replace("'", " ").replace('"', " ").replace("\\", ""))
    if _SWITCH.search(command) or _SWITCH.search(plain):
        return True
    from .hook import _bash_write_analysis, _fold, _reaches, _resolve_write  # no import cycle at run time
    targets, unknown, _cwd = _bash_write_analysis(command, deletes=True)
    file = os.path.basename(str(named)) or FILE
    where = os.path.join(str(folder), file) if folder else os.path.join(".as-agreed", file)
    for t in targets:
        p = t if os.path.isabs(t) or not root else _resolve_write(root, t)
        if _reaches(p, where, inside=False):
            return True
    if unknown:
        tokens = [t.replace("'", "").replace('"', "").replace("`", "").casefold() for t in command.split()]
        return any(file.casefold() in t for t in tokens) and (
            any(".as-agreed" in t for t in tokens) or any(_fold(os.path.normpath(where)) in t for t in tokens))
    return False


HELP = ("  /as-agreed watch       Watch: shows and counts each break, stops nothing.",
        "  /as-agreed ask         Ask me: asks you at each break.",
        "  /as-agreed proactive   Proactive: stops the step and has the agent redo it, then asks you after 2 tries.",
        "Switch: type one of these lines, or click the mode on the band. Only you switch it, never the agent.",
        "Board: the Board button on the band, from the first screen.",
        "Statement: run `python3 <installPath>/bin/as-agreed statement <folder>` in your terminal; it writes the Statement page.")
NO_RECORD_YET = "No record in this folder yet. The mode you pick is kept for the record drafted here."


def help_text(now: str, recorded: bool = True) -> str:
    """`/as-agreed` alone (ASAG-326): the version, the mode, the three modes, how to switch, Board and the Statement."""
    from . import __version__
    lines = [f"As-Agreed {__version__}. Mode: {NAMES.get(now, NAMES[DEFAULT])}."]
    return "\n".join(lines + ([] if recorded else [NO_RECORD_YET]) + list(HELP))


def _project_folder(start: str) -> str:
    """A folder with no record yet (ASAG-326): its own `.as-agreed/`, where the record will be drafted, made for the
    person (only they can read it) when missing; one that is a link or not a folder is refused, never written through."""
    from .locate import FOLDER
    folder = os.path.join(start, FOLDER)
    try:
        os.mkdir(folder, 0o700)
    except FileExistsError:
        pass
    if os.path.islink(folder) or not os.path.isdir(folder):
        raise ValueError(f"{folder} is not a plain folder; nothing changed")
    return folder


def cli(word: Optional[str], cycle: bool, project: Optional[str]) -> Tuple[int, str]:
    """`as-agreed mode [proactive|ask|watch] [--next] [--project <dir>]`: no word prints the help; a word, or `--next`
    (the band's click), sets the mode of the record the hook finds from `project`. With no record yet, the project
    folder's own `.as-agreed/mode.json` is set, and the record drafted there later runs in it (ASAG-326)."""
    from .locate import locate
    start = os.path.abspath(project or os.getcwd())
    found = locate(start)
    if found.error:
        return 2, str(found.error)
    recorded = found.how != "none" and bool(found.folder)
    if word is None and not cycle:
        from .locate import FOLDER
        return 0, help_text(read(str(found.folder) if recorded else os.path.join(start, FOLDER)), recorded)
    try:
        folder = str(found.folder) if recorded else _project_folder(start)
    except ValueError as e:
        return 2, str(e)
    now = read(folder)
    new = next_of(now) if cycle else str(word).strip().lower()
    if new not in MODES:
        return 2, f"the mode is one of proactive, ask or watch, not {word!r}; nothing changed"
    write(folder, new)
    if not recorded:
        return 0, f"as-agreed: mode is now {NAMES[new]}. It is kept for the record drafted in this folder."
    out = [f"as-agreed: mode is now {NAMES[new]}. It applies from the next call. Terms with their own setting keep it."]
    if new == "watch" and now != "watch":
        out.append(WATCH_ON)
    return 0, "\n".join(out)


STAGES = ("none", "received", "drafted", "recorded")


def _confirmed(folder: str) -> Optional[bool]:
    """Whether `folder/record.json` names who confirmed it; None when there is no record there it can read."""
    try:
        with open(os.path.join(folder, "record.json"), encoding="utf-8") as f:
            rec = json.load(f)
    except (OSError, ValueError):
        return None
    by = rec.get("confirmed_by") if isinstance(rec, dict) else None
    return isinstance(by, str) and bool(by.strip())


def stage(project: str) -> str:
    """What the band's idle line says (ASAG-326): `recorded` once a confirmed record is found from `project`;
    `drafted` while a record there waits for the person's Allow; `received` when the person's approved ledger (outside
    the project, `approved.py`) holds a prompt for this folder; `none` before anything was said."""
    from . import approved
    from .locate import FOLDER, locate
    start = os.path.abspath(project)
    try:
        found = locate(start)
    except Exception:  # noqa: BLE001 (the band only shows; a lookup that fails reads as nothing said)
        found = None
    folders = [str(found.folder)] if found is not None and found.folder and not found.error else []
    for folder in folders + [os.path.join(start, FOLDER)]:
        done = _confirmed(folder)
        if done is not None:
            return "recorded" if done and os.path.isfile(os.path.join(folder, "binding.json")) else "drafted"
    return "received" if approved.load(start) else "none"


def labels(mode: str, redone: int) -> Dict[str, Any]:
    """The band's mode labels: the mode in text; `redone N` while Proactive is fixing, and past its cap
    `sent back N times` — the loop now waits on the person, in words (ASAG-371)."""
    out = [LABELS.get(mode, LABELS[DEFAULT])]
    if redone > 0:
        out.append(f"redone {redone}" if redone <= CAP else f"sent back {redone} times")
    return {"mode": mode if mode in MODES else DEFAULT, "labels_mode": out, "redone": redone}


def last_run(record_folder: str) -> Optional[Dict[str, Any]]:
    """The newest run's tally under `<record folder>/runs` (ASAG-423 fix run 2, item 5 — slice item 8): a new
    session in a folder whose order closed reads it from the one stage call, and the band shows "last run: …"
    instead of only the mode. Reads each `band.json` as the run's own regular file, never through a link; None
    when none can be read, or the newest one names no labels. File reads only, no process, no network."""
    from .band import _own_file
    newest: Optional[Dict[str, Any]] = None
    at = 0.0
    try:
        runs = os.path.join(record_folder, "runs")
        names = os.listdir(runs)
    except OSError:
        return None
    for name in names:
        path = os.path.join(runs, name, "band.json")
        try:
            if not os.path.isfile(path) or os.path.islink(path) or os.path.getmtime(path) <= at:
                continue
            with os.fdopen(_own_file(None, path, os.O_RDONLY), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        labels = data.get("labels") if isinstance(data, dict) else None
        if isinstance(labels, list) and labels and all(isinstance(x, str) for x in labels):
            why = data.get("why")
            # the run's own folder (review round 3, finding 3): the Board click opens the ledger where the
            # record actually lives, never the project root's guess
            newest = {"run": name, "labels": labels, "why": why if isinstance(why, str) else "",
                      "folder": record_folder}
            at = os.path.getmtime(path)
    return newest


def stage_state(project: str) -> Dict[str, Any]:
    """`mode --stage --json` (ASAG-423 item 1): the stage, the align line that names a second copy of
    As-Agreed at another version ("" when the copies agree, or none is found), and — when this folder's runs
    hold one — the newest run's tally (fix run 2, item 5). File reads only, no process, no network — the band
    answers "on, which version, and what did the last run do" from the one library call it already makes."""
    from . import version
    out: Dict[str, Any] = {"stage": stage(project),
                           "update": version.align_line(version.installed(), version.terminal_version())}
    from .locate import FOLDER, locate
    try:
        found = locate(os.path.abspath(project or os.getcwd()))
    except Exception:  # noqa: BLE001 (the band only shows; a lookup that fails reads as nothing said)
        found = None
    folders = [str(found.folder)] if found is not None and found.folder and not found.error else []
    for folder in folders + [os.path.join(os.path.abspath(project or os.getcwd()), FOLDER)]:
        last = last_run(folder)
        if last:
            out["last"] = last
            break
    return out
