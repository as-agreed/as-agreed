"""`as-agreed hook`: the agent plugin's check before a step takes effect (0.1.0; the record's lookup 0.1.1).

Claude Code runs it before each tool call (PreToolUse) and passes the call as JSON on stdin. The record is two files
in one folder: `record.json`, the agreed record, and `binding.json`, which tool calls are steps and what each owes.
The folder is the project's `.as-agreed/`, or, for an agent started in a throwaway folder (a Multica task folder, CI,
a cloud workdir), the one `AS_AGREED_RECORD` or a `.as-agreed-record` pointer names (`locate.py`). A named folder that
is missing or cannot be read denies every call, with the reason. The two files:

    record.json   {"order": "...", "commitments": [...], "confirmed_by": "<who confirmed it>", "confirmed_at": "..."}
    binding.json  {"steps": [{"tool": "Write", "path": "*/outbox/*.json", "json": "content",
                              "binding": {"serves": ["pay"], "kind": "takes_effect", "author": "finance"}}],
                   "baseline_minutes": null}

`tool` matches the tool's name (shell-style patterns allowed); `path`, when given, matches the call's file path made
absolute and normalised (a relative pattern is read from the project folder, ASAG-438); `json`, when given, names the
input field that holds the step's output as a JSON string;
otherwise the tool's input is the output. A call that runs a command (`python3 pay.py work/instruction.json`) is
checked on the JSON files it names under the project; a value they do not hold reads unchecked, never lost
(ASAG-338). A call no step names is not checked.

A step is denied when a term changed or a binding term is lost (decided by code), when the record is not confirmed,
or when the check cannot run; what code cannot decide passes. Proof below the agreed grade of an owed criterion asks
the person where the step takes effect (it cannot be undone), in every mode, unless the term's own setting says
otherwise (ASAG-292); a file write under the project root, links resolved, can be undone, so there it is written on
the receipt (ASAG-341). A record's check on an owed criterion is measured before the call: a value outside the record
is a loss, decided as any other; a count with a `max` already at it reads lost at the step that takes effect; a check
on the file the call writes is measured after it, at the next bound call and at the end (ASAG-341). A file tool may
not set `confirmed_by`, `confirmed_at`,
`confirmed_sha256` or `binding_sha256`: the person writes them, by running `as-agreed confirm` in their own terminal
(`capture.py`), by Allow in Claude Code's dialog (0.3.2: while the record is not confirmed, a bound call that keeps
the terms, or the agent's `as-agreed show`, gets an "ask" with the show text, and the PostToolUse event of that
same call, by its tool_use_id, writes the confirm if the two files are still the bytes shown; a call that breaks a
term is refused, not asked; the guard is that the agent cannot know a call's id before it is made), or, as in 0.1.0 to 0.1.2, `confirmed_by` by hand; a file tool is judged on the record it would leave.
An agent's call whose text runs confirm is denied (not one that builds the command at run time). After a
confirm that wrote the two hashes, while `record.json` or `binding.json` no longer matches its hash, whoever changed
it, the next call, bound or not, asks the person again with what changed shown first (ASAG-318; the confirm keeps a copy,
`confirmed-copy.json`, read only when its hashes match), and a call that cannot ask is denied, until the person
confirms again. Once confirmed, file tools may not change `record.json` or
`binding.json`, and, for a record found
through the variable or a pointer, may not write a pointer in the start folder or a parent, or the start folder's
`.as-agreed/` files, which the lookup reads first. While either file is unreadable, file tools may still repair it.
Each checked call is logged to `hook.jsonl` in the record's folder by tool, decision and the unit, field and class of
what was held; never a value of the call. The check's rows, values included, go to `runs/<session>/ledger.jsonl`
beside the record, with the band's `band.json` and the Board page `board.html` (`band.py`); `runs/` holds a
`.gitignore`, so they stay out of commits, and nothing in it is sent anywhere. Nothing here opens a network connection.
"""
from __future__ import annotations

import datetime
import fnmatch
import json
import os
import re
import sys
import time
import unicodedata
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from . import headless, mode, secure
from .version import terminal_command
from .capture import CONFIRM_FIELDS, engine_view, runs_confirm, runs_show, shows_alone, stale
from .locate import ENV, FOLDER, POINTER, Located, locate, parents
from .receipt import delivery_of

FILES = ("record.json", "binding.json")
WRITE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
# ASAG-496 (X88, H80): read-only tools, counted apart — every run has unlisted reads, so they never name an
# "outside the checked list" line; anything else that runs through a tool no step lists is named on the receipt.
# ASAG-506 (X94): the comparison is casefolded — another harness spells its own read-only tools "read", and the
# exemption is about what the call does, not the case of its name
READ_ONLY_TOOLS = ("read", "glob", "grep")
HOOK_LOG = "hook.jsonl"


def _is_read_only(tool: str) -> bool:
    """A read-only tool under any harness's spelling of its name (ASAG-506, X94: the exemption is about what the
    call does — reading — not the case of its name)."""
    return str(tool).casefold().strip() in READ_ONLY_TOOLS


# ASAG-506 security round 1 (finding 2): a shell call is read fail-closed. A command whose write targets
# code can parse (a redirect, a write utility's argument) records them; anything else — an interpreter, a
# script, a command not on either list, a target built from a variable — records the unknown marker, so the
# close can never count a file the session may have written as the party's. Under-reading was the unsafe
# direction; over-reading only turns a log into the session's own.
UNKNOWN_BASH_WRITE = "?"
_SHELL_SAFE = ("grep", "egrep", "fgrep", "rg", "cat", "more", "less", "head", "tail", "wc", "ls", "echo",
               "printf", "stat", "file", "diff", "sort", "uniq", "cut", "column", "pwd", "which",
               "type", "whoami", "date", "true", "false", "test", "basename", "dirname", "readlink", "du",
               "df", "ps", "id", "groups", "hostname", "uname", "tty", "sleep")
_SHELL_PREFIXES = ("env", "nohup", "nice", "time")  # runners: the command they run decides (security r2)
_SHELL_RUNNERS = ("sh", "bash", "zsh", "dash", "ksh")  # a nested shell: its quoted -c argument decides (ASAG-549)
_SHELL_WRITES = ("rm", "cp", "mv", "touch", "truncate", "install", "tee", "dd", "sed")


def _resolve_write(cwd: str, target: str) -> str:
    """A write target as the consumer reads it: absolute as it stands, relative joined to the folder a plain
    `cd` prefix reached (a `cd X && > f` writes X/f, and the close's endswith match must see it)."""
    if os.path.isabs(target):
        return target
    return os.path.normpath(os.path.join(cwd, target)) if cwd else target


def _bash_write_analysis(command: str, deletes: bool = False, depth: int = 0) -> Tuple[List[str], bool, str]:
    """(write targets, unknown?, the folder a plain `cd` prefix reached) for one shell command, read as the
    shell would: segments split on ;, |, &&, || and newlines (security round 2); a redirect's target (`>`,
    `>>`, `>|`, `n>`) whatever the command is; the write utilities' target arguments; a plain `cd` or `pushd`
    prefix resolving later relative targets (ASAG-549 send-back, finding 2: pushd moves the shell the same
    way); a prefix runner (env, nohup, nice, time) skipped to the command it runs; a nested shell's quoted
    `-c` argument read once by this same parser (finding 2: `sh -c 'cd .as-agreed && rm *'`), never deeper;
    a command substitution ($(), backticks) or find's write flags (-delete, -exec, -fprint*) marking the
    segment unknown. `deletes` (ASAG-549) also reads `mv`'s sources: moving a file out of a folder
    erases it there, so the guard on the record's folder sees them. `unknown` says the targets cannot be
    decided — an interpreter's code, a script, a variable-built or unparsable target — and the caller fails
    closed on it. A command that builds its text at run time is still not seen (the registered limit)."""
    out: List[str] = []
    unknown = False
    cwd = ""
    if depth == 0:
        # finding 2, the nested shell: the quoted argument after `sh|bash|zsh|dash|ksh -c` is itself a command
        # (it may hold `&&` and `;` inside the quotes, so it is read from the whole command, before the
        # segment split cuts through it). One recursion of this same parser; its targets come back resolved
        # against its own `cd`s (a nested cd never moves the outer shell, so its tracked folder is not
        # carried out); its unknown marks the whole call. A heredoc whose body holds such a line as text is
        # read the same way — the conservative side of the registered limit.
        for m in re.finditer(r"(?:^|[\s;&|])(?:" + "|".join(_SHELL_RUNNERS) + r")\s+(?:-\S+\s+)*?-c\s+"
                             r"(['\"])(.+?)\1", command, re.I | re.S):
            t2, u2, _c2 = _bash_write_analysis(m.group(2), deletes, depth + 1)
            out.extend(t2)
            unknown = unknown or u2
    # `>|` (the clobber redirect) is not a pipe: its target belongs to the same segment. A newline separates
    # commands exactly as ; does (security round 2: `echo ok\nrm <log>` erased the log undenied).
    for seg in re.split(r"\s*(?:&&|\|\||(?<!>)[|]|[;&\n])\s*", command):
        if "$(" in seg or "`" in seg:
            unknown = True  # a command substitution runs code whose writes this reading cannot see
        tokens = seg.split()
        if not tokens:
            continue
        bare = [t.strip("\"'`(){};") for t in tokens]
        while bare and bare[0].rsplit("/", 1)[-1].casefold() in _SHELL_PREFIXES:
            bare = bare[1:]  # env/nohup/nice/time only run the next command; that command decides
        if not bare:
            unknown = True  # a runner with nothing after it: nothing to read
            continue
        base = bare[0].rsplit("/", 1)[-1].casefold()
        if base == "find":
            # find's own flags write and delete (-delete, -exec, -fprint*): this reading cannot tell what
            # they touch, so the segment reads unknown (security round 2)
            if any(t in ("-delete", "-exec", "-execdir", "-ok", "-okdir") or t.startswith(
                    ("-fprint", "-fprintf", "-fls")) for t in tokens):
                unknown = True
            continue
        if base in ("cd", "pushd"):
            if len(bare) < 2 or "$" in bare[1] or "*" in bare[1] or "?" in bare[1]:
                unknown = True  # the call went to a folder code cannot read
            else:
                cwd = bare[1] if os.path.isabs(bare[1]) else os.path.normpath(os.path.join(cwd, bare[1]))
            continue
        for m in re.finditer(r">{1,2}\|?\s*(\S+)", seg):
            target = m.group(1).strip("\"'`")
            if target.startswith("&"):
                continue  # an fd redirect (2>&1) writes no file
            if not target or "$" in target or "*" in target or "?" in target:
                unknown = True  # a target built at run time or globbed into place
            else:
                out.append(_resolve_write(cwd, target))
        if base in _SHELL_WRITES:
            args = [t for t in bare[1:] if not t.startswith("-")]
            if base == "dd":
                out.extend(t[3:] for t in bare[1:] if t.startswith("of=") and len(t) > 3 and "$" not in t)
                if any(t.startswith("of=") and (len(t) == 3 or "$" in t) for t in bare[1:]):
                    unknown = True
                continue
            if base == "sed":
                if not any(t == "-i" or t.startswith("-i") for t in bare[1:]):
                    continue  # sed without -i writes nothing
                # the script is the first non-option argument carrying the s/// shape, every argument after
                # it a target (security round 2: `sed -i s/a/b/ f1 f2` writes both); a shape this reading
                # cannot split marks the whole segment unknown rather than guessing which arguments write
                script_seen, targets = False, []
                for t in bare[1:]:
                    if t.startswith("-"):
                        continue
                    if not script_seen and "/" in t and not t.endswith("/"):
                        script_seen = True
                        continue
                    targets.append(t)
                if not script_seen or not targets:
                    unknown = True
                args = targets
            if base in ("cp", "install") and args:
                args = [args[-1]]  # the destination writes; the sources do not
            if base == "mv" and args:
                # mv erases its sources where they lie (ASAG-549): the guard reads them with `deletes`;
                # the authorship side keeps reading the destination alone, as 0.4.6 did
                sources, args = (args[:-1], [args[-1]]) if deletes else ([], [args[-1]])
                for t in sources:
                    if not t or "$" in t:
                        unknown = True
                    else:
                        out.append(_resolve_write(cwd, t))
            for t in args:
                if not t or "$" in t:
                    unknown = True
                else:
                    out.append(_resolve_write(cwd, t))
        elif base not in _SHELL_SAFE:
            unknown = True  # a command whose writes code cannot read: an interpreter, a script, anything else
    return out, unknown, cwd


def _bash_write_paths(tool_input: Dict[str, Any]) -> List[str]:
    """ASAG-506 (X95, C3/C3b; security round 1, finding 2): the paths a shell call would write, read from its
    text with the quotes kept — a redirect's target, the write utilities' arguments, a `cd` prefix resolved.
    A command whose targets cannot be decided carries the unknown marker, so the close fails closed: a file
    the session may have written never counts as the party's. Read-only uses (grep, cat, a plain echo) name
    no target and carry no marker."""
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str):
        return []
    targets, unknown, _ = _bash_write_analysis(command)
    return targets + ([UNKNOWN_BASH_WRITE] if unknown else [])


def _could_name_log(token: str, names: Tuple[str, ...]) -> bool:
    """True when one word could name the hook's own log: the exact name under any case (a case-insensitive
    disk), a quote-split spelling (`'hook'.jsonl`), or a closed glob whose nonempty literal parts the log's
    name holds in order (hook.j*, *.jsonl, h?ok.jsonl). ASAG-549: a word of only glob characters (`*`, `?`,
    `[`) names nothing — an empty literal part matched everything, and with the write targets unreadable
    (git, a loop, a heredoc) any bare sign refused the call — and an unclosed `[` is literal text, as the
    shell reads it. Used only where the command's own text names the record's folder, so the latitude here
    cannot refuse a call that stays outside it."""
    t = token.replace("'", "").replace('"', "").replace("`", "").casefold()
    if not t:
        return False
    for name in names:
        if name in t:
            return True
        if "*" in t or "?" in t or "[" in t:
            if "[" in t and "]" not in t:
                continue  # an unclosed character class is a literal word, not a glob
            parts = [p for p in re.split(r"[*?\[]", t) if p]
            if not parts:
                continue  # a bare wildcard: no literal part, so it names no file
            pos, ok = 0, True
            for part in parts:
                i = name.find(part, pos)
                if i < 0:
                    ok = False
                    break
                pos = i + len(part)
            if ok:
                return True
    return False


def _shell_match(pattern: str, name: str) -> bool:
    """One path component: `pattern` matches `name` as the shell reads a glob — `*`, `?` and a closed
    `[...]` class (fnmatch; both sides already casefolded for the disk). A name that starts with a dot is
    matched only by a pattern whose first character is the literal dot: a bare wildcard outside the record's
    folder never reaches a dot-folder or a dot-file (ASAG-549; `rm *` and `rm *.jsonl` in the project stay
    free, `.as-agree*`, `.*` and `.as-agreed/...` reach)."""
    if not pattern or not name:
        return False
    if name.startswith(".") and not pattern.startswith("."):
        return False
    return fnmatch.fnmatchcase(name, pattern)


