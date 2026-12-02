"""The mode switch (0.3.1, ASAG-271): one mode per record, chosen by the person, read by the hook.

What the hook does once code has found a break (a binding term changed or lost); what counts as a break is unchanged:
    proactive  deny the call with the reason and ask the agent to redo the step; after 2 denied tries of
               the same step, Claude Code's `ask`, so the person decides
    ask        Claude Code's `ask` on every break: the person keeps the term or accepts the change
    watch      the default (D-402): allow the call; the break is written to the run's ledger and counted on the band. A
               step that cannot be undone still asks the person when its proof falls short (the hook's `_short`)
A term's own `setting` in the record (hold, ask, record; `setting.py`) overrides the mode for that term.

The mode is `mode.json` beside `record.json`: `{"mode": "<word>"}`. No file, or one that cannot be read or names no
known mode: Watch (D-402; the examples carry `mode.json` set to Proactive, so they show a stop). Only the person
changes it, with `/as-agreed <mode>` or a click on the band in Claude Code (both
run `as-agreed mode`, `hooks/band/register.tsx`), or by running `as-agreed mode <word>` in their own terminal. The
hook refuses an agent's file tool aimed at `mode.json` and a shell call whose text runs the switch or names the file
(`agent_switches`); as for confirm, a command built at run time is not seen.
Stdlib only; nothing here opens a network connection.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, Optional, Tuple

__all__ = ["MODES", "DEFAULT", "CAP", "FILE", "LABELS", "NAMES", "read", "write", "next_of", "agent_switches", "cli"]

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


def agent_switches(tool_input: Any, folder: Optional[str] = None) -> bool:
    """A shell call whose text runs the switch, or names the mode file anywhere (a call made after `cd .as-agreed` names
    the file alone). Its words are read with the quotes the shell removes, so `as-agreed  mode  'watch'` and
    `mode.js""on` are seen; a command built at run time, or a pattern such as `mode.j*`, is not (as for confirm).
    `folder` is kept for callers; the file's name alone decides."""
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str):
        return False
    plain = re.sub(r"\s+", " ", command.replace("'", " ").replace('"', " ").replace("\\", ""))
    if _SWITCH.search(command) or _SWITCH.search(plain):
        return True
    return FILE in re.sub(r"['\"\\]", "", command)


def cli(word: Optional[str], cycle: bool, project: Optional[str]) -> Tuple[int, str]:
    """`as-agreed mode [proactive|ask|watch] [--next] [--project <dir>]`: no word prints the mode and the three
    choices; a word, or `--next` (the band's click), sets it. The record is the one the hook finds from `project`."""
    from .locate import locate
    found = locate(os.path.abspath(project or os.getcwd()))
    if found.how == "none" or found.error or not found.folder:
        return 2, (f"no record found from {project or os.getcwd()}" if not found.error else str(found.error))
    folder = str(found.folder)
    now = read(folder)
    if word is None and not cycle:
        lines = [f"as-agreed: mode is {NAMES[now]}. Choose with /as-agreed watch, ask or proactive:"]
        lines += [f"  {m:<10} {LABELS[m]}" for m in MODES]
        return 0, "\n".join(lines)
    new = next_of(now) if cycle else str(word).strip().lower()
    if new not in MODES:
        return 2, f"the mode is one of proactive, ask or watch, not {word!r}; nothing changed"
    write(folder, new)
    out = [f"as-agreed: mode is now {NAMES[new]}. It applies from the next call. Terms with their own setting keep it."]
    if new == "watch" and now != "watch":
        out.append(WATCH_ON)
    return 0, "\n".join(out)


def labels(mode: str, redone: int) -> Dict[str, Any]:
    """The band's mode labels: the mode in text, and `redone N` when Proactive sent the agent back at least once."""
    out = [LABELS.get(mode, LABELS[DEFAULT])]
    if redone > 0:
        out.append(f"redone {redone}")
    return {"mode": mode if mode in MODES else DEFAULT, "labels_mode": out, "redone": redone}
