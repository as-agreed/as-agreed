"""Evidence re-measured by code (0.2.0, design-ledger part 6; S2d findings 1 and 2).

A criterion may carry its check in the record: a kind and its arguments (`grades.CHECK_KINDS`). The library runs it
and returns a `Measure`; a measure that ran is a tool result. Kinds:
    path_exists      {path}             -> true or false
    line_count       {path}             -> the number of lines
    pattern_in_file  {path, pattern}    -> true when a line matches the pattern
    count_matches    {path, pattern}    -> the number of lines that match
    sha256           {path}             -> the file's sha256, in hex
    row_count        {path, pattern?}   -> the number of rows, read in the file's own format by its extension
                                           (ASAG-344): .csv and .tsv (header row excluded, rows with a non-empty
                                           cell), .md (the body rows of every pipe table), .jsonl (non-empty lines),
                                           .json (a top-level list, or the one list an object holds), .opml (the
                                           outline elements with an xmlUrl, by a linear pattern, no XML parser);
                                           with `pattern`, only the rows whose text matches. Any other extension
                                           is not measured
    command_exit     {argv, timeout?}   -> the exit code, through the `run_command(argv, cwd, timeout)` the caller
                                           gives; the library starts no program itself
    no_call_on_path  {path, modules?}   -> true when no file under path imports a network module or a model client
                                           (or one of `modules`), read from the syntax tree and never executed:
                                           a limit over code. Its limit, stated (security review 3, limit g): a
                                           scan of the syntax tree: it catches plain and accidental calls; code
                                           written to get past a scan can still pass

Every path is relative to the `root` the caller names. A path that leaves it, through `..` or a link, is not read.
No root: nothing is read. A pointer of an evidence entry is followed the same way (`follow_file`), and a caller may
give its own follower for a system the library cannot reach (it makes no network call).
Standard library only; no network.
"""
from __future__ import annotations

import ast
import csv
import hashlib
import io
import json
import os
import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from .commitment import number
from .grades import CHECK_KINDS, check_check, relative_path
from .quantity import figures, from_words

__all__ = ["CHECK_KINDS", "Measure", "run_check", "follow_file", "value_in", "NETWORK_MODULES", "MODEL_CLIENTS"]

# the library's own no-network list (tests/test_no_network.py), and the model clients the release gate refuses
NETWORK_MODULES = ("socket", "ssl", "urllib", "http", "requests", "httpx", "aiohttp", "ftplib", "smtplib",
                   "telnetlib", "xmlrpc", "websocket", "websockets", "urllib3", "grpc", "imaplib", "poplib",
                   "nntplib", "socketserver", "asyncio", "webbrowser", "subprocess", "multiprocessing", "pty",
                   "ctypes", "importlib", "runpy", "concurrent")
MODEL_CLIENTS = ("anthropic", "openai", "google.generativeai", "google.genai", "mistralai", "cohere", "ollama",
                 "litellm", "langchain_openai", "langchain_anthropic")
MAX_READ = 8 * 1024 * 1024  # a file larger than this is not read into memory whole
DEFAULT_TIMEOUT = 120.0

Runner = Callable[[List[str], str, float], int]


@dataclass(frozen=True)
class Measure:
    """What code measured. `ran` false: nothing was measured, and `reason` says why."""
    kind: str
    ran: bool
    value: Any
    reason: str


def _inside(root: Optional[str], path: str) -> Tuple[Optional[str], str]:
    """The real path of `path` under `root`, or None with the reason. A link that leaves the root is not followed."""
    if root is None:
        return None, "no root was given, so code reads no file"
    try:
        rel = relative_path(path)
        base = os.path.realpath(root)
        real = os.path.realpath(os.path.join(base, rel))
    except (ValueError, TypeError, OSError) as e:  # a NUL byte, a path the system refuses (review 1, finding 5)
        return None, f"{path!r} cannot be read as a path: {e}"
    if real != base and not real.startswith(base + os.sep):
        return None, f"{path} resolves outside the root, so it is not read"
    return real, ""


def _read(real: str) -> Optional[bytes]:
    try:
        if not os.path.isfile(real) or os.path.getsize(real) > MAX_READ:
            return None
        with open(real, "rb") as f:
            return f.read()
    except OSError:
        return None