def _reaches(target: str, path: str, inside: bool = True) -> bool:
    """True when `target`, read as a shell glob, could be `path` itself (`inside=False`) or anything in it
    (`inside=True`, the record's folder: its log, its mode file, its runs): the components match in order with
    `_shell_match`, case folded; a target with fewer components (the parent alone) never reaches; one with
    more writes inside. Lexical only — a `..` that leaves the folder through a link is the registered limit,
    as it was in 0.4.6."""
    if not target or not path:
        return False
    strip = lambda c: c.replace("'", "").replace('"', "")  # a quote-split spelling is the same name
    tcomps = [c for c in (strip(c) for c in os.path.normpath(_fold(target)).split("/")) if c not in ("", ".")]
    pcomps = [c for c in (strip(c) for c in os.path.normpath(_fold(path)).split("/")) if c not in ("", ".")]
    if not tcomps or not pcomps or len(tcomps) < len(pcomps):
        return False
    if not inside and len(tcomps) != len(pcomps):
        return False
    return all(_shell_match(t, p) for t, p in zip(tcomps, pcomps))


# ASAG-549 review send-back: a `find` deletes through its own flags, so its start paths and its expression are
# read for the folder rule. The expression primaries end the start paths; the options before them are skipped.
_FIND_EXPR = {"-name", "-iname", "-path", "-ipath", "-regex", "-iregex", "-type", "-delete", "-exec",
              "-execdir", "-ok", "-okdir", "-fprint", "-fprintf", "-fls", "-print", "-print0", "-printf",
              "-prune", "-quit", "-maxdepth", "-mindepth", "-depth", "-newer", "-newermt", "-size",
              "-mtime", "-ctime", "-atime", "-perm", "-user", "-group", "-links", "-inum", "-empty",
              "-not", "-and", "-or", "-true", "-false", "-xdev", "-mount", "-follow", "-w", "-warn"}
_FIND_NAMES = ("-name", "-iname", "-path", "-ipath", "-regex", "-iregex")
_FIND_DELETES = ("-delete",)
_FIND_EXEC = ("-exec", "-execdir", "-ok", "-okdir")


def _find_deletes_reaching(command: str, folder: str, call_cwd: str,
                            names: Tuple[str, ...]) -> bool:
    """A `find` that deletes (`-delete`, or `-exec`/`-execdir`/`-ok`/`-okdir` running rm or mv) refuses when one
    of its start paths, resolved against the call's own working folder, is the record's folder or lies inside
    it, or when a start path that holds the folder comes with an expression that names the log — the card's
    rule is either one ("it names hook.jsonl, or writes or deletes in `.as-agreed/`"), and the narrowed token
    test had let `find . -name hook.jsonl -delete` through. A find that only reads stays free, and a delete
    from the root whose expression names nothing of the log (`find . -name '*.py' -delete`) joins `rm -rf .`
    as the named limit: a broad erase from the start, seen only by what it names. The nested `-c` arguments
    are read one level deep, as the write analysis reads them."""
    for text in [command] + [m.group(2) for m in re.finditer(
            r"(?:^|[\s;&|])(?:" + "|".join(_SHELL_RUNNERS) + r")\s+(?:-\S+\s+)*?-c\s+(['\"])(.+?)\1",
            command, re.I | re.S)]:
        for seg in re.split(r"\s*(?:&&|\|\||(?<!>)[|]|[;&\n])\s*", text):
            tokens = seg.split()
            if not tokens or tokens[0].rsplit("/", 1)[-1].casefold() != "find":
                continue
            args = [t.strip("\"'`(){};") for t in tokens[1:]]
            starts: List[str] = []
            names_the_log = deleting = expr_seen = False
            for i, t in enumerate(args):
                if not expr_seen and t in _FIND_EXPR:
                    expr_seen = True
                if not expr_seen:
                    if t and not t.startswith("-"):
                        starts.append(t)
                    continue
                if t in _FIND_DELETES:
                    deleting = True
                elif t in _FIND_EXEC and i + 1 < len(args) and args[i + 1].rsplit("/", 1)[
                        -1].casefold() in ("rm", "mv"):
                    deleting = True
                elif t in _FIND_NAMES and i + 1 < len(args) and _could_name_log(args[i + 1], names):
                    names_the_log = True
            if not deleting:
                continue
            for s in starts or ["."]:
                p = s if os.path.isabs(s) or not call_cwd else _resolve_write(call_cwd, s)
                if _reaches(p, folder) or (names_the_log and _reaches(folder, p)):
                    return True
    return False


def _names_hook_log(tool: str, tool_input: Dict[str, Any], folder: str = "", call_cwd: str = "") -> bool:
    """ASAG-549, on ASAG-506's guard (X94, B3b): a shell call is denied when it really reaches the record's
    folder — it writes or deletes there, in any case, quote-split or globbed (`rm .as-agreed/hook.jsonl`,
    `rm .as-agreed/*`, `cd .as-agreed && rm *`, `mv` of anything out of it, a `$VAR` head whose literal tail
    is a path into it) — or when its write targets cannot be read (an interpreter, a script, a loop, a
    heredoc) and its own text names the log inside that folder. Everything else runs: a bare wildcard
    outside the folder is never a reason (`git add *`, `rm *`, a Markdown heredoc), and a call whose writes
    stay unreadable without naming the log passes and keeps its `?` marker, so the close still never counts a
    file the session may have written as the party's — the doubt is noted on the receipt, not stopped. A
    read-only use (grep, cat) is not denied. `call_cwd` is the event's own working folder (security send-back,
    finding 1: a session in a subfolder reaches the folder through `..`), validated by the caller. The
    registered limits stand: a command that assembles its path at run time is not seen; a `..` that leaves
    the folder through a link is read lexically."""
    if tool.casefold() != "bash":
        return False
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str) or not folder:
        return False
    names = tuple(n.casefold() for n in (HOOK_LOG, os.path.join(FOLDER, HOOK_LOG),
                                         os.path.join(folder, HOOK_LOG)) if n)
    targets, unknown, cwd = _bash_write_analysis(command, deletes=True)
    for t in targets:
        p = t if os.path.isabs(t) or not call_cwd else _resolve_write(call_cwd, t)
        if _reaches(p, folder):
            return True
    if _find_deletes_reaching(command, folder, call_cwd, names):  # review send-back: find deletes by its flags
        return True
    if unknown:  # the writes cannot be read: deny only when the text names the log inside the folder
        tokens = [t.strip("\"'`(){};") for t in command.split()]
        folded = [t.replace("'", "").replace('"', "").replace("`", "").casefold() for t in tokens]
        there = any(FOLDER.casefold() in t for t in folded) or any(
            _fold(os.path.normpath(folder)) in t for t in folded) or bool(
            cwd and _reaches(_resolve_write(call_cwd, cwd) if call_cwd and not os.path.isabs(cwd) else cwd,
                             folder))
        return there and any(_could_name_log(t, names) for t in tokens)
    return False


def _path(tool_input: Dict[str, Any], root: str) -> str:
    """The call's file path, absolute and normalised. shortcut: case is not folded, so on a case-insensitive disk a
    path in other case is not matched; fold it when a user meets that."""
    raw = str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
    return os.path.normpath(raw if os.path.isabs(raw) else os.path.join(root, raw)) if raw else ""


def _fold(name: str) -> str:
    """A name as a case-insensitive, normalisation-insensitive disk (APFS) compares it: one Unicode form, no case."""
    return unicodedata.normalize("NFC", name).casefold()


def _anchor(path: str) -> Tuple[str, Tuple[str, ...]]:
    """The deepest folder or file of `path` that exists, and the folded names below it that do not exist yet."""
    tail: List[str] = []
    while not os.path.exists(path) and os.path.dirname(path) != path:
        tail.append(_fold(os.path.basename(path)))
        path = os.path.dirname(path)
    return path, tuple(reversed(tail))


def _same(path: str, target: str) -> bool:
    """One file, made or not yet: the part of each path that exists is the same folder or file on disk (links,
    case and Unicode form resolved by the disk itself), and the names below it fold to the same."""
    if os.path.normcase(path) == os.path.normcase(os.path.normpath(target)):
        return True
    (a, below_a), (b, below_b) = _anchor(path), _anchor(target)
    try:
        return below_a == below_b and os.path.samefile(a, b)
    except OSError:
        return False


def _undoable(tool: str, path: str, root: str) -> bool:
    """A file write that can be undone (ASAG-341; CORNERSTONE.md Mechanism line 3): a file tool whose path, links
    resolved, lies under the project root, in a root that is not the home folder or the disk's top. A command, a tool
    that leaves the session, a write outside the project or through a link that leaves it cannot be undone here."""
    if tool not in WRITE_TOOLS or not path or not root:
        return False
    top = os.path.realpath(root)
    if top in (os.path.realpath(os.path.expanduser("~")), os.path.realpath(os.sep)):
        return False
    real = os.path.realpath(path)
    try:
        return real != top and os.path.commonpath([top, real]) == top
    except ValueError:
        return False


def _aims_at_folder(tool: str, path: str, folder: str) -> Optional[str]:
    """Which of the record's two files in `folder` a file tool aims at, or None."""
    if tool not in WRITE_TOOLS or not path:
        return None
    for name in FILES:
        if _same(path, os.path.join(folder, name)):
            return name
    return None


def _shadows(tool: str, path: str, found: Located) -> Optional[str]:
    """For a record found through the variable or a pointer: the lookup file a file tool would write ahead of it (the
    start folder's `.as-agreed/` files, or a pointer in the start folder or a parent, the found one among them)."""
    if tool not in WRITE_TOOLS or not path or found.how not in ("env", "pointer"):
        return None
    for name in FILES:
        if _same(path, os.path.join(found.start, FOLDER, name)):
            return f"{FOLDER}/{name} in the start folder"
    if (found.pointer and _same(path, found.pointer)) or (_fold(os.path.basename(path)) == POINTER and any(
            _same(os.path.dirname(path), d) for d in parents(found.start))):
        return f"the pointer {path}"
    return None


def _left_text(tool: str, tool_input: Dict[str, Any], current: Optional[str]) -> Tuple[Optional[str], str]:
    """The text a file tool would leave in a file whose text is `current` (None: cannot be read), and why it cannot be
    known when it cannot: Write takes its content; Edit and MultiEdit apply their edits in order, as the tools do."""
    if tool == "Write":
        content = tool_input.get("content")
        return (content, "") if isinstance(content, str) else (None, "the Write gives no text content")
    if tool in ("Edit", "MultiEdit"):
        if current is None:
            return None, "record.json cannot be read, so what the edit leaves cannot be checked"
        edits = [tool_input] if tool == "Edit" else [e for e in tool_input.get("edits") or [] if isinstance(e, dict)]
        if not edits:
            return None, "the edit holds no change"
        text = current
        for e in edits:
            old, new = e.get("old_string"), e.get("new_string")
            if not isinstance(old, str) or not isinstance(new, str) or not old:
                return None, "an edit has no old and new text"
            n = text.count(old)
            if n == 0 or (n > 1 and not e.get("replace_all")):
                return None, "an edit does not apply to exactly one place, so what it leaves cannot be checked"
            text = text.replace(old, new) if e.get("replace_all") else text.replace(old, new, 1)
        return text, ""
    return None, f"{tool} is not how the record is written"


class _DuplicateField(ValueError):
    pass


def _no_duplicate_fields(pairs: Any) -> Dict[Any, Any]:
    """JSON object read that refuses a document carrying one field twice: which copy counts is a reader's guess."""
    out: Dict[Any, Any] = {}
    for k, v in pairs:
        if k in out:
            raise _DuplicateField(str(k))
        out[k] = v
    return out


def _sets_confirmed(tool: str, tool_input: Dict[str, Any], folder: str, confirmed: bool = False
                    ) -> Optional[str]:
    """Why a file tool aimed at record.json may not run, or None. It is judged on the record the call would leave
    (security review of S2, finding 2): a call that leaves `confirmed_by`, `confirmed_at` or a confirm hash with a
    value other than the one record.json holds now is refused, whatever its own text names. A draft may hold them
    empty; a rewrite may keep the values the person left (a record they cleared by hand to change it); a result that
    is not a JSON object holds no confirm (the hook reads the same text) and passes as a draft. ASAG-371: on a
    confirmed record a file tool may amend the terms on the person's word, but the person's confirm fields travel
    whole — a call that would change or clear any of them is refused, so the amendment never buries the confirm."""
    try:
        with open(os.path.join(folder, "record.json"), encoding="utf-8") as f:
            current: Optional[str] = f.read()
    except (OSError, ValueError):
        current = None
    try:
        now = json.loads(current) if current is not None else {}
    except ValueError:
        now = {}
    now = now if isinstance(now, dict) else {}
    text, why = _left_text(tool, tool_input, current)
    if text is None:
        return why
    try:
        data = json.loads(text, object_pairs_hook=_no_duplicate_fields)
    except _DuplicateField:
        return "it would leave one field written twice, so what it writes cannot be checked"
    except ValueError:
        return None
    if isinstance(data, dict):
        if any(str(data.get(f) or "").strip() and data.get(f) != now.get(f) for f in CONFIRM_FIELDS):
            return "it would write confirmed_by, confirmed_at or a hash"
        if confirmed and any(data.get(f) != now.get(f) for f in CONFIRM_FIELDS):
            return "it would write over or clear what the person confirmed"
    return None


def _load(folder: str, name: str) -> Any:
    with open(os.path.join(folder, name), encoding="utf-8") as f:
        return json.load(f)


# Claude Code's tool that hands work to a subagent: named Task before, Agent now; a step names either (ASAG-301)
HANDOFF_TOOLS = secure.HANDOFF_TOOLS


def _step(steps: List[Dict[str, Any]], tool: str, path: str, root: str = "") -> Tuple[int, Optional[Dict[str, Any]]]:
    for i, s in enumerate(steps):
        pat = s.get("path")
        if secure.tool_matches(tool, str(s.get("tool", ""))) \
                and (not pat or fnmatch.fnmatchcase(path, secure.anchored(str(pat), root))):
            return i, s
    return -1, None


class ProsePrompt(ValueError):
    """A hand-off prompt in plain text that holds no JSON object to read (ASAG-301)."""


def _embedded(text: str) -> Any:
    """The JSON object a prose text holds: its first fenced ```json block, else the last object in the text that reads
    as JSON. None when it holds none (ASAG-301)."""
    import re
    for block in re.findall(r"```json[ \t]*\n(.*?)```", text, re.S):
        try:
            return json.loads(block)
        except ValueError:
            pass
    dec, found, i = json.JSONDecoder(), None, text.find("{")
    while i != -1:
        try:
            value, end = dec.raw_decode(text, i)
        except ValueError:
            i = text.find("{", i + 1)
            continue
        if isinstance(value, dict):
            found = value
        i = text.find("{", end)
    return found


