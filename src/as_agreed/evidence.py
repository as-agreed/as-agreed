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
DYNAMIC_CALLS = ("__import__", "eval", "exec", "compile")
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
    except ValueError as e:
        return None, str(e)
    base = os.path.realpath(root)
    real = os.path.realpath(os.path.join(base, rel))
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


def _imports(tree: ast.AST) -> Iterable[Tuple[int, str]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield node.lineno, a.name
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            yield node.lineno, node.module
        elif isinstance(node, ast.Call):
            f = node.func
            name = f.id if isinstance(f, ast.Name) else f"{getattr(f.value, 'id', '?')}.{f.attr}" \
                if isinstance(f, ast.Attribute) else ""
            if name in DYNAMIC_CALLS or name in ("importlib.import_module",):
                yield node.lineno, name


def _forbidden(name: str, banned: Tuple[str, ...]) -> bool:
    return name in DYNAMIC_CALLS or name == "importlib.import_module" or \
        any(name == b or name.startswith(b + ".") for b in banned)


def _no_call(real: str, path: str, modules: Optional[List[str]]) -> Measure:
    banned = tuple(NETWORK_MODULES) + tuple(MODEL_CLIENTS) + tuple(modules or ())
    files = [real] if os.path.isfile(real) else sorted(
        os.path.join(d, n) for d, _, ns in os.walk(real) for n in ns if n.endswith(".py")) if os.path.isdir(real) \
        else []
    if not files:
        return Measure("no_call_on_path", False, None, f"no Python file at {path}")
    hits = []
    top = os.path.dirname(real) if os.path.isfile(real) else real
    for fp in files:
        if not os.path.realpath(fp).startswith(top + os.sep):
            return Measure("no_call_on_path", False, None, f"{os.path.basename(fp)} links outside {path}, so the "
                                                           f"path is not read whole")
        text = _text(fp)
        if text is None:
            return Measure("no_call_on_path", False, None, f"{fp} cannot be read")
        try:
            tree = ast.parse(text, filename=fp)
        except SyntaxError as e:
            return Measure("no_call_on_path", False, None, f"{os.path.basename(fp)} does not parse: {e.msg}")
        rel = os.path.relpath(fp, top)
        hits += [f"{rel}:{line} {name}" for line, name in _imports(tree) if _forbidden(name, banned)]
    if hits:
        return Measure("no_call_on_path", True, False, f"{len(hits)} call(s) off the limit on {path}: "
                                                        + "; ".join(hits[:10]))
    return Measure("no_call_on_path", True, True, f"{len(files)} file(s) on {path} import no network module or model "
                                                  f"client; read from the syntax tree, never run")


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
        return _no_call(real, c["path"], c.get("modules"))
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


def value_in(text: Optional[str], value: Any, key: Optional[str] = None) -> bool:
    """The value is stated in the evidence text. JSON: a value equal to it under `key` where the JSON holds that key,
    else any leaf. Other text: for a number a figure the text states (in digits or words); for true or false, the one
    such word the text holds; for text, its words in the text."""
    if text is None or value is None:
        return False
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if data is not None and not isinstance(data, str):
        keyed = _under(data, key) if key else []
        if keyed:
            return any(same(leaf, value) for v in keyed for leaf in _leaves(v))
        if any(same(leaf, value) for leaf in _leaves(data)):
            return True
        if isinstance(value, bool):
            return False
    if isinstance(value, bool):
        m = re.search(r"\b(true|false)\b", text, re.I)
        return bool(m) and (m.group(1).lower() == "true") is value and \
            sum(1 for _ in re.finditer(r"\b(true|false)\b", text, re.I)) == 1
    n = _as_number(value)
    if n is not None:
        return any(not isinstance(f, (bool, str)) and f == n for f in figures(text))
    if isinstance(value, str) and value.strip():
        return " ".join(value.split()).casefold() in " ".join(text.split()).casefold()
    return False