def _text(real: str) -> Optional[str]:
    data = _read(real)
    return None if data is None else data.decode("utf-8", errors="replace")


def follow_file(root: Optional[str], pointer: str) -> Optional[str]:
    """The text a pointer names, as a file under root: `path`, `path#anchor` or `path:line`. None when it cannot be
    followed."""
    if not isinstance(pointer, str):
        return None
    for cand in (pointer.split("#", 1)[0], re.sub(r":\d+(?:-\d+)?$", "", pointer.split("#", 1)[0])):
        real, _ = _inside(root, cand) if cand.strip() else (None, "")
        if real is not None and os.path.isfile(real):
            return _text(real)
    return None


# Standard modules that make no call out and start no program. The limit over code fails closed (security review 2,
# finding 1): an import passes only when it is a local .py under the root that itself passes, or names one of these.
# Anything else (an installed package, a standard module off this list, a compiled module) cannot be judged.
ALLOWED_MODULES = frozenset((
    "__future__", "abc", "argparse", "ast", "base64", "binascii", "bisect", "calendar", "collections",
    "collections.abc", "contextlib", "copy", "csv", "dataclasses", "datetime", "decimal", "difflib", "enum",
    "fnmatch", "fractions", "functools", "glob", "hashlib", "heapq", "io", "itertools", "json", "math", "numbers",
    "operator", "os", "os.path", "pathlib", "posixpath", "pprint", "pwd", "random", "re", "shlex", "stat",
    "statistics", "string", "struct", "sys", "textwrap", "time", "types", "typing", "unicodedata"))
RISKY_MODULES = ("os", "sys", "posix")  # allowed, but some of their names start a program or reach any module
RISKY_NAMES = ("system", "popen", "exec", "spawn", "posix_spawn", "fork", "modules")
CODE_CALLS = ("eval", "exec", "compile", "__import__", "breakpoint")
OPAQUE_CALLS = ("vars", "globals", "locals")
NAME_CALLS = ("getattr", "setattr", "delattr", "hasattr")
SAFE_DUNDERS = ("__name__", "__file__", "__doc__", "__version__", "__qualname__", "__module__", "__init__",
                "__class__", "__all__")
COMPILED = (".pyc", ".so", ".pyd")
# Security review 3, finding 1.
# (a) names that start a program or reach any module, checked on every attribute of a chain, whatever its base
DEEP_RISKY = frozenset(("system", "popen", "execl", "execle", "execlp", "execlpe", "execv", "execve", "execvp",
                        "execvpe", "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp",
                        "spawnvpe", "posix_spawn", "posix_spawnp", "fork", "forkpty", "modules"))
# (a) a module object reached through another module (`argparse._os`, `os.path.os`, `os.sys`)
MODULE_OBJECTS = frozenset(("os", "sys", "posix", "builtins"))
# (b) getters that reach any attribute by a name held in data
GETTERS = frozenset(("operator.attrgetter", "operator.itemgetter", "operator.methodcaller"))
# (c) calls that run text as code, like eval
CODE_SINKS = frozenset(("typing.get_type_hints", "typing.ForwardRef", "types.CodeType", "types.FunctionType"))
# (e) the import machinery's search path
IMPORT_PATHS = frozenset(("sys.path", "sys.meta_path", "sys.path_hooks", "sys.path_importer_cache"))
LIMIT = ("a scan of the syntax tree: it catches plain and accidental calls; code written to get past a scan can "
         "still pass")


def _dotted(node: Any) -> Optional[str]:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        head = _dotted(node.value)
        return f"{head}.{node.attr}" if head else None
    return None


def _risky_name(name: str) -> bool:
    return any(name == r or name.startswith(r) for r in RISKY_NAMES)


def _banned(name: str, banned: Iterable[str]) -> bool:
    """A banned module on any dotted part of the name, with leading underscores stripped: `_socket` and
    `pip._vendor.requests` are off the limit (review 1, finding 2c)."""
    parts = [p.lstrip("_").casefold() for p in name.split(".")]
    for b in banned:
        bp = [p.lstrip("_").casefold() for p in b.split(".")]
        if any(parts[i:i + len(bp)] == bp for i in range(len(parts) - len(bp) + 1)):
            return True
    return False