def _outputs(step: Dict[str, Any], tool_input: Dict[str, Any]) -> Dict[str, Any]:
    """The step's delivery by the one rule the statement reads too (`receipt.delivery_of`, ASAG-290): `values`,
    and the `evidence`, `delivers` and `ran_by` it hands, if any."""
    out = tool_input
    if step.get("json"):
        raw = tool_input.get(step["json"])
        if not isinstance(raw, str):
            raise ValueError(f"the tool input has no text field {step['json']!r} to read as JSON")
        try:
            out = json.loads(raw)
        except ValueError:
            out = _embedded(raw)
            if out is None:
                raise ProsePrompt(f"the text of {step['json']!r} is prose and holds no JSON object with the carried keys")
    if isinstance(out, list) and all(isinstance(r, dict) for r in out):  # a result as rows, read row by row (ASAG-310)
        return {"values": _undotted(out)}
    if not isinstance(out, dict):
        raise ValueError(f"the step's output is a {type(out).__name__}, not a mapping of keys")
    delivery = delivery_of(_undotted(out))
    if not isinstance(delivery["values"], dict):
        raise ValueError(f"the delivery's values are a {type(delivery['values']).__name__}, not a mapping of keys")
    return delivery


FILE_READ_MAX = 1 << 20  # a named file larger than this is not read (bytes)
NOT_FOUND = ("the call runs a command, and no JSON file it names under the project holds this value, so the value "
             "was not found and could not be checked")


def _named_files(command: str, base: str, root: str) -> List[str]:
    """The files a command names that exist under `root`, in the order named: each word of the command (shell
    quoting undone; a `--flag=value` read as its value, a word's shell punctuation (`;`, `&`, `|`, `<`, `>`) stripped,
    so `cat work/instruction.json; ls ledger.jsonl` still names the file). A file outside the project, a folder or a
    missing path is skipped (ASAG-338; ASAG-338 milestone 2026-12-10)."""
    import shlex
    try:
        words = shlex.split(command, comments=False, posix=True)
    except ValueError:
        words = command.split()
    top = os.path.realpath(root)
    out: List[str] = []
    for w in words:
        w = w.split("=", 1)[1] if w.startswith("-") and "=" in w else w.strip(";&|<>")
        if not w or w.startswith("-"):
            continue
        p = os.path.realpath(w if os.path.isabs(w) else os.path.join(base, w))
        inside = p == top or p.startswith(top.rstrip(os.sep) + os.sep)
        if inside and os.path.isfile(p) and p not in out:
            out.append(p)
    return out


def _command_delivery(step: Dict[str, Any], tool: str, tool_input: Dict[str, Any], base: str,
                      root: str) -> Tuple[bool, Optional[Dict[str, Any]]]:
    """(the step is a command, the delivery read from the files it names). A bound call that runs a command (a shell
    call, not a file tool, a hand-off or a step that names its JSON field) carries the values in the files it names,
    `python3 pay.py work/instruction.json`: the step is checked on those values (ASAG-338). Each named file under
    the project that reads as a JSON object, or as a list of JSON objects, counts; objects are joined, the first file
    naming a key wins; a list is used only when it is the one file read. None when no such file was read."""
    command = tool_input.get("command")
    if tool in WRITE_TOOLS or tool in HANDOFF_TOOLS or step.get("json") or not isinstance(command, str):
        return False, None
    return True, _read_json_files(_named_files(command, base, root))


def _read_json_files(paths: List[str]) -> Optional[Dict[str, Any]]:
    """The delivery read from the files a command names, or None: each file that reads as a JSON object, or as a list
    of JSON objects, counts; objects are joined, the first file naming a key wins; a list is used only when it is the
    one file read (ASAG-338)."""
    found: List[Any] = []
    for p in paths:
        try:
            if os.path.getsize(p) > FILE_READ_MAX:
                continue
            with open(p, encoding="utf-8") as f:
                value = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(value, dict) or (isinstance(value, list) and value and all(isinstance(r, dict) for r in value)):
            found.append(value)
    if not found:
        return None
    if len(found) == 1 and isinstance(found[0], list):
        return {"values": _undotted(found[0])}
    joined: Dict[str, Any] = {}
    for value in found:
        for k, v in (value.items() if isinstance(value, dict) else ()):
            joined.setdefault(k, v)
    return delivery_of(_undotted(joined))


def _holds_owed_key(outputs: Any, commitments: List[Any], owed: Sequence[str]) -> bool:
    """True when the delivery holds a carried key of a term this step owes."""
    want = {str(i) for i in owed}
    keys = set()
    for c in commitments or []:
        if isinstance(c, dict) and str(c.get("commitment_id")) in want:
            cb = c.get("carried_by")
            if isinstance(cb, dict):
                keys.update(str(v) for v in cb.values() if isinstance(v, str))
    rows = outputs if isinstance(outputs, list) else [outputs]
    held = {str(k) for r in rows if isinstance(r, dict) for k in r}
    return bool(keys & held)


def _unfound(verdicts: List[Any]) -> List[Any]:
    """Each verdict that reads a carried key lost because the call does not hold it becomes undeclared: counted
    unchecked, never kept or held (ASAG-338)."""
    import dataclasses
    from .drift import DROPPED, UNDECLARED
    return [dataclasses.replace(v, drift_class=None, trajectory=None, undecided=UNDECLARED, reason=NOT_FOUND)
            if v.drift_class == DROPPED and v.missing_key else v for v in verdicts]


def _uncheck_check_criteria(verdicts: List[Any], commitments: List[Any]) -> List[Any]:
    """Each verdict that reads a check-proven criterion dropped because its field key is not in the delivery
    becomes undeclared: the check on its file is the criterion's proof, at the end, and the hop's key is not it —
    in every mode, so a correct step is never stopped (ASAG-338 milestone 3, send-back finding 2)."""
    import dataclasses
    from .drift import DROPPED, UNDECLARED
    checked = {}
    for c in commitments or []:
        if not isinstance(c, dict):
            continue
        for a in c.get("acceptance_criteria") or []:
            if isinstance(a.get("check"), dict) and a.get("criterion_id"):
                checked[(str(c.get("commitment_id")), f"acceptance_criteria.{a['criterion_id']}")] = \
                    str(a["check"].get("kind"))
    why = "this criterion is proven by its %s check, not by this delivery's key"
    return [dataclasses.replace(v, drift_class=None, trajectory=None, undecided=UNDECLARED,
                                reason=why % checked[(v.unit, v.field)])
            if v.drift_class == DROPPED and (v.unit, v.field) in checked else v for v in verdicts]


ONE_DOT = "\u2024"  # a dot in a delivery key (a file name, a version) shown as a one-dot leader (ASAG-263)


