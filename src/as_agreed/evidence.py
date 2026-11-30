"""Evidence re-measured by code (0.2.0, design-ledger part 6; S2d findings 1 and 2).

A criterion may carry its check in the record: a kind and its arguments (`grades.CHECK_KINDS`). The library runs it
and returns a `Measure`; a measure that ran is a tool result. Kinds:
    path_exists      {path}             -> true or false
    line_count       {path}             -> the number of lines
    pattern_in_file  {path, pattern}    -> true when a line matches the pattern
    count_matches    {path, pattern}    -> the number of lines that match
    sha256           {path}             -> the file's sha256, in hex
    command_exit     {argv, timeout?}   -> the exit code, through the `run_command(argv, cwd, timeout)` the caller
                                           gives; the library starts no program itself
    no_call_on_path  {path, modules?}   -> true when no file under path imports a network module or a model client
                                           (or one of `modules`), read from the syntax tree and never executed:
                                           a limit over code

Every path is relative to the `root` the caller names. A path that leaves it, through `..` or a link, is not read.
No root: nothing is read. A pointer of an evidence entry is followed the same way (`follow_file`), and a caller may
give its own follower for a system the library cannot reach (it makes no network call).
Standard library only; no network.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
from dataclasses import dataclass
from typing import Any, Callable, Iterable, List, Optional, Tuple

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


# Calls that start another program or load code by name: off a limit over code whatever they are given
SHELL_CALLS = ("os.system", "os.popen", "builtins.__import__", "importlib.import_module", "__import__", "eval",
               "exec", "compile")
SHELL_PREFIXES = ("os.exec", "os.spawn", "os.posix_spawn")
SHELL_NAMES = ("system", "popen", "__import__", "import_module")  # also when reached by getattr or `from x import`


def _dotted(node: Any) -> Optional[str]:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        head = _dotted(node.value)
        return f"{head}.{node.attr}" if head else None
    return None


def _shell_name(name: str) -> bool:
    return name in SHELL_NAMES or name.startswith(("exec", "spawn", "posix_spawn"))


def _banned(name: str, banned: Iterable[str]) -> bool:
    """A banned module on any dotted part of the name, with leading underscores stripped: `_socket` and
    `pip._vendor.requests` are off the limit (review 1, finding 2c)."""
    parts = [p.lstrip("_").casefold() for p in name.split(".")]
    for b in banned:
        bp = [p.lstrip("_").casefold() for p in b.split(".")]
        if any(parts[i:i + len(bp)] == bp for i in range(len(parts) - len(bp) + 1)):
            return True
    return False


def _scan(tree: ast.AST, banned: Tuple[str, ...]) -> Tuple[List[Tuple[int, str]], List[Tuple[int, Optional[str], List[str]]]]:
    """The calls off the limit in one file, and its imports: (level, module, names) for each, to read local ones."""
    hits: List[Tuple[int, str]] = []
    imports: List[Tuple[int, Optional[str], List[str]]] = []
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        if isinstance(node, ast.Import):
            for a in node.names:
                imports.append((0, a.name, []))
                if _banned(a.name, banned):
                    hits.append((line, a.name))
        elif isinstance(node, ast.ImportFrom):
            names = [a.name for a in node.names]
            imports.append((node.level, node.module, names))
            mod = node.module or ""
            if node.level == 0 and (_banned(mod, banned) or any(_banned(f"{mod}.{n}", banned) for n in names)):
                hits.append((line, mod))
            if mod in ("os", "builtins", "importlib") and any(_shell_name(n) for n in names):
                hits.append((line, f"from {mod} import {', '.join(n for n in names if _shell_name(n))}"))
        elif isinstance(node, ast.Call):
            name = _dotted(node.func) or ""
            if name in SHELL_CALLS or name.startswith(SHELL_PREFIXES):
                hits.append((line, name))
            elif name == "getattr" and any(isinstance(a, ast.Constant) and isinstance(a.value, str)
                                           and (_shell_name(a.value) or _banned(a.value, banned)) for a in node.args):
                hits.append((line, "getattr(..., a name off the limit)"))
        elif isinstance(node, ast.Attribute) and _dotted(node) == "sys.modules":
            hits.append((line, "sys.modules"))
    return hits, imports


def _local(fp: str, base: str, level: int, module: Optional[str], names: List[str]) -> List[str]:
    """The files under the root that one import of `fp` would load, as Python would look for them beside the script
    and at the root (review 1, finding 2e)."""
    if level:
        top = os.path.dirname(fp)
        for _ in range(level - 1):
            top = os.path.dirname(top)
        dirs = [top]
    else:
        dirs = [os.path.dirname(fp), base]
    mods = [module] if module else []
    mods += [f"{module}.{n}" if module else n for n in names if n != "*"]
    out = []
    for d in dirs:
        for m in mods:
            parts = m.split(".")
            for i in range(1, len(parts) + 1):
                stem = os.path.join(d, *parts[:i])
                for cand in (stem + ".py", os.path.join(stem, "__init__.py")):
                    if os.path.isfile(cand) and cand not in out:
                        out.append(cand)
    return out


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
    else:
        queue = []
    if not queue:
        return Measure(kind, False, None, f"no Python file at {path}")
    seen: List[str] = []
    hits: List[str] = []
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
        found, imports = _scan(tree, banned)
        hits += [f"{os.path.relpath(rp, base)}:{line} {name}" for line, name in found]
        for level, module, names in imports:
            queue += [c for c in _local(rp, base, level, module, names) if os.path.realpath(c) not in seen]
    if hits:
        return Measure(kind, True, False, f"{len(hits)} call(s) off the limit on {path}: " + "; ".join(hits[:10]))
    return Measure(kind, True, True, f"{len(seen)} file(s) on {path}, with the local files they import, import no "
                                     f"network module or model client and start no program; read from the syntax "
                                     f"tree, never run")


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
        return Measure(kind, True, os.path.exists(real), f"{c['path']} {'exists' if os.path.exists(real) else 'is not there'}")
    if kind == "no_call_on_path":
        return _no_call(real, c["path"], c.get("modules"), os.path.realpath(root or ""))
    data = _read(real)
    if data is None:
        return Measure(kind, False, None, f"{c['path']} is not a file code can read")
    if kind == "sha256":
        h = hashlib.sha256(data).hexdigest()
        return Measure(kind, True, h, f"sha256 of {c['path']} is {h}")
    lines = data.decode("utf-8", errors="replace").splitlines()
    if kind == "line_count":
        return Measure(kind, True, len(lines), f"{c['path']} has {len(lines)} lines")
    pat = re.compile(c["pattern"])
    n = sum(1 for x in lines if pat.search(x))
    if kind == "pattern_in_file":
        return Measure(kind, True, n > 0, f"{n} line(s) of {c['path']} match {c['pattern']!r}")
    return Measure(kind, True, n, f"{n} line(s) of {c['path']} match {c['pattern']!r}")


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
    if isinstance(data, dict):
        for k, v in data.items():
            yield k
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


def value_in(text: Optional[str], value: Any, key: Optional[str] = None) -> bool:
    """The value is stated in the evidence text.
    JSON: a value equal to it under `key` where the JSON holds that key, else any leaf.
    Plain text with a `key`: the key and the value on one line (`key: value` or `key = value`).
    Plain text without a key: the value anywhere, as whole words.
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
            keyed = _under(data, key) if key else []
            if keyed:
                return any(same(leaf, value) for v in keyed for leaf in _leaves(v))
            return any(same(leaf, value) for leaf in _leaves(data))
    except (RecursionError, MemoryError):
        return False
    if key:
        head = re.compile(rf"(?<![\w-]){re.escape(key)}(?![\w-])\s*[:=]\s*(.*)$", re.I)
        rests = [m.group(1) for m in (head.search(line) for line in text.splitlines()) if m]
        return any(_stated(rest, value) for rest in rests)
    return _stated(text, value)