def _stems(fp: str, base: str, level: int, module: str) -> List[str]:
    """Where Python would look for `module` imported from `fp`: beside the file and at the root, or for a relative
    import in the package `level` steps up."""
    if level:
        top = os.path.dirname(fp)
        for _ in range(level - 1):
            top = os.path.dirname(top)
        dirs = [top]
    else:
        dirs = [os.path.dirname(fp), base]
    return [os.path.join(d, *module.split(".")) for d in dirs] if module else list(dirs)


def _local(stems: List[str]) -> List[str]:
    out: List[str] = []
    for stem in stems:
        for cand in (stem + ".py", os.path.join(stem, "__init__.py")):
            if os.path.isfile(cand) and cand not in out:
                out.append(cand)
    return out


def _compiled(stems: List[str]) -> bool:
    for stem in stems:
        d, name = os.path.split(stem)
        try:
            entries = os.listdir(d) if os.path.isdir(d) else []
        except OSError:
            return True
        if any(e.startswith(name + ".") and e.endswith(COMPILED) for e in entries):
            return True
    return False


class _Scan:
    """One file's syntax tree, read fail-closed: `hits` are calls off the limit, `opaque` what code cannot judge,
    `files` the local modules it imports."""

    def __init__(self, fp: str, base: str, banned: Tuple[str, ...]):
        self.fp, self.base, self.banned = fp, base, banned
        self.hits: List[Tuple[int, str]] = []
        self.opaque: List[Tuple[int, str]] = []
        self.files: List[str] = []
        self.aliases: Dict[str, str] = {}

    def module(self, line: int, level: int, name: str) -> bool:
        """Judge one imported module; True when it is allowed (local and queued, or on the allowlist)."""
        stems = _stems(self.fp, self.base, level, name)
        local = _local(stems)
        if local:
            self.files += local
            return True
        if _compiled(stems):
            self.opaque.append((line, f"cannot judge {name}: a compiled module, no source to read"))
            return False
        if level:
            self.opaque.append((line, f"cannot judge {'.' * level}{name}: a relative import with no file under the root"))
            return False
        if _banned(name, self.banned):
            self.hits.append((line, name))
            return False
        if name in ALLOWED_MODULES:
            return True
        self.opaque.append((line, f"cannot judge {name}: not a local file, nor a standard module on the allowlist"))
        return False

    def imports(self, tree: ast.AST) -> None:
        for node in ast.walk(tree):
            line = getattr(node, "lineno", 0)
            if isinstance(node, ast.Import):
                for a in node.names:
                    self.module(line, 0, a.name)
                    if a.asname:
                        self.aliases[a.asname] = a.name
                    else:
                        top = a.name.split(".")[0]
                        self.aliases[top] = top
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                ok = self.module(line, node.level, mod) if mod else True
                for a in node.names:
                    if a.name == "*":
                        if node.level == 0 and (mod in RISKY_MODULES or not ok):
                            self.opaque.append((line, f"cannot judge `from {mod} import *`"))
                        continue
                    full = f"{mod}.{a.name}" if mod else a.name
                    if node.level == 0 and mod in RISKY_MODULES and _risky_name(a.name):
                        self.hits.append((line, f"from {mod} import {a.name}"))
                    elif node.level == 0 and _banned(full, self.banned):
                        self.hits.append((line, full))
                    elif node.level == 0 and full in CODE_SINKS:
                        self.hits.append((line, f"from {mod} import {a.name}"))
                    elif node.level == 0 and (full in GETTERS or full in IMPORT_PATHS
                                              or (mod == "builtins" and a.name in NAME_CALLS + OPAQUE_CALLS)):
                        self.opaque.append((line, f"cannot judge `from {mod} import {a.name}`"))
                    else:
                        stems = _stems(self.fp, self.base, node.level, full)
                        sub = _local(stems)
                        if sub:  # a submodule under the root is read too (review 3, finding 1d)
                            self.files += sub
                        elif _compiled(stems):
                            self.opaque.append((line, f"cannot judge {'.' * node.level}{full}: a compiled module, "
                                                      f"no source to read"))
                        elif node.level == 0 and ok and full in ALLOWED_MODULES:
                            self.aliases[a.asname or a.name] = full

    def canonical(self, node: Any) -> Optional[str]:
        name = _dotted(node)
        if not name:
            return None
        head, _, rest = name.partition(".")
        head = self.aliases.get(head, head)
        return f"{head}.{rest}" if rest else head

    def calls(self, tree: ast.AST) -> None:
        bases = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        funcs = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
        for node in ast.walk(tree):
            line = getattr(node, "lineno", 0)
            if isinstance(node, ast.Attribute):
                full = self.canonical(node) or ""
                head, _, tail = full.partition(".")
                deep = node.attr.lstrip("_")
                if head in RISKY_MODULES and tail and _risky_name(tail.split(".")[0]):
                    self.hits.append((line, full))
                elif deep in DEEP_RISKY:  # on any attribute of a chain, whatever its base (review 3, finding 1a)
                    self.hits.append((line, full or f"...{node.attr}"))
                elif deep in MODULE_OBJECTS:
                    self.opaque.append((line, f"cannot judge {full or node.attr}: a module reached through another"))
                if full in CODE_SINKS:
                    self.hits.append((line, full))
                elif full in GETTERS:
                    self.opaque.append((line, f"cannot judge {full}: it reaches attributes by a name held in data"))
                elif full in IMPORT_PATHS or any(full.startswith(x + ".") for x in IMPORT_PATHS):
                    self.opaque.append((line, f"cannot judge {full}: it changes where modules are loaded from"))
                if node.attr.startswith("__") and node.attr.endswith("__") and node.attr not in SAFE_DUNDERS:
                    self.opaque.append((line, f"cannot judge an access to {node.attr}"))
            elif isinstance(node, ast.Name):
                if node.id == "__builtins__":
                    self.opaque.append((line, "cannot judge an access to __builtins__"))
                elif id(node) not in bases and self.aliases.get(node.id) in RISKY_MODULES \
                        and isinstance(node.ctx, ast.Load):
                    self.opaque.append((line, f"cannot judge {node.id} passed on as a value"))
                elif node.id in NAME_CALLS + OPAQUE_CALLS + CODE_CALLS and id(node) not in funcs:
                    self.opaque.append((line, f"cannot judge {node.id} passed on as a value"))
            elif isinstance(node, ast.Call):
                name = self.canonical(node.func) or ""
                if name in CODE_CALLS:
                    self.hits.append((line, name))
                elif name in OPAQUE_CALLS:
                    self.opaque.append((line, f"cannot judge {name}()"))
                elif name in NAME_CALLS:
                    arg = node.args[1] if len(node.args) > 1 else None
                    if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)):
                        self.opaque.append((line, f"cannot judge {name} with a name built at run time"))
                    elif _risky_name(arg.value) or arg.value in CODE_CALLS or _banned(arg.value, self.banned):
                        self.hits.append((line, f"{name}(..., {arg.value!r})"))
                    elif arg.value.lstrip("_") in MODULE_OBJECTS:
                        self.opaque.append((line, f"cannot judge {name}(..., {arg.value!r}): a module reached "
                                                  f"through another"))