def _undotted(value: Any) -> Any:
    """The delivery with each dot inside a key replaced by a one-dot leader, values kept. Dots join nested keys, so no
    carried key reaches a key that holds one, and the serialiser refuses it: without this the hook exited 2 and the
    call could not be checked (ASAG-263)."""
    if isinstance(value, dict):
        return {(k.replace(".", ONE_DOT) if isinstance(k, str) else k): _undotted(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_undotted(v) for v in value]
    return value


def _with_arrived(rows: List[Dict[str, Any]], outputs: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The rows, each commitment verdict with the value its carried key held in this call's output (for the Board
    page; one source per row, 0.4.0 ASAG-427); a key the output does not hold reads as not carried, never as a
    value from another call."""
    from .drift import MISSING, get_path
    keys = {(r.get("commitment_id"), c.get("field")): c.get("key") for r in rows if r.get("kind") == "commitment"
            for c in r.get("carried_by") or [] if isinstance(c, dict)}
    out = []
    for r in rows:
        key = keys.get((r.get("unit"), r.get("field"))) if r.get("kind") == "verdict" else None
        value = get_path(outputs, key) if key else MISSING
        out.append(dict(r, arrived=value) if value is not MISSING else dict(r, arrived=None))
    return out


# the tool-input keys whose value can take another form: a command, a file path (review of 7fdcb22, finding 1)
FREE_FORM_KEYS = ("command", "file_path", "path", "notebook_path")


def _not_compared(rows: List[Dict[str, Any]], commitments: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """A command or a file path that is not on a term's `not_in` list was not compared: the list is matched whole, so
    a longer form of a listed command, a listed file by another path, and an unrelated call all read as off the list.
    Each such kept verdict becomes undecided (counted unchecked, never kept), with the term named (ASAG-234 K4, for
    ASAG-196). A list on any other key (a currency, a status) is a closed set compared exactly, and stays kept."""
    from .drift import ESCALATED, FAITHFUL
    lists = set()
    for c in commitments:
        limit, carried = (c.get("limit"), c.get("carried_by")) if isinstance(c, dict) else (None, None)
        for name, bound in (limit.items() if isinstance(limit, dict) else ()):
            key = carried.get(f"limit.{name}") if isinstance(carried, dict) else None
            if (isinstance(bound, dict) and isinstance(bound.get("not_in"), list) and bound["not_in"]
                    and all(isinstance(x, str) for x in bound["not_in"])
                    and isinstance(key, str) and key.rsplit(".", 1)[-1] in FREE_FORM_KEYS):
                lists.add((c.get("commitment_id"), f"limit.{name}"))
    out, names = [], []
    for r in rows:
        if r.get("kind") == "verdict" and (r.get("unit"), r.get("field")) in lists and r.get("drift_class") in FAITHFUL:
            r = dict(r, drift_class=None, undecided=ESCALATED,
                     reason="the value is not on the list of values that must not be used; the list is compared whole")
            names.append(f"{r['unit']} {r['field']}")
        out.append(r)
    return out, names


def _call_cwd(event: Dict[str, Any], start: str) -> str:
    """The shell's real working folder for one PreToolUse event (ASAG-549 security send-back, finding 1): the
    event's own `cwd` when it is absolute and a directory, else the record's start — the same rule `_checked`
    applies. A session sitting in a subfolder reaches the record's `.as-agreed/` through `..`, so relative
    write targets resolve against this, never against the start."""
    base = str(event.get("cwd") or "")
    return base if os.path.isabs(base) and os.path.isdir(base) else start


def decide(event: Dict[str, Any], root: str, call: int = 1, rows_out: Optional[List[Dict[str, Any]]] = None,
           found: Optional[Located] = None, info: Optional[Dict[str, Any]] = None,
           prior: Sequence[Mapping[str, Any]] = ()) -> Tuple[str, List[str], List[str]]:
    """('unbound' | 'pass' | 'hold' | 'ask' | 'watch' | 'refused', lines, held) for one PreToolUse event in `root`.

    0.3.1: after code finds a break, the record's mode (`mode.py`) and each held term's own setting decide what
    happens: 'hold' denies, 'ask' asks the person, 'watch' lets the call through; `prior` is the run's ledger so far,
    where Proactive counts its denied tries of this step.

    `call` numbers the checked calls of one session, so each is its own link of the task's run; `rows_out`, when
    given, receives the check's rows, each commitment verdict with the value that arrived at its carried key; `found`
    is where the record is (`locate.py`), the project's `.as-agreed/` when not given; `info`, when given, receives the
    step's name, the ids it owes and its output, for the receipt (0.3.0)."""
    found = found or Located("project", os.path.abspath(root), os.path.join(root, FOLDER))
    folder = str(found.folder)
    where = f"{FOLDER}/" if found.how == "project" else os.path.join(folder, "")
    tool = str(event.get("tool_name", ""))
    tool_input = event.get("tool_input") or {}
    hd = headless.is_headless(event)  # ASAG-397: a session that cannot ask a person never waits for a confirm
    path = _path(tool_input, root)
    aimed = _aims_at_folder(tool, path, folder)
    # ASAG-549 security send-back, finding 1: the shell's working folder is the event's own cwd — a session that
    # sat down in a subfolder reaches the record's `.as-agreed/` through `..`, so relative write targets resolve
    # against it, never against the record's start.
    cwd = _call_cwd(event, root)
    if runs_confirm(tool_input):
        return "refused", [CONFIRM_IS_THE_PERSONS], []
    if _switches_mode(tool, tool_input, path, folder, root=cwd):
        return "refused", [mode.ONLY_THE_PERSON], []
    # ASAG-506 (X94, B3/B3b): the hook's own log is the evidence behind the unlisted-call naming; the agent may
    # not erase or replace it with a file tool or a shell call, or every surface would claim a clean run while a
    # payment went out. The person may clear it in their own terminal, outside this hook.
    # ASAG-549: the shell guard reaches by path, so a bare wildcard outside the folder never refuses.
    if (tool in WRITE_TOOLS and path and _same(path, os.path.join(folder, HOOK_LOG))) or _names_hook_log(
            tool, tool_input, folder, cwd):
        return "refused", [f"as-agreed: {where}{HOOK_LOG} is this run's own evidence of the calls that ran, and "
                           f"the agent may not write it; the person clears it in their own terminal if it must "
                           f"be cleared"], []
    try:
        rec = _load(folder, "record.json")
        confirmed = isinstance(rec, dict) and bool(str(rec.get("confirmed_by") or "").strip())
    except (OSError, ValueError):
        rec, confirmed = None, False
    # ASAG-371, the amend path: on a confirm that carries hashes, the agent may edit the record or binding itself —
    # the person's ask or yes is the authority — and the changed files then face the screen below: nothing runs
    # until the person confirms the changed version. A confirm with no hashes (by hand, 0.1.0 to 0.1.2) has nothing
    # to screen a change by, so it stays frozen as before, with the copy that routes the agent, never the person.
    if aimed and confirmed and not (rec.get("confirmed_sha256") or rec.get("binding_sha256")):
        return "refused", [f"as-agreed: the confirmed record and binding in {where} are frozen, and their confirm "
                           f"carries no hashes, so a change cannot be screened: the person re-confirms them once "
                           f"(`as-agreed show`, then Allow, or `{terminal_command('confirm')}` in their own terminal), and then "
                           f"you amend on their word with a file tool and the changed version is screened at the "
                           f"next call. Never ask the person to edit these files"], []
    why = _sets_confirmed(tool, tool_input, folder, confirmed) if aimed == "record.json" else None
    if why:
        return "refused", [f"as-agreed: only the person writes confirmed_by, confirmed_at and the two hashes in "
                           f"{where}record.json, by running `{terminal_command('confirm')}` in their own terminal after reading "
                           f"the record and the binding ({why})"], []
    changed = stale(folder, rec) if confirmed else None
    if changed:  # ASAG-318: asked again in place, as a draft is; only a call that cannot ask is refused, as before
        route = _ask_route(event, folder, where, rec, None, root=root)
        if route is not None or hd:  # ASAG-397, Security round 1 finding 1: a headless session is denied outright,
            # never watched against terms the agent edited after the person's confirm; a refusal is a deny, not a wait
            tail = route[1][1:] if route is not None else []
            return "refused", [f"as-agreed: {where}{changed} changed after the person confirmed it (its hash in "
                               f"record.json no longer matches). No call runs until the person reads it with "
                               f"`as-agreed show` and confirms it again: Allow at the next checked call in Claude "
                               f"Code, or `{terminal_command('confirm')}` in their own terminal"] + tail, []
        confirmed = False  # from here on it is a draft: shown, then confirmed by the person's Allow or refused
    restale = bool(changed)  # while it differs from what was confirmed, no call runs unasked (send-back 1, finding 1)
    if aimed:
        if info is not None:
            info["aims_at_record"] = True  # ASAG-496: never counted as an unlisted business call
        return "unbound", [], []  # drafting or repairing the two files before the person confirms them
    # 0.3.2: the agent shows the record and the person confirms it here; when it cannot ask, show runs as before
    if not confirmed and runs_show(tool_input) and _ask_route(event, folder, where, rec, None, root=root) is None:
        if not shows_alone(tool_input):  # ASAG-327, and Security round 1 finding 2: checked before any headless pass
            return "refused", [SHOW_ALONE], []
        if hd:  # ASAG-397, Security round 1 finding 2: only a show that runs alone passes headless
            return "pass", [headless.PROMPT_LINE], []
        return _asked(folder, where, rec, None, info)
    shadow = _shadows(tool, path, found) if confirmed else None
    if shadow:
        return "refused", [f"as-agreed: the confirmed record in {where} is frozen, and so is the way to it: a file "
                           f"tool may not write {shadow}, which the lookup reads first; a change needs the person"], []
    try:
        conf = _load(folder, "binding.json")
        index, step = _step(conf.get("steps") or [], tool, path, root)
    except (OSError, ValueError, AttributeError) as e:
        return "refused", [f"as-agreed: {where}binding.json cannot be read ({type(e).__name__}); repair it "
                           f"with a file tool"], []
    if step is None:
        # a call the changed binding no longer names (a step re-pointed or dropped) is asked too, never let through;
        # headless is denied outright, never watched against a binding edited after the confirm (Security round 1)
        if restale and not hd:
            return _asked(folder, where, rec, conf, info)
        if restale:
            return "refused", [f"as-agreed: {where}{changed} changed after the person confirmed it (its hash in "
                               f"record.json no longer matches). No call runs until the person reads it with "
                               f"`as-agreed show` and confirms it again: Allow at the next checked call in Claude "
                               f"Code, or `{terminal_command('confirm')}` in their own terminal"], []
        if info is not None and not _is_read_only(tool):
            info["unlisted_call"] = tool  # ASAG-496 (X88, H80): a call no step lists, named on the receipt
        return ("unbound", [], [])
    if not confirmed:
        if hd:  # ASAG-397: the order runs as Watch — graded and shown, never the person's dialog
            return _checked(event, root, call, rows_out, found, info, prior, folder, where, tool, tool_input,
                            path, rec, conf, index, step, headless_=True)
        refusal = _ask_route(event, folder, where, rec, conf, root=root)
        if refusal:
            return refusal
        _, lines, held = _checked(event, root, call, None, found, None, prior, folder, where, tool, tool_input, path,
                                  rec, conf, index, step)
        if held:  # the call breaks a term: confirming would let it through, so it is refused, not asked
            return "refused", [f"as-agreed: the agreed record in {where}record.json is not confirmed by a person, "
                               f"and this call breaks it ({'; '.join(held)}). Redo the call as agreed; the person "
                               f"confirms at the next call, or with `{terminal_command('confirm')}` in a terminal"] + lines, held
        return _asked(folder, where, rec, conf, info)
    return _checked(event, root, call, rows_out, found, info, prior, folder, where, tool, tool_input, path, rec, conf,
                    index, step)


def _checked(event: Dict[str, Any], root: str, call: int, rows_out: Optional[List[Dict[str, Any]]], found: Located,
             info: Optional[Dict[str, Any]], prior: Sequence[Mapping[str, Any]], folder: str, where: str, tool: str,
             tool_input: Dict[str, Any], path: str, rec: Dict[str, Any], conf: Dict[str, Any], index: int,
             step: Dict[str, Any], headless_: bool = False) -> Tuple[str, List[str], List[str]]:
    """The check of one bound call against the record (the part of `decide` after the record is found confirmed)."""
    import as_agreed.sdk as ab
    from .hold import Policy, flag
    # 0.3.0: the step owes the terms whose due step it is (or, with no `due`, its serves list); a term due at the end
    # with a carried key is compared by value where its key arrives, and at the last step when it never arrived
    # (secure.py; D-398, ASAG-262)
    base = str(event.get("cwd") or "")
    base = base if os.path.isabs(base) and os.path.isdir(base) else root
    raw_command = tool_input.get("command")
    command = raw_command if isinstance(raw_command, str) and tool not in WRITE_TOOLS \
        and tool not in HANDOFF_TOOLS else None
    _, from_files = _command_delivery(step, tool, tool_input, base, root)
    delivery: Optional[Dict[str, Any]] = from_files
    read_error: Optional[BaseException] = None
    if delivery is None:
        try:
            delivery = _outputs(step, tool_input)
        except Exception as e:  # a command step still reads the files its command names (ASAG-338, 2026-12-10)
            if command:
                from_files = _read_json_files(_named_files(command, base, root))
                delivery = from_files  # the command names the file even when the step's own JSON field does not
            if delivery is None:
                read_error = e
    if read_error is not None:  # refused by `main` (exit 2), with its one receipt line first (ASAG-295)
        e = read_error
        if info is not None:
            owed, view = secure.hop_view(rec, step, index)
            name = secure.step_name(step, index)
            info.update(step=name, owed=owed, record=view, receipt=_unreadable(view, name, owed, e))
        if isinstance(e, ProsePrompt) and tool in HANDOFF_TOOLS:  # a prose hand-off runs, its terms unchecked
            return "pass", [f"{secure.step_name(step, index)}: the prompt holds no JSON object with the carried keys, "
                            f"so its owed terms are written unchecked; end the prompt with a ```json block of them"], []
        if headless_ or mode.read(folder) == "watch":  # Watch stops no step it cannot read (ASAG-310); headless too
            return "pass", [f"{secure.step_name(step, index)}: the result could not be read ({e}), so its owed terms "
                            f"are written unchecked; write it as a JSON object or a list of JSON objects with the "
                            f"carried keys"], []
        raise read_error  # ASAG-557 (d): the person reads the real reason, not "No active exception to reraise"
    outputs = delivery["values"]  # the decision reads the values only, so a plain output reads as before (ASAG-290)
    steps = conf.get("steps") or []
    orig = rec  # the record as agreed; hop_view's view trims each term to the keys that arrive
    owed, rec = secure.hop_view(rec, step, index, outputs=outputs, last=index == len(steps) - 1, binding=conf,
                                arrived=_arrived(root, event.get("session_id"), found, rec))
    # a value the command's files do not hold is not found, never lost (ASAG-338, command steps only) — unless the
    # files hold another owed term's carried key: then the missing key is a drop at this step. A duty-owed term at a
    # file-tool step keeps its drop: the step was bound to deliver it, and a sure loss must hold (milestone 3, list D)
    not_found = bool(command) and not _holds_owed_key(outputs, rec.get("commitments") or [], owed)
    owed = owed + _deferred(root, event.get("session_id"), found, owed)  # left after a write: measured here
    agreed = ab.register(str(rec.get("order") or ""),
                         [ab.Commitment.from_mapping(engine_view(c)) for c in rec["commitments"]],
                         adapter=ab.memory_adapter(), source=f"{where}record.json")
    binding = dict(step.get("binding") or {}, serves=owed)
    link = f"{tool}#{call}@1"
    hop = dict(step=secure.step_name(step, index), owed=owed, outputs=outputs, delivery=delivery, record=rec,
               tool=tool, tool_input=tool_input, path=path, kind=binding.get("kind"))
    # the receipt and its grades, once, before the decision (ASAG-292): a short grade of an owed criterion can ask
    hop["receipt"], grades = _receipt(root, hop)
    if not_found:
        from .receipt import not_found as unfound
        hop["receipt"] = unfound(hop["receipt"], NOT_FOUND)
    marks = hop.pop("marks", None) or {}
    if marks:  # what a record check measured decides its lines, after the command's unfound values (ASAG-341)
        from .receipt import measured
        hop["receipt"] = measured(hop["receipt"], marks)
    short = _short(grades, rec, binding.get("kind"), _undoable(tool, path, root))
    if headless_ and short is not None and short[0] == "ask":  # ASAG-397: nobody can decide; shown and recorded
        short = ("record", headless.SHORT_NOTE, short[2])
    if info is not None:
        info.update(hop)
    verdicts = ab.check(outputs, agreed, delivered=binding.get("kind") == "takes_effect",
                        link=link, binding=binding)
    if not_found:  # a key the command's files do not hold was not found, not lost (ASAG-338)
        verdicts = _unfound(verdicts)
    verdicts = _uncheck_check_criteria(verdicts, orig.get("commitments") or [])
    if marks:
        verdicts = _marked(verdicts, marks)
    verdicts = _not_proven(verdicts, prior)  # a missing value is not proven (0.4.0, ASAG-427)
    verdicts = _agreed_grades(verdicts, grades)
    # a change or a loss decided by code holds; what code cannot decide is recorded, not held (context.md)
    h = ab.hold(verdicts, agreed, policy=Policy("commit", "hold", on_undecided="record"), link=link)
    rows = agreed.adapter.records(agreed.adapter.run_id) + [v.record() for v in verdicts] + [h.record()]
    rows, uncompared = _not_compared(rows, rec["commitments"])  # 0.2.4 (ASAG-196), before the mode's logic
    step_name = secure.step_name(step, index)
    current = "watch" if headless_ else mode.read(folder)  # ASAG-397: a headless order runs as Watch
    if h.passed:
        # the mode row the ledger gains after this call: by_record owes a term to its step, so the hook line's
        # record tally reads the same shape the band's does (ASAG-423 fix run 2, item 4)
        lines = flag(rows + [_mode_row(current, "pass", step_name, link)],
                     conf.get("baseline_minutes"), record=rec, binding=conf)
        if short is not None and short[0] in ("hold", "ask"):  # no break, but the proof falls short where it matters
            if rows_out is not None:
                rows_out.extend(_with_arrived(rows, outputs))
                rows_out.append(_mode_row(current, short[0], step_name, link))
            return short[0], [short[1]] + lines, short[2]
        if rows_out is not None:
            rows_out.extend(_with_arrived(rows, outputs))
            rows_out.append(_mode_row(current, "pass", step_name, link))
        from .hold import tally
        t = tally(rows)
        if uncompared and not (t.kept or t.passed):
            lines = ["Not compared: " + "; ".join(uncompared) + ". A list of values that must not be used is compared "
                     "whole, so a call whose value is not on it is neither kept nor held; read it yourself"]
        elif uncompared:  # the hook prints the first line only, so the term it did not compare is named there
            lines = [lines[0] + ". Not compared: " + "; ".join(uncompared)] + lines[1:]
        return "pass", lines, []
    from .hold import holds
    broke = [v for v in verdicts if holds(v)]
    held = [f"{v.unit} {v.field} {v.drift_class}" for v in broke]
    action, first, tries = _action(broke, rec, current, step_name, prior, headless_)
    by_short = short is not None and RANK[short[0]] > RANK[action]  # the strongest wins
    if (short[0] if by_short else action) not in ("hold", "redo"):  # asked or watched: the call was not stopped
        rows[-1] = dict(rows[-1], passed=True, mode=current, would_hold=True)
    lines = flag(rows + [_mode_row(current, short[0] if by_short else action, step_name, link)],
                 conf.get("baseline_minutes"), record=rec, binding=conf)
    shown = _with_arrived(rows, outputs)
    if rows_out is not None:
        rows_out.extend(shown)
        rows_out.append(_mode_row(current, short[0], step_name, link) if by_short else
                        _mode_row(current, action, step_name, link, tries))
    if by_short:
        return short[0], [short[1]] + list(h.lines) + lines[:1] + lines[2:], held + short[2]
    term, agreed_, arrived = _words(first, shown)
    detail = list(h.lines) + lines[:1] + lines[2:]
    if action == "hold":  # the term's own setting is hold: today's deny, no cap
        return "hold", detail, held
    if action == "redo":
        return "hold", [f'as-agreed (Proactive): this call breaks "{term}": agreed {agreed_}, this call has '
                        f'{arrived}. Redo the step so it keeps {agreed_}. Try {tries} of {mode.CAP}; after '
                        f'{mode.CAP} the person decides.'] + detail, held
    if action == "ask" and current == "proactive" and tries > mode.CAP:
        return "ask", [f'as-agreed: the agent tried {mode.CAP} times and still breaks "{term}" (agreed {agreed_}, '
                       f'now {arrived}). Allow this change, or deny and tell the agent what to do. To change the '
                       f'plan instead, say so: on your word it amends the record and shows you the change to '
                       f'approve.'] + detail, held
    if action == "ask":
        return "ask", [f'as-agreed: this call changes "{term}": agreed {agreed_}, now {arrived}. Allow keeps going '
                       f'with the change; deny keeps the term.'] + detail, held
    return "watch", lines, held


RANK = {"record": 0, "ask": 1, "redo": 2, "hold": 3}
BY_MODE = {"proactive": "redo", "ask": "ask", "watch": "record"}


def _action(broke: List[Any], rec: Dict[str, Any], current: str, step_name: str,
            prior: Sequence[Mapping[str, Any]], headless_: bool = False) -> Tuple[str, Any, int]:
    """What the break does: each held term's own setting, or the mode for a term without one; the strongest wins.
    Proactive's redo becomes `ask` once this step was denied CAP times in a row; `tries` counts this call among them.
    Headless (ASAG-397): nobody can answer an `ask`, so it records; a `hold` still stops, which is a standing deny."""
    settings = {c.get("commitment_id"): c.get("setting") for c in rec.get("commitments") or [] if isinstance(c, dict)}
    noted = set(rec.get(secure.NOTED) or [])  # owed here only by its key, served by another step: record (ASAG-323)
    picks = [("record" if v.unit in noted else
              {"hold": "hold", "ask": "record" if headless_ else "ask",
               "record": "record"}.get(settings.get(v.unit)) or BY_MODE[current], v)
             for v in broke]
    action, first = max(picks, key=lambda p: RANK[p[0]])
    tries = 1
    for r in reversed([r for r in prior if r.get("kind") == "mode" and r.get("step") == step_name]):
        if r.get("action") != "redo":
            break
        tries += 1
    if action == "redo" and tries > mode.CAP:
        action = "ask"
    return action, first, tries


def _short(grades: Optional[Sequence[Any]], rec: Dict[str, Any],
           kind: Any, undoable: bool = False) -> Optional[Tuple[str, str, List[str]]]:
    """What proof below the agreed grade does, whether or not code found a break (CORNERSTONE.md Mechanism line 3):
    each short grade of an owed criterion takes its term's own setting, otherwise `ask` where the step takes effect
    (it cannot be undone), in every mode, otherwise `record`; the strongest wins. A file write under the project root
    (`undoable`, `_undoable`) can be undone, so there it is `record` (ASAG-341). Grading that failed (`grades` None)
    asks on a step that takes effect, and is recorded at such a write. (action, the person's sentence, held) or None
    when nothing falls short."""
    takes_effect = kind == "takes_effect" and not undoable
    if grades is None:
        if kind != "takes_effect":
            return None
        if undoable:
            return ("record", "as-agreed: the proof for this step could not be established; the write can be undone, "
                              "so it is written on the receipt.", ["proof not established"])
        return ("ask", "as-agreed: the proof for this step could not be established, and its effect cannot be undone, "
                       "so you decide: allow lets it go ahead, deny stops it.", ["proof not established"])
    from .grade import SHORT
    settings = {c.get("commitment_id"): c.get("setting") for c in rec.get("commitments") or [] if isinstance(c, dict)}
    noted = set(rec.get(secure.NOTED) or [])
    picks = []
    from .grade import AFTER
    for g in grades:
        own = settings.get(g.commitment_id)
        # a check measured after this write proves nothing yet: a term whose own setting is ask or hold still acts
        # before the write (security round 1, finding 2: a file whose appearance acts)
        after = g.status == AFTER and own in ("ask", "hold")
        if (g.status != SHORT and not after) or g.commitment_id in noted:  # a term this step does not serve: not here
            continue
        picks.append((own if own in ("hold", "ask", "record") else ("ask" if takes_effect else "record"), g))
    if not picks:
        return None
    action, g = max(picks, key=lambda p: RANK[p[0]])
    why = {"hold": "the term's own setting is hold, so the step is stopped",
           "ask": ("the term's own setting is ask" if settings.get(g.commitment_id) == "ask" else
                   "this step cannot be undone") + ", so you decide: allow lets it go ahead, deny stops it",
           "record": "it is written on the receipt"}[action]
    return (action, f'as-agreed: "{g.commitment_id} {g.field}" could not be proven at its agreed grade ({g.agreed}; '
                    f'this call shows {g.found or "nothing"}), and {why}.', [f"{g.commitment_id} {g.field} short"])


def _mode_row(current: str, action: str, step_name: str, link: str, tries: int = 0) -> Dict[str, Any]:
    """One ledger row per checked call: the mode, what the break did (pass when none), and Proactive's try count."""
    row = {"kind": "mode", "mode": current, "action": action, "step": step_name, "link": link}
    if action == "redo":
        row["try"] = tries
    return row


def _words(v: Any, rows: List[Dict[str, Any]]) -> Tuple[str, str, str]:
    """The term, what was agreed and what this call has, as the person reads them (the Board's own words)."""
    from .band import _agreed
    from .drift import get_path
    commitments = {r.get("commitment_id"): r for r in rows if r.get("kind") == "commitment"}
    agreed_ = _agreed(get_path(commitments.get(v.unit) or {}, str(v.field)))
    arrived = "nothing"
    for r in rows:
        if r.get("kind") == "verdict" and r.get("unit") == v.unit and r.get("field") == v.field and "arrived" in r:
            if r["arrived"] is None:  # the call's output did not carry the key (0.4.0, ASAG-427): never "null"
                continue
            arrived = r["arrived"] if isinstance(r["arrived"], str) else json.dumps(r["arrived"], ensure_ascii=False)
    return f"{v.unit} {v.field}", agreed_, arrived


def _switches_mode(tool: str, tool_input: Dict[str, Any], path: str, folder: str, named: str = mode.FILE,
                  root: str = "") -> bool:
    """An agent's call that would change the mode: a file tool aimed at the record's `mode.json`, or a shell call
    whose text runs the switch or writes that file (`mode.agent_switches`)."""
    if tool in WRITE_TOOLS and path and _same(path, os.path.join(folder, mode.FILE)):
        return True
    return mode.agent_switches(tool_input, folder, named, root)


def _arrived(root: str, session: Any, found: Located, rec: Optional[Dict[str, Any]] = None) -> set:
    """What earlier hand-offs of this task delivered a value for, read from their receipts (ASAG-262): each term's id,
    and (id, key) for each key that arrived; none when there are none yet or they cannot be read."""
    from .band import _Run, _own_file
    record = None if found.how == "project" else str(found.folder)
    try:
        with _Run(root, session, make=False, record=record) as run, \
                os.fdopen(_own_file(run, "receipts.jsonl", os.O_RDONLY), encoding="utf-8") as f:
            rows = [json.loads(x) for x in f if x.strip()]
    except (OSError, ValueError):
        return set()
    keys = {str(c.get("commitment_id")): secure.field_keys(c) for c in (rec or {}).get("commitments") or []
            if isinstance(c, dict)}
    out: set = set()
    for r in rows:
        for x in ((r.get("receipt") or {}).get("lines") or []) if isinstance(r, dict) else []:
            if isinstance(x, dict) and (x.get("value") is not None or x.get("status") in ("kept", "changed")):
                cid = str(x.get("commitment_id"))
                out.add(cid)
                key = keys.get(cid, {}).get(str(x.get("field")))
                if key:
                    out.add((cid, key))
    return out


ASK_FILE = "confirm-ask.json"


def _ask_route(event: Dict[str, Any], folder: str, where: str, rec: Any, conf: Any,
               root: str = "") -> Optional[Tuple[str, List[str], List[str]]]:
    """0.3.2: why the person cannot be asked to confirm at this call (a refusal, as before 0.3.2), or None.
    Claude Code names each call by its tool_use_id; the confirm is written only at that call's PostToolUse, so a call
    with no id cannot carry the person's Allow."""
    terminal = (f"as-agreed: the agreed record in {where}record.json is not confirmed by a person; show them the "
                f"record and the binding (`as-agreed show`), and let them run `{terminal_command('confirm')}` in their own terminal")
    if not isinstance(rec, dict) or not str(event.get("tool_use_id") or "").strip():
        return "refused", [terminal], []
    try:
        binding = conf if conf is not None else _load(folder, "binding.json")
    except (OSError, ValueError):
        return "refused", [terminal], []
    rec, _ = secure.complete(rec, binding)  # the dialog shows what code fills in (ASAG-317)
    if secure.unsecured(rec, binding, root=root):  # root names a dead step's term (ASAG-438)
        return "refused", [secure.refusal_text(rec, binding, root=root)], []
    return None


def _confirmer() -> str:
    """The name the Allow writes: the account that runs Claude Code, as the person's own terminal would give it."""
    import getpass
    try:
        who = " ".join(getpass.getuser().split())
    except Exception:  # noqa: BLE001 (no account name: the dialog's answer still counts)
        who = ""
    return f"{who or 'the person'} (Allow in Claude Code)"


def _asked(folder: str, where: str, rec: Dict[str, Any], conf: Any, info: Optional[Dict[str, Any]]
           ) -> Tuple[str, List[str], List[str]]:
    """The person's dialog: what `as-agreed show` prints, then what Allow and Deny do."""
    from .capture import confirm_text, files_sha256
    code, shown = confirm_text(folder)
    if code != 0:
        return "refused", [shown], []
    if info is not None:
        info["confirm_sha256"] = files_sha256(folder)
    return "confirm", [shown, "", f"as-agreed: Allow confirms this record and its binding as {_confirmer()}, and "
                                  f"starts the work; the hook then checks every call against them. Deny — or tell "
                                  f"the agent \"change it\" — sends the plan back to draft: the record stays "
                                  f"unconfirmed and nothing starts until it is confirmed. You can also run "
                                  f"`{terminal_command('confirm')}` in your own terminal."], []


def _post(stdin: str, root: str, folder: str, record: Optional[str], found: Optional[Located] = None) -> int:
    """Claude Code's PostToolUse: the call ran, so the person allowed it. When the hook asked the person to confirm at
    this very call (its tool_use_id) and the two files are still the bytes shown, write the confirm. Then a bound result
    file this call wrote with a tool other than a file tool is checked as its step (ASAG-323, `_written`). It never
    stops the call, which has run; always exit 0."""
    try:
        event = json.loads(stdin or "{}")
    except ValueError:
        return 0
    if not isinstance(event, dict):
        return 0
    said_c, told = _confirm_post(event, root, folder, record)
    confirmed_here = told is not None  # ASAG-454: the person allowed the record at this very call
    said = [said_c] if said_c else []
    try:
        _mark_ran(event, root, record)
    except Exception:  # noqa: BLE001 (the call has run; a mark that cannot be written changes nothing)
        pass
    block: List[str] = []
    try:
        said_w, block = _written(event, root, folder, record, found, confirmed_here=confirmed_here)
        said += said_w
    except Exception as e:  # noqa: BLE001 (the call has run and is never stopped; a check after it that fails is
        # said, never silent — ASAG-556)
        said += [f"as-agreed: what this call left was not checked - our check could not run after the call "
                 f"({type(e).__name__}: {' '.join(str(e).split())})"]
    if said or block or told:
        out: Dict[str, Any] = {"systemMessage": "\n".join(said)} if said else {}
        if told:  # review round 1 (ASAG-443 item 3): the model reads the confirm at the allowing call itself
            out["hookSpecificOutput"] = {"hookEventName": "PostToolUse", "additionalContext": told}
        if block:  # Ask me and Proactive: the agent is told the result breaks the record (it has taken effect)
            out.update(decision="block", reason="\n".join(block))
        print(json.dumps(out))
    return 0


def _mark_ran(event: Dict[str, Any], root: str, record: Optional[str]) -> None:
    """ASAG-439: the person was asked at this call (its tool_use_id) and the call ran, so they allowed it: its
    receipt row gets `ran`, and a changed value it carried reads changed, never "not proven" (a sure loss is shown).
    A call the person refused never reaches PostToolUse, so its row stays unmarked."""
    from .band import _Run, _own_file, _replace
    tid = str(event.get("tool_use_id") or "")
    if not tid:
        return
    with _Run(root, event.get("session_id"), make=False, record=record) as run:
        with os.fdopen(_own_file(run, "receipts.jsonl", os.O_RDONLY), encoding="utf-8") as f:
            lines = [x for x in f.read().splitlines() if x.strip()]
        out, hit = [], False
        for x in lines:
            row = json.loads(x)
            if isinstance(row, dict) and row.get("tool_use_id") == tid and row.get("decision") == "ask" \
                    and not row.get("ran"):
                row["ran"], hit = True, True
                x = json.dumps(row, ensure_ascii=False, default=str)
            out.append(x)
        if hit:
            _replace(run, "receipts.jsonl", "".join(x + "\n" for x in out))
    if hit:
        _ledger_answers(root, event.get("session_id"), record, {_call_no(r) for r in _asked_rows(out, {tid})}, "yes")


def _asked_rows(lines: List[str], tids: set) -> List[Dict[str, Any]]:
    rows = []
    for x in lines:
        try:
            row = json.loads(x)
        except ValueError:
            continue
        if isinstance(row, dict) and str(row.get("tool_use_id") or "") in tids and row.get("decision") == "ask":
            rows.append(row)
    return rows


def _call_no(row: Dict[str, Any]) -> Optional[int]:
    return row.get("call") if isinstance(row.get("call"), int) else None


def _ledger_answers(root: str, session: Any, record: Optional[str], calls: set, answer: str) -> None:
    """ASAG-441: the person's answer at each asked call, as a ledger row holding the value only
    ({"kind": "answer", "link", "answer"}), on the ledger link of that call (the mode row that asked it). The
    ledger's readers (the band, the Board, the hook line) then read a refused or unanswered ask as held, and an
    allowed one as a change that went on (`hold.asked_not_allowed`)."""
    from . import band
    from .band import _call_of
    from .hold import ANSWER_KIND
    calls = {c for c in calls if c is not None}
    if not calls:
        return
    prior = band.run_rows(root, session, record=record)
    done = {r.get("link") for r in prior if r.get("kind") == ANSWER_KIND and r.get("answer") in ("yes", "no")}
    links = [r.get("link") for r in prior if r.get("kind") == "mode" and r.get("action") == "ask"
             and _call_of(r.get("link")) in calls and r.get("link") not in done]
    if links:
        band.write_run(root, session, [{"kind": ANSWER_KIND, "link": ln, "answer": answer}
                                       for ln in dict.fromkeys(links)], record=record)


REFUSED = "The user doesn't want to proceed with this tool use"  # how Claude Code's result for a No begins


def _results(transcript: Any, wanted: set) -> Dict[str, str]:
    """The tool_use_ids among `wanted` whose tool result in the session's transcript is Claude Code's refusal (an
    error result that begins with its own words, REFUSED): the person answered No at the ask. Structured fields only, read
    by code; a transcript that cannot be read gives nothing, and the call stays not proven."""
    out: Dict[str, str] = {}
    if not wanted or not isinstance(transcript, str) or not transcript or not os.path.isfile(transcript):
        return out
    try:
        with open(transcript, encoding="utf-8", errors="replace") as f:
            for line in f:
                if "tool_result" not in line or not any(t in line for t in wanted):
                    continue
                try:
                    msg = (json.loads(line).get("message") or {}).get("content")
                except (ValueError, AttributeError):
                    continue
                for blk in msg if isinstance(msg, list) else []:
                    if not isinstance(blk, dict) or blk.get("type") != "tool_result" \
                            or blk.get("tool_use_id") not in wanted:
                        continue
                    body = blk.get("content")
                    text = body if isinstance(body, str) else " ".join(
                        str(x.get("text") or "") for x in body or [] if isinstance(x, dict))
                    refused = bool(blk.get("is_error")) and text.lstrip().startswith(REFUSED)
                    out[blk["tool_use_id"]] = "no" if refused else "yes"
    except OSError:
        return {}
    return out


def _mark_refused(root: str, session: Any, record: Optional[str], transcript: Any = None) -> int:
    """ASAG-441: at the end of a turn, a call the person was asked at that never ran (no PostToolUse marked it,
    `_mark_ran`) and whose tool result in the transcript is Claude Code's refusal was answered No. Its receipt row
    gets the answer as a value only, `"answer": "no"`, so the close reads the hold the person made and the step
    stands on the last call of it that ran. With no such result, nothing is marked: the answer is not in the
    ledger and the term stays not proven (ASAG-439). Returns the rows marked."""
    from .band import _Run, _own_file, _replace
    from .outcome import ANSWER
    with _Run(root, session, make=False, record=record) as run:
        try:
            with os.fdopen(_own_file(run, "receipts.jsonl", os.O_RDONLY), encoding="utf-8") as f:
                lines = [x for x in f.read().splitlines() if x.strip()]
        except OSError:
            return 0
        asked = set()
        for x in lines:
            try:
                row = json.loads(x)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("decision") == "ask" and row.get("tool_use_id") \
                    and not row.get("ran") and ANSWER not in row:
                asked.add(str(row["tool_use_id"]))
        answers = _results(transcript, asked)  # no: Claude Code's refusal; yes: any other result, the call ran
        refused = {t for t, a in answers.items() if a == "no"}
        ran = {t for t, a in answers.items() if a == "yes"}
        out, hit = [], 0
        for x in lines:
            try:
                row = json.loads(x)
            except ValueError:
                out.append(x)
                continue
            tid = str(row.get("tool_use_id") or "") if isinstance(row, dict) else ""
            if tid and row.get("decision") == "ask" and not row.get("ran") and ANSWER not in row:
                if tid in refused:
                    row[ANSWER], hit = "no", hit + 1
                elif tid in ran:  # allowed, and it ran (it may have failed after acting): a change took effect
                    row["ran"], hit = True, hit + 1
                x = json.dumps(row, ensure_ascii=False, default=str)
            out.append(x)
        if hit:
            _replace(run, "receipts.jsonl", "".join(x + "\n" for x in out))
    if hit:
        _ledger_answers(root, session, record, {_call_no(r) for r in _asked_rows(out, refused)}, "no")
        _ledger_answers(root, session, record, {_call_no(r) for r in _asked_rows(out, ran)}, "yes")
    return hit


def _receipt_count(root: str, session: Any, record: Optional[str]) -> int:
    """How many receipt rows the run folder holds right now: the cursor an amend row carries, so the close reads
    the superseded agreement's checks as exactly the ones made before the person approved it (ASAG-373)."""
    try:
        from .band import _Run, _own_file
        with _Run(root, session, make=False, record=record) as run, \
                os.fdopen(_own_file(run, "receipts.jsonl", os.O_RDONLY), encoding="utf-8") as f:
            return sum(1 for line in f if line.strip())
    except Exception:  # noqa: BLE001 (no receipts yet, or unreadable: the cursor is 0, supersession stays whole)
        return 0


def _confirm_post(event: Dict[str, Any], root: str, folder: str, record: Optional[str]
                  ) -> Tuple[Optional[str], Optional[str]]:
    """The confirm half of `_post`: (the message to show the person, what to tell the model), or (None, None)."""
    from .band import _Run, _own_file, _replace
    from .capture import files_sha256, write_confirm
    try:
        tid = str(event.get("tool_use_id") or "")
        if not tid:
            return None, None
        with _Run(root, event.get("session_id"), make=False, record=record) as run:
            with os.fdopen(_own_file(run, ASK_FILE, os.O_RDONLY), encoding="utf-8") as f:
                asked = json.load(f)
            if not isinstance(asked, dict) or asked.get("tool_use_id") != tid:
                return None, None
            _replace(run, ASK_FILE, "{}\n")  # one Allow confirms once
        rec = _load(folder, "record.json")
        changed = stale(folder, rec) if isinstance(rec, dict) else None
        if isinstance(rec, dict) and str(rec.get("confirmed_by") or "").strip() and not changed:
            return None, None  # confirmed and unchanged; a record changed since its confirm is confirmed again (ASAG-318)
        if files_sha256(folder) != asked.get("sha256"):
            return ("as-agreed: the record or the binding changed after you were asked; it is not confirmed. The next "
                    "checked call asks again"), None
        out = write_confirm(folder, _confirmer())
        from .approved import clear
        clear(root)  # the dialog showed what was approved (ASAG-316); words kept after it show at the next confirm
        try:  # ASAG-423 item 5 (N4): right after the Allow, the band counts the record — "Watching 3 agreed terms ·
            from .band import write_run  # held 0 · unchecked 0 · not due yet 3" — never the mode alone (D2, ASAG-435)
            write_run(root, event.get("session_id"), [], record=record)
        except Exception:  # noqa: BLE001 (the confirm is written; a band that fails waits for the next call)
            pass
        if changed:  # ASAG-371: the person confirmed a changed version — the amendment landed. The ledger notes it,
            try:     # and the band and the Board rebuild from it now: holds the change resolved clear at once
                from .band import write_run
                stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                write_run(root, event.get("session_id"),
                          [{"kind": "amend", "ts": stamp, "what": changed,
                            "at_receipt": _receipt_count(root, event.get("session_id"), record)}],
                          record=record)
            except Exception:  # noqa: BLE001 (the confirm is written; a rebuild that fails waits for the next call)
                pass
    except Exception:  # noqa: BLE001 (no ask of ours for this call, or it cannot be read: nothing is confirmed)
        return None, None
    confirmed = (f"as-agreed: confirmed by {out['confirmed_by']} at {out['confirmed_at']}: "
                 f"record {out['confirmed_sha256'][:12]}, binding {out['binding_sha256'][:12]}")
    # review round 1 (ASAG-443 item 3): the person-facing line shows to the person after the agent has answered;
    # the model learns of the confirm at the allowing call itself, through additionalContext
    told = (f"as-agreed: the person just allowed the record — it is now confirmed ({confirmed}). "
            f"Any as-agreed show output you read before this call is older: the record is confirmed and its "
            f"checks run; do not ask for a confirm again — go on with the work.")
    return confirmed, told


WRITTEN = "written.json"  # per run: each bound result file's path and the sha256 of the content last checked
WRITTEN_MAX = 5 * 1024 * 1024  # bytes: a bound result larger than this is not read after the call
WRITTEN_FILES = 200  # bound result files read after one call, at most (review of ASAG-323, finding 3)


def _bound_files(steps: List[Any], root: str) -> List[Tuple[str, int, Dict[str, Any]]]:
    """(path, index, step) for each file on disk that a Write step's `path` names, inside the project only: a file
    whose real path (links resolved) is not under the root's real path is not read, whatever the pattern says; at
    most WRITTEN_FILES. shortcut: a pattern's leading `*/` is read as the root, so a bound file deeper than the
    pattern's literal part below the root is not found."""
    import glob
    home = os.path.join(os.path.realpath(root), "")
    out: List[Tuple[str, int, Dict[str, Any]]] = []
    for i, s in enumerate(steps):
        if not isinstance(s, dict) or not s.get("path") or not secure.tool_matches("Write", str(s.get("tool", ""))):
            continue
        pat = str(s["path"])
        rel = pat
        while rel.startswith(("*/", "**/")):
            rel = rel.split("/", 1)[1]
        for p in glob.glob(rel if os.path.isabs(rel) else os.path.join(glob.escape(root), rel)):
            p = os.path.normpath(os.path.abspath(p))
            if not os.path.realpath(p).startswith(home):
                continue  # outside the project, or reached through a link out of it
            if os.path.isfile(p) and fnmatch.fnmatchcase(p, secure.anchored(pat, root)) \
                    and _step(steps, "Write", p, root)[0] == i \
                    and all(p != x[0] for x in out):
                out.append((p, i, s))
                if len(out) >= WRITTEN_FILES:
                    return out
    return out


def _written(event: Dict[str, Any], root: str, folder: str, record: Optional[str], found: Optional[Located],
             confirmed_here: bool = False) -> Tuple[List[str], List[str]]:
    """ASAG-323: after every call, each bound result file whose content is new since it was last checked, and changed
    since the confirm, is checked as the Write step that names it, with the same check, receipt and ledger rows a
    Write gets before it runs. Its receipt line says `noticed_after`: the call after which the change was found (a
    shell copy, a script, a subagent's hand-back, or any call after a change the hook did not see), not who made it.
    A file tool's own write was checked before it ran: its content is only noted — except at the call the person
    allowed the record at (ASAG-454): there the check before the run was the confirm's own screen, its rows were
    nobody's, and the person has said yes to exactly this write, so it is checked as its step now, with the rows,
    the receipt and the Board a kept write gets. (messages, reasons to tell the agent)."""
    import hashlib
    from . import band
    from .band import _Run, _own_file, _replace
    tool = str(event.get("tool_name") or "")
    session = event.get("session_id")
    try:
        rec = _load(folder, "record.json")
        conf = _load(folder, "binding.json")
    except (OSError, ValueError):
        return [], []
    if not isinstance(rec, dict) or not str(rec.get("confirmed_by") or "").strip() or stale(folder, rec) \
            or not isinstance(conf, dict):
        return [], []
    files = _bound_files(conf.get("steps") or [], root)
    if not files:
        return [], []
    try:
        with _Run(root, session, make=False, record=record) as run, \
                os.fdopen(_own_file(run, WRITTEN, os.O_RDONLY), encoding="utf-8") as f:
            seen = json.load(f)
    except (OSError, ValueError):
        seen = {}
    seen = seen if isinstance(seen, dict) else {}
    try:
        at = datetime.datetime.fromisoformat(str(rec.get("confirmed_at")))
        since: Optional[float] = (at if at.tzinfo else at.replace(tzinfo=datetime.timezone.utc)).timestamp()
    except ValueError:
        since = None
    said: List[str] = []
    block: List[str] = []
    changed = False
    own = _path(event.get("tool_input") or {}, root) if tool in WRITE_TOOLS else ""
    for path, index, step in files:
        try:
            if os.path.getsize(path) > WRITTEN_MAX:
                continue
            with open(path, "rb") as f:
                raw = f.read()
        except OSError:
            continue
        sha = hashlib.sha256(raw).hexdigest()
        if seen.get(path) == sha:
            continue
        seen[path], changed = sha, True
        just_confirmed = confirmed_here and tool in WRITE_TOOLS and own == path
        if tool in WRITE_TOOLS and own == path and not just_confirmed:
            continue  # checked before it ran, as its step
        if not just_confirmed and since is not None and os.path.getmtime(path) + 1 < since:
            continue  # there before the confirm: not this task's write
        try:
            text = raw.decode("utf-8")
        except ValueError:
            continue
        ev = {"session_id": session, "hook_event_name": "PreToolUse", "tool_name": "Write",
              "tool_input": {"file_path": path, str(step.get("json") or "content"): text}}
        started = time.monotonic()
        info: Dict[str, Any] = {}
        rows: List[Dict[str, Any]] = []
        prior = band.run_rows(root, session, record=record)
        call = sum(1 for r in prior if r.get("kind") == "hold") + 1
        try:
            decision, lines, held = decide(ev, root, call, rows, found=found, info=info, prior=prior)
        except Exception as e:  # noqa: BLE001 (the call has run: what could not be checked is said, not stopped)
            decision, lines, held = "refused", [f"the check could not run: {type(e).__name__}"], []
        verdict_ms = round((time.monotonic() - started) * 1000, 1)
        rel = os.path.relpath(path, root)
        name = info.get("step") or secure.step_name(step, index)
        head = (f"as-agreed: {rel} was allowed with the person's confirm, so it is checked as {name} now"
                if just_confirmed else
                f"as-agreed: {rel} changed outside a file tool; checked after {tool or 'a call'}, as {name}")
        said.append(f"{head}: {lines[0] if lines else decision}")
        if decision in ("hold", "ask"):
            block.append(f"{head}. It has taken effect and breaks the agreed record: " + "; ".join(held or lines[:1])
                         + ". Redo it so it keeps the record.")
        if rows:
            try:
                band.write_run(root, session, rows, record=record)
            except Exception:  # noqa: BLE001
                pass
        if info.get("step") is not None and decision in ("pass", "hold", "ask", "watch"):
            try:
                _write_receipt(root, session, record, info, call, decision, verdict_ms, folder,
                               extra={"noticed_after": tool, "checked": "after the call", "ran": True})
            except Exception:  # noqa: BLE001
                pass
    if changed:
        try:
            with _Run(root, session, make=True, record=record) as run:
                _replace(run, WRITTEN, json.dumps(seen) + "\n")
        except Exception:  # noqa: BLE001 (not noted: the next call checks the same content again)
            pass
    return said, block


ASK_MOMENT = 30.0  # seconds: the calls one turn launches together reach the hook within it (ASAG-309)
WAITING = ("as-agreed: the person is being shown the record at another call of this turn, so this call did not "
           "run; there is one ask, and it is waiting for the person's answer. When they have answered, repeat "
           "this call. If they said no, run `as-agreed show` to ask again")


def _claim_ask(root: str, session: Any, record: Optional[str], tid: str, sha: str, force: bool) -> bool:
    """Note this call as the one the person is asked at, and True; or False when another call's ask of the same files
    is still open (younger than ASK_MOMENT): the parallel calls of one turn get one dialog, not one each. `force`
    (the agent's `as-agreed show`) always asks. Read and written under a lock, as the calls may come together."""
    from .band import _Run, _own_file, _replace
    with _Run(root, session, make=True, record=record) as run:
        lock = _own_file(run, ASK_FILE + ".lock", os.O_RDWR | os.O_CREAT)
        try:
            try:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX)
            except ImportError:  # no flock here: the read and the write below are still each whole
                pass
            try:
                with os.fdopen(_own_file(run, ASK_FILE, os.O_RDONLY), encoding="utf-8") as f:
                    open_ask = json.load(f)
            except (OSError, ValueError):
                open_ask = None
            if not force and isinstance(open_ask, dict) and open_ask.get("tool_use_id") not in (None, tid) \
                    and open_ask.get("sha256") == sha and isinstance(open_ask.get("at"), (int, float)) \
                    and 0 <= time.time() - open_ask["at"] < ASK_MOMENT:
                return False
            _replace(run, ASK_FILE, json.dumps({"tool_use_id": tid, "sha256": sha, "at": time.time()}) + "\n")
            return True
        finally:
            os.close(lock)