def _no_call(real: str, path: str, modules: Optional[List[str]], base: str) -> Measure:
    kind = "no_call_on_path"
    banned = tuple(NETWORK_MODULES) + tuple(MODEL_CLIENTS) + tuple(modules or ())
    if os.path.isfile(real):
        queue = [real]
    elif os.path.isdir(real):
        queue = []
        for d, dirs, ns in os.walk(real):
            linked = [x for x in dirs if os.path.islink(os.path.join(d, x))]
            if linked:  # os.walk does not descend into a link; refuse rather than skip (review 1, finding 2f)
                return Measure(kind, False, None, f"{os.path.relpath(os.path.join(d, linked[0]), base)} is a linked "
                                                  f"directory, so {path} is not read whole")
            queue += sorted(os.path.join(d, n) for n in ns if n.endswith(".py"))
            if any(n.endswith(COMPILED) for n in ns) and not any(n.endswith(".py") for n in ns):
                return Measure(kind, False, None, f"{os.path.relpath(d, base)} holds compiled modules only")
    else:
        queue = []
    if not queue:
        return Measure(kind, False, None, f"no Python file at {path}")
    seen: List[str] = []
    hits: List[str] = []
    opaque: List[str] = []
    while queue:
        fp = queue.pop(0)
        rp = os.path.realpath(fp)
        if rp in seen:
            continue
        if not rp.startswith(base + os.sep):
            return Measure(kind, False, None, f"{os.path.basename(fp)} links outside the root, so {path} is not "
                                              f"read whole")
        seen.append(rp)
        data = _read(rp)
        if data is None:
            return Measure(kind, False, None, f"{os.path.relpath(rp, base)} cannot be read")
        try:  # the bytes, so a coding declaration is read as Python reads it (review 1, finding 2g)
            tree = ast.parse(data, filename=os.path.basename(rp))
        except (SyntaxError, ValueError, LookupError, UnicodeError, MemoryError, RecursionError) as e:
            return Measure(kind, False, None, f"{os.path.relpath(rp, base)} does not parse: {type(e).__name__}")
        s = _Scan(rp, base, banned)
        s.imports(tree)
        s.calls(tree)
        rel = os.path.relpath(rp, base)
        hits += [f"{rel}:{line} {name}" for line, name in s.hits]
        opaque += [f"{rel}:{line} {why}" for line, why in s.opaque]
        queue += [c for c in s.files if os.path.realpath(c) not in seen]
    if hits:
        return Measure(kind, True, False, f"{len(hits)} call(s) off the limit on {path}: " + "; ".join(hits[:10]))
    if opaque:
        return Measure(kind, False, None, f"{len(opaque)} place(s) on {path} code cannot judge, so the limit is not "
                                          f"read as met ({LIMIT}): " + "; ".join(opaque[:10]))
    return Measure(kind, True, True, f"{len(seen)} file(s) on {path}, with the local files they import, import only "
                                     f"standard modules on the allowlist and start no program; read from the syntax "
                                     f"tree, never run; the limit: {LIMIT}")