SHOW_ALONE = ("as-agreed: this call runs `as-agreed show` together with other commands, which could change the "
              "record or the binding after the person has answered, so they would confirm words they no longer "
              "see. Make every change first; then run `as-agreed show` alone, in its own call: the person is "
              "asked once, about exactly what they are shown")
CONFIRM_IS_THE_PERSONS = ("as-agreed: only the person confirms a record, in their own terminal; an agent may not "
                          "run `as-agreed confirm`. Show them the record with `as-agreed show`, and they confirm "
                          "it")
# ASAG-556, Yuri's words of 2026-12-27 evening: "Not fail-open everywhere. If our check fails: in Watch mode let
# the call through and say in one plain line that it was not checked; for an act the person asked us to hold, stop
# and say why and how to continue. Never fail silently." The designed holds stay: a broken must term in a bound
# call still stops, in every mode (decide, above); these lines are only for our own plumbing failing.
NOT_CHECKED_LINE = ("as-agreed: this call was not checked. Our own check could not run ({why}). Watch is on, so the "
                    "call ran; nothing was compared with the record.")
CHECK_FAILED_HELD = ("as-agreed: this call did not run. Our own check could not run ({why}). The record asks for "
                     "holds here ({held}), so a call that could not be checked is stopped rather than let "
                     "through. How to continue: tell the person - repair the plugin (reinstall it) and repeat "
                     "this call; when only the mode held it, they can run `as-agreed mode watch` to let calls run "
                     "while the check is broken; a term's own hold or ask stays. Nothing was compared with the "
                     "record.")