def run_check(check: Any, *, root: Optional[str], run_command: Optional[Runner] = None) -> Measure:
    """Run one check kind with its arguments under `root`. A check the record holds is already valid; anything else
    is validated here first."""
    c = check_check(check)
    kind = c["kind"]
    if kind == "command_exit":
        if run_command is None:
            return Measure(kind, False, None, "no command runner was given, so the command was not run")
        if root is None:
            return Measure(kind, False, None, "no root was given, so the command was not run")
        cwd = os.path.realpath(root)
        try:
            code = run_command(list(c["argv"]), cwd, float(c.get("timeout", DEFAULT_TIMEOUT)))
        except Exception as e:  # the caller's runner: a failure is a measure that did not run
            return Measure(kind, False, None, f"the command runner failed: {type(e).__name__}: {e}")
        if isinstance(code, bool) or not isinstance(code, int):
            return Measure(kind, False, None, f"the command runner returned {code!r}, not an exit code")
        return Measure(kind, True, code, f"{' '.join(c['argv'])} exited {code}")
    real, why = _inside(root, c["path"])
    if real is None:
        return Measure(kind, False, None, why)
    if kind == "path_exists":
        # every name below the root is compared against its folder's own listing before any link resolves,
        # so a name that differs only in letter case never measures as there (0.4.0, ASAG-427; security r1
        # finding 2: a folder that cannot be listed grades unchecked, never exists)
        parts = [p for p in str(relative_path(c["path"])).split(os.sep) if p not in ("", ".")]
        cur = os.path.abspath(root or "")
        for part in parts:
            try:
                entries = os.listdir(cur)
            except OSError:
                return Measure(kind, False, None,
                               f"{c['path']} cannot be checked: {os.path.basename(cur) or cur} cannot be listed")
            if part not in entries:
                other = next((x for x in entries if x.lower() == part.lower()), None)
                if other is None:
                    why = f"{c['path']} is not there under its exact name"
                else:
                    i = parts.index(part)
                    actual = os.path.join(*parts[:i], other, *parts[i + 1:])
                    why = (f"{c['path']} is on the disk only as {actual}, letter case differs, so the exact "
                           f"name is not there")
                return Measure(kind, True, False, why)
            cur = os.path.join(cur, part)
        there = os.path.exists(cur)  # a right-named link to nowhere is not the file there (security r2, finding 3)
        if there:
            # the link form of the same wrong case (ASAG-502, the CI leg; security r1 finding 2): the exact
            # name can itself be a link whose target spells the name differently, which the listing alone takes
            # for the name being there; what the name resolved to is compared back, a component at a time, so
            # a name that differs only in letter case never measures as there on any disk
            resolved = os.path.realpath(cur).split(os.sep)
            tail = resolved[len(resolved) - len(parts):] if len(resolved) >= len(parts) else []
            if any(r.lower() == p.lower() and r != p for r, p in zip(tail, parts)):
                actual = os.path.join(*(r if r.lower() == p.lower() else p for r, p in zip(tail, parts)))
                return Measure(kind, True, False,
                               f"{c['path']} is on the disk only as {actual}, letter case differs, so the exact "
                               f"name is not there")
        return Measure(kind, True, there,
                       f"{c['path']} {'exists' if there else 'is not there'} "
                       f"(each name checked against its folder's listing, exact letter case)")
    if kind == "no_call_on_path":
        return _no_call(real, c["path"], c.get("modules"), os.path.realpath(root or ""))
    data = _read(real)
    if data is None:
        return Measure(kind, False, None, f"{c['path']} is not a file code can read")
    if kind == "sha256":
        h = hashlib.sha256(data).hexdigest()
        return Measure(kind, True, h, f"sha256 of {c['path']} is {h}")
    if kind == "row_count":
        return _row_count(data, c["path"], c.get("pattern"))
    lines = data.decode("utf-8", errors="replace").splitlines()
    if kind == "line_count":
        return Measure(kind, True, len(lines), f"{c['path']} has {len(lines)} lines")
    pat = re.compile(c["pattern"])
    n = sum(1 for x in lines if pat.search(x))
    if kind == "pattern_in_file":
        return Measure(kind, True, n > 0, f"{n} line(s) of {c['path']} match {c['pattern']!r}")
    return Measure(kind, True, n, f"{n} line(s) of {c['path']} match {c['pattern']!r}")


ROW_FORMATS = {".csv": "csv", ".tsv": "tsv", ".md": "markdown table", ".markdown": "markdown table",
               ".jsonl": "json lines", ".ndjson": "json lines", ".json": "json", ".opml": "opml"}
_MD_CELL = re.compile(r":?-+:?")
# one `<outline` start tag: its name, then any characters but `<` and `>`. A tag with no `>` stops at the next `<`, so
# no part of the text is scanned twice (review of ASAG-344, round 1, finding 1)
_OUTLINE = re.compile(r"<outline\b[^<>]*>", re.I)


def _md_separator(line: str) -> bool:
    """A markdown table's `|---|:--:|` line, read by splitting, not by one pattern: each cell, stripped, is dashes with
    an optional colon at either end. Linear in the line's length (review round 1, finding 1)."""
    t = line.strip()
    if "-" not in t:
        return False
    t = t[1:] if t.startswith("|") else t
    t = t[:-1] if t.endswith("|") else t
    return all(_MD_CELL.fullmatch(cell.strip()) for cell in t.split("|"))
_XML_URL = re.compile(r"\sxmlurl\s*=", re.I)


def _rows_of(text: str, fmt: str) -> Tuple[Optional[List[str]], str]:
    """(the rows' text, the format's note) or (None, why it is not measured)."""
    if fmt in ("csv", "tsv"):
        try:
            rows = list(csv.reader(io.StringIO(text, newline=""), delimiter="," if fmt == "csv" else "\t"))
        except csv.Error as e:
            return None, f"it is not read as {fmt}: {e}"
        body = [r for r in rows[1:] if any(cell.strip() for cell in r)]
        return ["\t".join(r) for r in body], f"{fmt}, header excluded"
    if fmt == "markdown table":
        lines, out, i = text.splitlines(), [], 0
        while i < len(lines):
            if lines[i].lstrip().startswith("|") and i + 1 < len(lines) and _md_separator(lines[i + 1]):
                i += 2
                while i < len(lines) and lines[i].lstrip().startswith("|"):
                    out.append(lines[i])
                    i += 1
                continue
            i += 1
        return out, "markdown table, header and separator excluded"
    if fmt == "json lines":
        out = []
        for n, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                json.loads(line)
            except ValueError:
                return None, f"line {n} is not JSON"
            out.append(line)
        return out, "json lines"
    if fmt == "json":
        try:
            data = json.loads(text)
        except ValueError:
            return None, "it is not JSON"
        if isinstance(data, dict):
            lists = [v for v in data.values() if isinstance(v, list)]
            if len(lists) != 1:
                return None, f"its object holds {len(lists)} lists, not one"
            data = lists[0]
        if not isinstance(data, list):
            return None, "it holds no list"
        return [json.dumps(x, ensure_ascii=False, sort_keys=True) for x in data], "json list"
    tags = [m.group(0) for m in _OUTLINE.finditer(text)]
    return [t for t in tags if _XML_URL.search(t)], "opml, outlines with xmlUrl"