CHECK_FAILED_NO_MODE = ("as-agreed: this call did not run. Our own check could not even find the record ({why}), so "
                        "the call is stopped rather than let through unchecked - the mode could not be read "
                        "either. How to continue: tell the person - repair the plugin (reinstall it) and repeat "
                        "this call, or they run `as-agreed mode watch` in their own terminal to let calls run "
                        "while the check is broken. Nothing was compared with the record.")
_SETTINGS_HELD = re.compile(r'"setting"\s*:\s*"(?:hold|ask)"')


def _a_term_asks_for_holds(folder: str) -> bool:
    """A term's own `setting` (hold or ask; setting.py) survives a failed check (ASAG-556, reviewer finding 1):
    plain text in record.json, read without the engine, because the engine is what may be broken. An unreadable
    record counts as held: pass only when the count is 0."""
    try:
        with open(os.path.join(folder, "record.json"), encoding="utf-8") as f:
            return bool(_SETTINGS_HELD.search(f.read()))
    except (OSError, ValueError):
        return True


def _deny(lines: List[str], decision: str = "deny") -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                             "permissionDecisionReason": "\n".join(lines)}}))


def main(stdin: str) -> int:
    """Claude Code's PreToolUse contract: JSON with a deny decision on stdout stops the call; nothing lets it run.
    The decision is printed before anything is logged, so a log that cannot be written never lets a step through.
    ASAG-556: when our own check fails, the record's mode decides - Watch lets the call through with one plain
    line that it was not checked; a person who asked for holds gets the call stopped, with why and how to
    continue; no failure is ever silent."""
    try:
        found = locate(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    except Exception as e:  # noqa: BLE001 (the lookup itself failed, so the mode cannot be read either: the call
        # stops - never fail-open on a mode we could not see - and the line says how to continue)
        print(CHECK_FAILED_NO_MODE.format(why=f"{type(e).__name__}: {' '.join(str(e).split())}"), file=sys.stderr)
        return 2
    if found.how == "none":
        try:  # no record here: still, the agent never runs confirm (it could confirm a record elsewhere)
            event = json.loads(stdin or "{}") or {}
            tool_input = event.get("tool_input") or {}
            if _event_name(stdin) in (None, "PreToolUse") and runs_confirm(tool_input):
                _deny([CONFIRM_IS_THE_PERSONS])
                sys.stdout.flush()
            elif _event_name(stdin) in (None, "PreToolUse") and _switches_mode(  # nor switches the mode (ASAG-326)
                    str(event.get("tool_name", "")), tool_input, _path(tool_input, found.start),
                    os.path.join(found.start, FOLDER), named=f"{FOLDER}/{mode.FILE}", root=_call_cwd(
                        event, found.start)):
                _deny([mode.ONLY_THE_PERSON])
                sys.stdout.flush()
        except (ValueError, AttributeError):
            pass
        return 0
    if found.error:  # the person named a record that cannot be used: no call runs unchecked
        _deny([f"as-agreed: {found.error}. No call runs until it names the folder that holds the confirmed "
               f"record.json and binding.json, or {ENV} is unset and the pointer removed."])
        sys.stdout.flush()
        return 0
    root, folder = found.start, str(found.folder)
    record = None if found.how == "project" else folder  # the band's run folder: beside the record
    if _event_name(stdin) == "Stop":
        return _stop(stdin, root, folder, record)
    if _event_name(stdin) == "PostToolUse":
        return _post(stdin, root, folder, record, found)
    started = time.monotonic()
    info: Dict[str, Any] = {}
    try:
        event = json.loads(stdin or "{}")
        from . import band
        rows: List[Dict[str, Any]] = []
        prior = band.run_rows(root, event.get("session_id"), record=record)
        call = sum(1 for r in prior if r.get("kind") == "hold") + 1
        decision, lines, held = decide(event, root, call, rows, found=found, info=info, prior=prior)
    except Exception as e:  # ASAG-556: the check failed. A bound hand-off whose delivery could not be read
        # (ASAG-295: its receipt was built) stops with that one receipt line and how to continue; any earlier
        # failure of our own plumbing follows the record's mode: Watch lets the call through with one plain line,
        # a hold the person asked for stops the call - why and how to continue - and no failure is ever silent.
        why = f"{type(e).__name__}: {' '.join(str(e).split())}"
        if info.get("receipt") is not None:  # the receipt was built: a bound hand-off mid-check
            try:
                _write_receipt(root, event.get("session_id"), record, info, call, "refused",
                               round((time.monotonic() - started) * 1000, 1), folder)
            except Exception:  # noqa: BLE001 (the call is refused either way)
                pass
            print(f"as-agreed could not check this call: {why}. Redo the call with a result the record can read - "
                  f"a JSON object, or a list of them, with the carried keys - or the person runs "
                  f"`as-agreed mode watch` to let it go unchecked", file=sys.stderr)
            return 2
        current = mode.read(folder)
        held_by = (mode.NAMES[current] if current != mode.DEFAULT else
                   "a term with its own hold or ask")  # the setting is read without the engine (finding 1)
        if current == mode.DEFAULT and not _a_term_asks_for_holds(folder):
            print(json.dumps({"systemMessage": NOT_CHECKED_LINE.format(why=why)}))  # Watch: one plain line
            sys.stdout.flush()
            return 0
        _deny([CHECK_FAILED_HELD.format(why=why, held=held_by)])
        sys.stdout.flush()
        return 0
    if decision == "confirm":  # one dialog for the calls of one moment; the others wait for its answer (ASAG-309)
        try:
            if _claim_ask(root, event.get("session_id"), record, str(event.get("tool_use_id")),
                          info["confirm_sha256"], runs_show(event.get("tool_input"))) is False:
                decision, lines = "refused", [WAITING]
        except Exception:  # noqa: BLE001 (no note of the ask: the dialog shows, its Allow confirms nothing)
            pass
    if decision in ("hold", "refused"):
        _deny(lines)
    elif decision == "ask":
        _deny(lines, "ask")
    elif decision == "confirm":  # 0.3.2: the person's dialog; the ask was noted just before
        _deny(lines, "ask")
    elif decision in ("pass", "watch"):
        print(json.dumps({"systemMessage": "as-agreed: " + lines[0]}))
    sys.stdout.flush()
    verdict_ms = round((time.monotonic() - started) * 1000, 1)
    # ASAG-506 (X95, C3/C3b): a shell call's write targets, logged beside the decision so the close can see a
    # log the session wrote through the shell
    bash_writes = _bash_write_paths(event.get("tool_input") or {}) \
        if str(event.get("tool_name") or "").casefold() == "bash" else []
    if decision == "unbound":
        if info.get("unlisted_call"):  # ASAG-496: the call ran through a tool no step lists; name it at the close
            try:  # the same guarded log the decisions use; a log that cannot be written changes nothing
                fd = band._own_file(None, os.path.join(folder, "hook.jsonl"), os.O_WRONLY | os.O_APPEND | os.O_CREAT)
                with os.fdopen(fd, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"ts": datetime.datetime.now(datetime.timezone.utc).isoformat(
                        timespec="seconds"), "session": event.get("session_id"),
                        "tool": info["unlisted_call"], "decision": "unlisted",
                        "path": _logged_path(event.get("tool_input") or {}, root),
                        "bash_writes": bash_writes,
                        "verdict_ms": verdict_ms}) + "\n")
            except OSError:
                pass
        return 0
    try:  # never through a link or into a FIFO planted at the log's name (security review of ASAG-34, finding 3)
        fd = band._own_file(None, os.path.join(folder, "hook.jsonl"), os.O_WRONLY | os.O_APPEND | os.O_CREAT)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                                "session": event.get("session_id"), "tool": event.get("tool_name"),
                                "decision": decision, "held": held, "verdict_ms": verdict_ms,
                                "path": _logged_path(event.get("tool_input") or {}, root),
                                "bash_writes": bash_writes}) + "\n")
    except OSError:
        pass  # the decision is already given; a log that cannot be written changes nothing
    if rows and decision == "ask":  # ASAG-441: the call waits on the person's answer; the value only
        from .hold import ANSWER_KIND
        rows = list(rows) + [{"kind": ANSWER_KIND, "link": ln, "answer": "pending"} for ln in dict.fromkeys(
            r.get("link") for r in rows if r.get("kind") == "mode" and r.get("action") == "ask" and r.get("link"))]
    if rows:
        try:
            band.write_run(root, event.get("session_id"), rows, record=record)
        except Exception:  # noqa: BLE001 (any failure here must leave the exit code 0, or the deny above is dropped)
            pass
    if info.get("step") is not None and decision in ("pass", "hold", "ask", "watch"):
        try:
            rec_info = info.get("record")
            extra = None
            if headless.is_headless(event) and isinstance(rec_info, dict) and \
                    not str(rec_info.get("confirmed_by") or "").strip():  # ASAG-397: the receipt reads unconfirmed
                extra = {"unconfirmed": True, "unconfirmed_why": headless.WHY}
            if decision == "ask" and event.get("tool_use_id"):  # its PostToolUse marks it ran (ASAG-439)
                extra = dict(extra or {}, tool_use_id=str(event.get("tool_use_id")))
            _write_receipt(root, event.get("session_id"), record, info, call, decision, verdict_ms, folder, extra)
        except Exception:  # noqa: BLE001 (the decision is given; a receipt that cannot be written changes nothing)
            pass
    return 0