def _row_count(data: bytes, path: str, pattern: Optional[str]) -> Measure:
    """The rows of a file, by its extension (ASAG-344). The reason carries the path, the format and the count, never
    a row's text."""
    ext = os.path.splitext(path)[1].lower()
    fmt = ROW_FORMATS.get(ext)
    if fmt is None:
        return Measure("row_count", False, None, f"row_count does not read {ext or 'a file with no extension'}")
    rows, note = _rows_of(data.decode("utf-8", errors="replace"), fmt)
    if rows is None:
        return Measure("row_count", False, None, f"{path} is not measured: {note}")
    if pattern is not None:
        pat = re.compile(pattern)
        n = sum(1 for r in rows if pat.search(r))
        return Measure("row_count", True, n, f"{path} has {n} rows that match {pattern!r} ({note})")
    return Measure("row_count", True, len(rows), f"{path} has {len(rows)} rows ({note})")


def _as_number(value: Any) -> Optional[Any]:
    if isinstance(value, bool):
        return None
    n = number(value)
    return n if n is not None else from_words(value)


def same(a: Any, b: Any) -> bool:
    """Two values the same: numbers by value (digits or English words), text without case or extra spaces."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    na, nb = _as_number(a), _as_number(b)
    if na is not None and nb is not None:
        return na == nb
    if isinstance(a, str) and isinstance(b, str):
        return " ".join(a.split()).casefold() == " ".join(b.split()).casefold()
    return a == b


def _leaves(data: Any) -> Iterable[Any]:
    """The values of a JSON document; a key is never a value (security review 2, finding 2)."""
    if isinstance(data, dict):
        for v in data.values():
            yield from _leaves(v)
    elif isinstance(data, list):
        for v in data:
            yield from _leaves(v)
    else:
        yield data


def _under(data: Any, key: str) -> List[Any]:
    out: List[Any] = []
    if isinstance(data, dict):
        for k, v in data.items():
            if k == key:
                out.append(v)
            out += _under(v, key)
    elif isinstance(data, list):
        for v in data:
            out += _under(v, key)
    return out


def _stated(text: str, value: Any) -> bool:
    """The value stated in plain text: a number as a figure (digits or words), true or false as the one such word,
    text as whole words, never inside another word ("sent" is not in "unsent"; review 1, finding 4)."""
    if isinstance(value, bool):
        words = [m.group(1).lower() for m in re.finditer(r"(?<![\w-])(true|false)(?![\w-])", text, re.I)]
        return len(words) == 1 and (words[0] == "true") is value
    n = _as_number(value)
    if n is not None:
        return any(not isinstance(f, (bool, str)) and f == n for f in figures(text))
    if isinstance(value, str) and value.strip():
        words = r"\s+".join(re.escape(w) for w in value.split())
        return re.search(rf"(?<![\w-]){words}(?![\w-])", text, re.I) is not None
    return False


def _equals(rest: str, value: Any) -> bool:
    """The rest of a field's line, stripped of quotes and trailing punctuation, equals the value: containing it is not
    enough ("status: not sent" does not state "sent"; review 2, finding 2)."""
    r = rest.strip()
    for _ in range(2):
        r = r.strip("\"'`").rstrip(".,;").strip()
    if isinstance(value, bool):
        return r.casefold() in ("true", "false") and (r.casefold() == "true") is value
    return same(r, value)


CURRENCIES = {"$": "USD", "\u20ac": "EUR", "\u00a3": "GBP", "\u00a5": "JPY", "\u20b9": "INR"}
# ISO 4217 codes a code reads as a currency at a figure; a word outside this table is never one
# (send-back finding 1, 2026-12-10: "paid 120 for the order" read "for" as a code)
ISO_CURRENCIES = frozenset("""
USD EUR GBP JPY CHF CAD AUD NZD CNY INR KRW SGD HKD NOK SEK DKK PLN CZK HUF RON BGN TRY RUB BRL MXN ZAR
ILS AED SAR QAR KWD BHD OMR JOD LBP EGP MAD TND DZD THB MYR IDR PHP VND PKR BDT LKR NPR KES UGX TZS
NGA GHS XOF XAF CLP COP PEN ARS UYU BOB PYG ISK HRK RSD UAH MDL GEL AMD AZN KZT UZS KGS TJS MNT
""".split())
_FIGURE = re.compile(r"(?<![.\d])((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?!\d)")


def _other_currency(text: str, value: Any, unit: str) -> bool:
    """True when the text states a currency other than the agreed `unit` at the figure: a currency symbol before
    it, or a known ISO code on either side of it, glued or one space away. The figure matches in its decimal and
    thousands forms; a word outside the table is never a code, and no currency stated reads as none (ASAG-338
    milestone 3; send-back finding 1, 2026-12-10)."""
    n = _as_number(value)
    if n is None:
        return False
    for m in _FIGURE.finditer(text):
        try:
            stated = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        if stated != n:
            continue
        before = text[:m.start()]
        after = text[m.end():]
        markers = [CURRENCIES[sym] for sym in CURRENCIES
                   if before.endswith(sym) or before.rstrip().endswith(sym)]
        for code in (re.search(r"([A-Za-z]{3})$", before), re.search(r"([A-Za-z]{3}) $", before),
                     re.match(r"([A-Za-z]{3})(?![A-Za-z0-9])", after),
                     re.match(r" ([A-Za-z]{3})(?![A-Za-z0-9])", after)):
            if code and code.group(1).upper() in ISO_CURRENCIES:
                markers.append(code.group(1))
        for marker in markers:
            if marker.casefold() != str(unit).casefold():
                return True
    return False


CURRENCY_KEYS = ("currency", "curr", "ccy", "currency_code")


def _json_other_currency(data: Any, key: str, unit: str) -> bool:
    """True when a JSON object that holds `key` also names a currency other than the agreed `unit`: a sibling under a
    currency key ("currency", "ccy") whose value is a three-letter code (ASAG-338 milestone 3)."""
    out = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if key in node:
                for k, v in node.items():
                    if str(k).casefold() in CURRENCY_KEYS and isinstance(v, str) \
                            and re.fullmatch(r"[A-Za-z]{3}", v.strip()) \
                            and v.strip().casefold() != str(unit).casefold():
                        out.append(v.strip())
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(data)
    return bool(out)


def value_in(text: Optional[str], value: Any, key: Optional[str] = None, unit: Optional[str] = None) -> bool:
    """The value is stated in the evidence text.
    JSON with a `key`: the JSON holds the key, and every value under it equals the value. Without a key: any value.
    Plain text with a `key`: the rest of every line that holds the key equals the value (`key: value` or `key = value`).
    A field stated more than once with values that disagree states nothing (security review 3, finding 2).
    Plain text without a key: the value anywhere, as whole words. With an agreed `unit` that names a currency, a
    different currency stated at the figure means the value is not stated (ASAG-338 milestone 3).
    Evidence too deep or too large to read states nothing (review 1, finding 5)."""
    if not isinstance(text, str) or value is None:
        return False
    try:
        data = json.loads(text)
    except (ValueError, RecursionError, MemoryError):
        data = None
        if text.lstrip()[:1] in ("[", "{"):
            return False  # JSON code cannot read whole is not read as plain text either
    try:
        if isinstance(data, (dict, list)):
            if key:  # the JSON must hold the field; no other value stands in for it (review 2, finding 2)
                found = [leaf for v in _under(data, key) for leaf in _leaves(v)]
                # occurrences that disagree mean the value is not stated (review 3, finding 2)
                return bool(found) and all(same(leaf, value) for leaf in found) \
                    and not (unit is not None and (_json_other_currency(data, key, unit)
                                                   or _other_currency(text, value, unit)))
            return any(same(leaf, value) for leaf in _leaves(data))
    except (RecursionError, MemoryError):
        return False
    if key:
        head = re.compile(rf"(?<![\w-]){re.escape(key)}(?![\w-])\s*[:=]\s*(.*)$", re.I)
        rests = [m.group(1) for m in (head.search(line) for line in text.splitlines()) if m]
        return bool(rests) and all(_equals(rest, value) for rest in rests)  # review 3, finding 2
    return _stated(text, value) and not (unit is not None and _other_currency(text, value, unit))