def _event_name(stdin: str) -> Optional[str]:
    try:
        event = json.loads(stdin or "{}")
    except ValueError:
        return None
    return event.get("hook_event_name") if isinstance(event, dict) else None


def _logged_path(tool_input: Dict[str, Any], root: str) -> Optional[str]:
    """The path a logged call touched, relative to the project when it is inside it (ASAG-496: the close reads who
    wrote a file). None for a call with no path."""
    p = _path(tool_input, root)
    if not p:
        return None
    try:
        rel = os.path.relpath(p, root)
    except ValueError:
        return p
    return rel if not rel.startswith("..") else p




def written_paths(folder: str) -> List[Dict[str, Any]]:
    """ASAG-496 (X89, H81): the file writes the hook saw, from its own log — {session, path} per write. The close
    reads them to tell evidence written inside the run from evidence filed by the party that owes the check.
    ASAG-506 (X95): a shell call writes too, through the paths its command names. A log that cannot be read
    proves nothing: an empty list, never an error."""
    out: List[Dict[str, Any]] = []
    try:
        with open(os.path.join(folder, "hook.jsonl"), encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("session") is None:
                    continue
                if e.get("path") and str(e.get("tool")) in WRITE_TOOLS:
                    out.append({"session": e.get("session"), "path": str(e.get("path"))})
                for p in e.get("bash_writes") or []:
                    out.append({"session": e.get("session"), "path": str(p)})
    except OSError:
        pass
    return out


def _log_entries(folder: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    try:
        with open(os.path.join(folder, "hook.jsonl"), encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def unlisted_calls(folder: str, session: Any) -> List[Dict[str, Any]]:
    """ASAG-496 (X88, H80) with its ASAG-506 round (X94, B2): the calls that ran through a tool no step lists
    (read-only tools apart), from the hook's own log — what the close names on the Statement, the report and the
    Board. The closing session's own calls are named whatever their time; another session's calls are named when
    they ran after this session's first logged call — a subagent runs inside its parent's run, an older entry of
    an earlier run does not. A run whose closing session made no logged call of its own cannot window another
    session's entries: none are named (the residual named in the register). A log that cannot be read names
    nothing: an empty list, never an error."""
    entries = _log_entries(folder)
    own = [e for e in entries if e.get("session") == session]
    out = [e for e in own if e.get("decision") == "unlisted"]
    if own:
        start = min((str(e.get("ts") or "") for e in own), default="")
        for e in entries:
            if e.get("session") == session or e.get("decision") != "unlisted":
                continue
            ts = str(e.get("ts") or "")
            if not start or not ts or ts >= start:  # unreadable times name the call rather than hide it
                out.append(e)
    return out


def _since_confirm(rec: Dict[str, Any]) -> Optional[float]:
    try:
        at = datetime.datetime.fromisoformat(str(rec.get("confirmed_at")))
    except ValueError:
        return None
    at = at if at.tzinfo else at.replace(tzinfo=datetime.timezone.utc)
    return round((datetime.datetime.now(datetime.timezone.utc) - at).total_seconds(), 1)


def _write_receipt(root: str, session: Any, record: Optional[str], info: Dict[str, Any], call: int, decision: str,
                   verdict_ms: float, folder: str, extra: Optional[Dict[str, Any]] = None) -> None:
    """One line of `runs/<session>/receipts.jsonl` per bound hand-off: 0.2.0's receipt over the terms this step owes
    (only those), built once before the decision (`_receipt`), the hook's decision, the time to that verdict and the
    time since the person confirmed (0.3.0). The decision never reads this file."""
    from .band import _Run, _own_file
    rec, receipt = info["record"], info.get("receipt")
    if receipt is None:  # no receipt was built: none is written
        return
    line = {"ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "call": call,
            "step": info["step"], "kind": info.get("kind"), "decision": decision, "verdict_ms": verdict_ms,
            "since_confirm_s": _since_confirm(rec), **(extra or {}), "receipt": receipt.to_dict()}
    with _Run(root, session, make=True, record=record) as run:
        fd = _own_file(run, "receipts.jsonl", os.O_WRONLY | os.O_APPEND | os.O_CREAT)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")


def _receipt(root: str, hop: Dict[str, Any]) -> Tuple[Any, Optional[Tuple[Any, ...]]]:
    """The receipt over the terms this step owes, with the screen's lines and one grade per owed criterion
    (CORNERSTONE.md Mechanism lines 1 and 3; ASAG-290), and the grades, built once (ASAG-292). No follower and no
    command: the hook reaches no system, so a pointer is read as a file under the root and reaches at most a tool
    result. A delivery that cannot be read as a receipt gives its unreadable receipt and None (ASAG-295); a grading that fails gives the receipt
    without grades and None, which asks on a step that takes effect (`_short`)."""
    from . import grade
    from .receipt import passed_on, read_hop, with_grades
    from .screen import on_receipt
    rec = hop["record"]
    engine = {"commitments": [engine_view(c) for c in rec.get("commitments") or []]}
    try:
        receipt = read_hop(engine, hop.get("delivery") or {"values": hop["outputs"]}, hop=hop["step"],
                           owed=hop["owed"], record_ref="record.json")
    except Exception as e:  # noqa: BLE001 (the proof could not be established: the line says so, with no grade)
        return _unreadable(rec, hop["step"], hop["owed"], e), None
    receipt = on_receipt(receipt, _screened(root, engine, hop))
    if hop.get("kind") == "sets_terms":  # a brief passes the terms on; only a checked result is kept (ASAG-318)
        receipt = passed_on(receipt)
    try:
        grades = tuple(grade.check_grades(engine, receipt, root=root))
        grades, hop["marks"] = _measured(grades, rec, hop, root)
        return with_grades(receipt, [g.to_dict() for g in grades]), grades
    except Exception:  # noqa: BLE001 (the receipt is written without the grades rather than not at all)
        hop.pop("marks", None)
        return receipt, None


MEASURED_KEPT, MEASURED_LOST, MEASURED_NOT = "kept", "lost", "unchecked"


def _count_max(term: Dict[str, Any], crit: Any) -> Optional[Any]:
    """The `max` of a term whose criterion counts (`line_count`, `count_matches`) on the criterion's field, or None."""
    if not isinstance(crit.check, dict) or crit.check.get("kind") not in ("line_count", "count_matches"):
        return None
    spec = (term.get("limit") if isinstance(term.get("limit"), dict) else {}).get(crit.field or "")
    n = spec.get("max") if isinstance(spec, dict) else None
    return n if isinstance(n, (int, float)) and not isinstance(n, bool) else None


def _count_before(check: Dict[str, Any], root: str) -> Optional[Any]:
    """What a counting check measures before the call; a counted file that is not there yet counts 0 (ASAG-341, grill
    C3); None when it cannot be measured."""
    from .evidence import run_check
    m = run_check(check, root=root)
    if m.ran:
        return m.value
    path = str(check.get("path") or "")
    if path and not os.path.isabs(path) and not os.path.lexists(os.path.join(root, path)):
        return 0
    return None


def _measured(grades: Sequence[Any], rec: Dict[str, Any], hop: Dict[str, Any],
              root: str) -> Tuple[Tuple[Any, ...], Dict[Tuple[str, str], Tuple[Any, ...]]]:
    """The grades of owed criteria with a record check, read before the call as the call is decided (ASAG-341), and
    what each makes of the term's lines, (id, field) -> (status, reason, whether `carried_by` names the line):
    - a check on the file this file-tool call writes is not read before the call: its grade reads AFTER and its lines
      unchecked; it is measured at the next bound call (`_deferred`) and at the end;
    - a count with a `max`, owed at a step that takes effect: at the max before the call, it reads lost here (this
      call adds one more); with room left it passes and stays owed, never kept: the end measures it (grill C4);
    - any other check: `differs` reads lost, met reads kept, as code measured it.
    A criterion's lines are its own field and, when the term has a limit on the criterion's field, that limit."""
    from .commitment import Commitment
    from .grade import AFTER, DIFFERS, MET, TOOL_RESULT, GradeLine
    noted = set(rec.get(secure.NOTED) or [])
    terms: Dict[str, Tuple[Dict[str, Any], Any]] = {}
    for m in rec.get("commitments") or []:
        if isinstance(m, dict):
            try:
                c = Commitment.from_mapping(engine_view(m))
            except Exception:  # noqa: BLE001 (a term the engine cannot read is graded as before)
                continue
            terms[c.commitment_id] = (m, c)
    path, tool = str(hop.get("path") or ""), str(hop.get("tool") or "")
    result = hop.get("kind") == "takes_effect"
    out: List[Any] = []
    marks: Dict[Tuple[str, str], Tuple[Any, ...]] = {}
    for g in grades:
        term = terms.get(g.commitment_id)
        head, _, tail = g.field.partition(".")
        crit = term[1].criterion(tail) if term and head == "acceptance_criteria" else None
        check = crit.check if crit is not None else None
        if not isinstance(check, dict) or check.get("kind") == "command_exit" or g.commitment_id in noted:
            out.append(g)
            continue
        limit = term[0].get("limit") if isinstance(term[0].get("limit"), dict) else {}
        carried = _carried_fields(term[0])  # a key the step carries and leaves out stays lost (security round 2)
        fields = [g.field] + ([f"limit.{crit.field}"] if crit.field and isinstance(limit.get(crit.field), dict) else [])
        at = str(check.get("path") or "")
        if tool in WRITE_TOOLS and path and at and _same(path, os.path.join(root, at)):
            why = (f"{AFTER}: its check reads {at}, which this call writes; measured at the next bound call and at "
                   f"the end")
            out.append(GradeLine(g.commitment_id, g.field, g.agreed, None, AFTER, why))
            marks.update({(g.commitment_id, f): (MEASURED_NOT, why, f in carried) for f in fields})
            continue
        most = _count_max(term[0], crit)
        if result and most is not None:
            n = _count_before(check, root)
            if n is None:
                out.append(g)
                continue
            full = n >= most
            why = (f"room for its own entry: {at} holds {n} before this call, at most {most} agreed"
                   + ("; this call adds one more" if full else "; measured again at the end"))
            out.append(GradeLine(g.commitment_id, g.field, g.agreed, TOOL_RESULT, DIFFERS if full else MET, why, n))
            marks.update({(g.commitment_id, f): (MEASURED_LOST if full else MEASURED_NOT, why, f in carried)
                          for f in fields})
            continue
        if g.status == DIFFERS:
            marks.update({(g.commitment_id, f): (MEASURED_LOST, f"measured by code before this call: {g.reason}",
                                                 f in carried)
                          for f in fields})
        elif g.status == MET:
            marks.update({(g.commitment_id, f): (MEASURED_KEPT, f"measured by code before this call: {g.reason}",
                                                 f in carried)
                          for f in fields})
        out.append(g)
    return tuple(out), marks


def _marked(verdicts: List[Any], marks: Mapping[Tuple[str, str], Tuple[Any, ...]]) -> List[Any]:
    """Each verdict on a line a record check decided (`_measured`) reads what code measured: lost is a loss, decided
    as any other break (the term's setting, otherwise the mode); kept is kept; unchecked is neither (ASAG-341). A
    break code found in the call's own values stays: a check may add a loss, never remove one (security round 1,
    finding 1). A measured verdict carries the tool-result evidence grade (0.4.0, ASAG-427)."""
    import dataclasses
    from .drift import DROPPED, PRESERVED, UNDECLARED
    from .hold import holds
    out = []
    for v in verdicts:
        mark = marks.get((v.unit, v.field))
        # the key is not in the output and no `carried_by` names this line: the check decides (security round 2)
        missing = v.drift_class == DROPPED and v.missing_key and not (len(mark or ()) > 2 and mark[2])
        if mark is None or (mark[0] != MEASURED_LOST and holds(v) and not missing):  # adds a loss, never removes one
            out.append(v)
        elif mark[0] == MEASURED_LOST:
            out.append(dataclasses.replace(v, drift_class=DROPPED, trajectory=None, undecided=None, reason=mark[1],
                                           missing_key=None, evidence_grade="tool result"))
        elif mark[0] == MEASURED_KEPT:
            out.append(dataclasses.replace(v, drift_class=PRESERVED, trajectory=None, undecided=None, reason=mark[1],
                                           missing_key=None, evidence_grade="tool result"))
        else:
            out.append(dataclasses.replace(v, drift_class=None, trajectory=None, undecided=UNDECLARED, reason=mark[1],
                                           evidence_grade=None))
    return out


def _not_proven(verdicts: List[Any], prior: Sequence[Mapping[str, Any]]) -> List[Any]:
    """A missing value is NOT PROVEN (0.4.0, ASAG-427, Yuri's brief): a key this call's output does not hold never
    reads as a loss when nothing showed the value there before; the row carries the undecided NOT_PROVEN marker for
    the count, and keeps DROPPED for the hold, so a due term with no value still stops a step that takes effect. A
    value an earlier row of this run delivered and this call left out stays a loss: owed and gone. A verdict code
    measured keeps its class and grade: a check may add a loss, never remove one."""
    import dataclasses
    from .drift import DROPPED, FAITHFUL, NOT_PROVEN
    seen = {(r.get("unit"), r.get("field")) for r in prior or () if isinstance(r, dict)
            and (r.get("arrived") is not None or r.get("drift_class") in FAITHFUL)}
    out = []
    for v in verdicts:
        if v.drift_class == DROPPED and v.missing_key and (v.unit, v.field) not in seen \
                and v.undecided != NOT_PROVEN and v.evidence_grade != "tool result":
            v = dataclasses.replace(v, undecided=NOT_PROVEN, evidence_grade=None,
                                    reason=v.reason + "; not proven: nothing arrived, and nothing showed it "
                                                      "there before")
        out.append(v)
    return out


def _agreed_grades(verdicts: List[Any], grades: Optional[Sequence[Any]]) -> List[Any]:
    """Each verdict whose field the receipt graded carries the grade the record agrees (0.4.0, ASAG-427): the
    criterion's `agreed grade`, so the count can tell a self-report the record accepted from one it did not."""
    import dataclasses
    agreed = {}
    for g in grades or ():
        agreed[(str(getattr(g, "commitment_id", "")), str(getattr(g, "field", "")))] = getattr(g, "agreed", None)
    out = []
    for v in verdicts:
        want = agreed.get((str(v.unit), str(v.field)))
        if want is not None and getattr(v, "agreed_grade", None) != want:
            v = dataclasses.replace(v, agreed_grade=want)
        out.append(v)
    return out


def _carried_fields(term: Dict[str, Any]) -> set:
    """The field paths the term's `carried_by` names: values the step's output carries under a key."""
    carried = term.get("carried_by")
    if isinstance(carried, dict):
        return {str(f) for f in carried}
    if isinstance(carried, list):
        return {str(x.get("field")) for x in carried if isinstance(x, dict) and x.get("field")}
    return set()


def _deferred(root: str, session: Any, found: Located, owed: Sequence[str]) -> List[str]:
    """The terms whose check an earlier call of this task left to be measured after its write (`_measured`) and that
    no later call measured: the next bound call measures them (ASAG-341)."""
    from .band import _Run, _own_file
    from .grade import AFTER
    record = None if found.how == "project" else str(found.folder)
    try:
        with _Run(root, session, make=False, record=record) as run, \
                os.fdopen(_own_file(run, "receipts.jsonl", os.O_RDONLY), encoding="utf-8") as f:
            rows = [json.loads(x) for x in f if x.strip()]
    except (OSError, ValueError):
        return []
    last: Dict[str, str] = {}
    for r in rows:
        for g in ((r.get("receipt") or {}).get("grades") or []) if isinstance(r, dict) else []:
            if isinstance(g, dict) and g.get("commitment_id"):
                last[str(g["commitment_id"])] = str(g.get("status"))
    return [cid for cid, status in last.items() if status == AFTER and cid not in owed]


def _unreadable(rec: Dict[str, Any], step: str, owed: List[str], e: BaseException) -> Any:
    """The one receipt of a bound hand-off whose delivery could not be read (ASAG-295; CORNERSTONE.md Mechanism line
    3): each owed term unchecked, the reason in the hook's own words (the error's class and message), never the
    delivery's text."""
    from .receipt import unreadable
    engine = {"commitments": [engine_view(c) for c in rec.get("commitments") or []]}
    why = f"the delivery could not be read, so nothing could be proven: {type(e).__name__}: {' '.join(str(e).split())}"
    return unreadable(engine, hop=step, owed=owed, why=why, record_ref="record.json")


def _screened(root: str, engine: Dict[str, Any], info: Dict[str, Any]) -> tuple:
    """The screen's lines over the text the bound call leaves (ASAG-288; part 9a, D-322): each line of it stating a
    typed value of an owed term that differs from the record. They go on the receipt only; the decision never reads
    them. A call whose text cannot be known, or a screen that fails, writes no screened line."""
    from .screen import screen
    path = str(info.get("path") or "")
    try:
        with open(path, encoding="utf-8") as f:
            current: Optional[str] = f.read()
    except (OSError, ValueError):
        current = None
    text, _ = _left_text(str(info.get("tool") or ""), info.get("tool_input") or {}, current)
    if text is None:
        return ()
    name = os.path.relpath(path, root) if path else "the call"
    try:
        return screen(engine, {name: text}, owed=info["owed"])
    except Exception:  # noqa: BLE001 (the receipt is written without the screen rather than not at all)
        return ()


def _stop(stdin: str, root: str, folder: str, record: Optional[str]) -> int:
    """Claude Code's Stop event: write the session's Statement from its receipts (outcome.py). A turn that ends
    while the record is still a draft — the run is waiting for the person's confirm — ends with the paused line, so
    a waiting run never reads as finished (ASAG-367). A turn that ends on a confirmed record with no checked step
    yet — no close can be tallied — states the confirm it reads from record.json now, so the turn never ends on an
    earlier turn's stale paused words (ASAG-443). Always exit 0 and never print a decision: a Stop hook that
    exits 2 or answers "block" would keep the agent working."""
    try:
        rec = _load(folder, "record.json")
    except Exception:  # noqa: BLE001 (a record that cannot be read changes no ending)
        rec = None
    if isinstance(rec, dict) and (not str(rec.get("confirmed_by") or "").strip() or stale(folder, rec)):
        # ASAG-371: the one question is named — the changed plan when an amendment awaits the person, else the plan
        from .endings import paused
        question = ("Do you approve the changed plan? Allow at the hook dialog, or type `! as-agreed confirm`."
                    if stale(folder, rec) else
                    "Do you approve this plan? Allow at the hook dialog, or type `! as-agreed confirm`.")
        print(json.dumps({"systemMessage": f"as-agreed: {paused(question=question)}"}, ensure_ascii=False))
        return 0
    try:
        event = json.loads(stdin or "{}")
        try:  # ASAG-441: the person's No at an ask is in the ledger before the close reads it
            _mark_refused(root, event.get("session_id"), record, event.get("transcript_path"))
        except Exception:  # noqa: BLE001 (an answer that cannot be written leaves the term not proven)
            pass
        from .outcome import write_session
        closed = write_session(root, event.get("session_id"), folder, record=record)
    except Exception as e:  # noqa: BLE001 (the end of a turn is never stopped by the Statement)
        print(f"as-agreed could not write the Statement: {type(e).__name__}", file=sys.stderr)
        return 0
    if closed:
        page, line, report = closed  # ASAG-373: the close line is code's, one tally with the pages it just
        # regenerated; ASAG-374: the run report — the page the person keeps and acts from — travels with it
        print(json.dumps({"systemMessage": f"as-agreed: {line} The Statement of this task is {page}. "
                                          f"Your run report is {report}"},
                         ensure_ascii=False))
    elif isinstance(rec, dict) and str(rec.get("confirmed_by") or "").strip():
        # ASAG-443 (Tester's walk of `469d137`, finding 2): Esc at the confirm dialog, then Allow — the confirm
        # landed mid-turn, but with no checked step there is no close, and the turn's last As-Agreed word stayed
        # the earlier turn's paused line; the agent trusted that stale turn state and asked for the confirm again.
        # The turn end reads the confirm from record.json now, never from the turn: the fresh state is the word.
        where = f"{FOLDER}/" if record is None else os.path.join(folder, "")
        print(json.dumps({"systemMessage": f"as-agreed: the record in {where}record.json is confirmed by "
                                          f"{rec.get('confirmed_by')} at {rec.get('confirmed_at')}; nothing was "
                                          f"checked yet, so there is no Statement to read"},
                         ensure_ascii=False))
    return 0
