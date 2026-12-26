"""Vault values bound to one tool call.

Values only in env / 0600 key files while call runs; ``Scrubber`` masks values + encodings in every output, spill and log.
"""
from __future__ import annotations

import base64
import contextlib
import contextvars
import json
import os
import re
import secrets as _random
import shutil
import threading
import time
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Mapping, Optional, Tuple

RESERVED_ENV_NAMES = frozenset({
    "PATH", "HOME", "SHELL", "USER", "LOGNAME", "PWD", "OLDPWD", "IFS", "ENV", "BASH_ENV",
    "CDPATH", "PS4", "PROMPT_COMMAND", "TERM", "COLUMNS", "LINES", "LANG", "TMPDIR",
    "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONINSPECT", "VIRTUAL_ENV",
    "ODY_TOOLS_FD", "SSH_AUTH_SOCK",
})
RESERVED_ENV_PREFIXES = ("LD_", "DYLD_", "BASH_FUNC_", "LC_", "OUTIS_", "ODY_")
PROCESS_TOOLS = frozenset({"bash", "python"})
_ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
MIN_EDGE_CHARS = 4
MIN_LINE_CHARS = 16
MAX_RUN_VALUE_CHARS = 256


# Converter prepends ``# outis: secrets {...}`` line: names only, never values.
SECRETS_HEADER = "# outis: secrets "


def secrets_header(mapping: Any) -> str:
    """Header line for ``secrets`` argument ('' when empty)."""
    if not mapping:
        return ""
    if isinstance(mapping, dict):
        clean = {str(k): (v if isinstance(v, str) else json.dumps(v)) for k, v in mapping.items()}
    else:
        clean = {"": json.dumps(mapping)}  # non-object: kept so call is refused, not dropped
    return SECRETS_HEADER + json.dumps(clean, sort_keys=True, ensure_ascii=True) + "\n"


def split_secrets_header(tool: Any, content: Any) -> Tuple[Optional[Dict[str, str]], Any]:
    """(``secrets`` mapping or None, rest). Bad header -> ``{"": ""}`` (Vault refuses)."""
    if tool not in PROCESS_TOOLS or not isinstance(content, str) or not content.startswith(SECRETS_HEADER):
        return None, content
    line, _, rest = content.partition("\n")
    try:
        mapping = json.loads(line[len(SECRETS_HEADER):])
    except ValueError:
        return {"": ""}, rest
    if not isinstance(mapping, dict) or not mapping or "" in mapping or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in mapping.items()):
        return {"": ""}, rest
    return mapping, rest


class BoundValueError(ValueError):
    """Bound value undeliverable as asked (bad name, bad value)."""


def check_env_name(name: str) -> str:
    name = str(name or "")
    if not _ENV_NAME_RE.match(name):
        raise BoundValueError(f"'{name}' is not a valid environment variable name")
    upper = name.upper()
    if upper in RESERVED_ENV_NAMES or upper.startswith(RESERVED_ENV_PREFIXES):
        raise BoundValueError(f"'{name}' is reserved; pick another variable name")
    return name


@dataclass(frozen=True)
class BoundValues:
    """Values for one call. ``labels``: var name -> mask name (secret name, never value)."""
    env: Mapping[str, str] = field(default_factory=dict)
    key_files: Mapping[str, str] = field(default_factory=dict)
    labels: Mapping[str, str] = field(default_factory=dict)
    unmasked: Tuple[str, ...] = ()

    def __post_init__(self):
        names = list(self.env) + list(self.key_files)
        if len(set(n.upper() for n in names)) != len(names):
            raise BoundValueError("a variable name is bound twice")
        for name in names:
            check_env_name(name)
        for name, value in list(self.env.items()) + list(self.key_files.items()):
            if not isinstance(value, str) or not value:
                raise BoundValueError(f"'{name}' has no value")
            if "\0" in value:
                raise BoundValueError(f"'{name}' contains a NUL byte")
        for name, value in self.env.items():
            if "\n" in value.rstrip("\n") or "\r" in value:
                raise BoundValueError(f"'{name}': a multi-line value goes in a key file")
        object.__setattr__(self, "env", dict(self.env))
        object.__setattr__(self, "key_files", dict(self.key_files))
        object.__setattr__(self, "labels", dict(self.labels))
        object.__setattr__(self, "unmasked", tuple(self.unmasked or ()))

    def items(self) -> List[Tuple[str, str]]:
        """(label, value) per bound value."""
        out = []
        for name, value in list(self.env.items()) + list(self.key_files.items()):
            if name not in self.unmasked:
                out.append((self.labels.get(name) or name, value))
        return out

    def __repr__(self) -> str:  # never print values
        return f"BoundValues(env={sorted(self.env)}, key_files={sorted(self.key_files)})"


# ── variants ──────────────────────────────────────────────────────────────

def _b64_cores(raw: bytes) -> List[str]:
    """Base64 chars depending only on ``raw``, per each of 3 start byte offsets."""
    out = []
    for alphabet in (base64.b64encode, base64.urlsafe_b64encode):
        for k in range(3):
            enc = alphabet(b"\0" * k + raw).decode("ascii").rstrip("=")
            start = -(-8 * k // 6)
            end = (8 * (k + len(raw))) // 6
            core = enc[start:end]
            if core:
                out.append(core)
    return out


def variants(value: str) -> List[str]:
    """Every masked form of ``value``, longest first."""
    value = str(value or "")
    if not value:
        return []
    raw = value.encode("utf-8")
    forms = {value, value[::-1], raw.hex(), raw.hex().upper(),
             urllib.parse.quote(value, safe=""), urllib.parse.quote_plus(value, safe=""),
             json.dumps(value)[1:-1]}
    stripped = value.strip()
    if stripped and stripped != value:
        forms.add(stripped)
    if len(value) >= MIN_EDGE_CHARS:
        forms.update(_b64_cores(raw))
        if not raw.endswith(b"\n"):
            for encode in (base64.b64encode, base64.urlsafe_b64encode):
                forms.add(encode(raw + b"\n").decode("ascii"))
    if "\n" in value:
        forms.update(line.strip() for line in value.splitlines()
                     if len(line.strip()) >= MIN_EDGE_CHARS and not line.strip().startswith("-----"))
    return sorted((f for f in forms if f), key=len, reverse=True)


def _mask(label: str) -> str:
    return f"[secret {label} hidden]"


_CUT_MARKERS = re.compile(
    r"(\n\[(?:output|stderr) truncated\]|\n…\[output truncated by containment capture limit\]…"
    r"|\n\.\.\. \(truncated, \d+ chars total\)|\n\n\.\.\. \[output truncated: [^\n]*\n\n|\nSTDERR: )")
_WRAPPED_RUN = re.compile(r"(?:[A-Za-z0-9+/=_-]{16,}[ \t]*\r?\n)+[A-Za-z0-9+/=_-]+")
_HEXDUMP_HINT = re.compile(r"[0-9a-fA-F]{2}(?:[ \t:,-]+|[ \t,]*0x)[0-9a-fA-F]{2}")
_HEX_BYTES = re.compile(r"(?:[0-9a-fA-F]{2})+")
_HEX_OFFSET = re.compile(r"[0-9a-fA-F]{6,}:?")


def _dump_line_hex(line: str) -> str:
    """Hex bytes of one dump line, lower case ('' when none); offsets / ASCII dropped."""
    def _bytes(tok: str) -> Optional[List[str]]:
        if tok[:2].lower() == "0x":
            tok = tok[2:]
        pieces = [p for p in re.split(r"[:-]", tok) if p]
        return pieces if pieces and all(_HEX_BYTES.fullmatch(p) for p in pieces) else None

    tokens = [t for t in re.split(r"[\s,]+", line.strip()) if t]
    start = 0
    while start < len(tokens) and _bytes(tokens[start]) is None and not _HEX_OFFSET.fullmatch(tokens[start]):
        start += 1
    tokens = tokens[start:]
    if len(tokens) > 1 and _HEX_OFFSET.fullmatch(tokens[0]):
        nxt = tokens[1][2:] if tokens[1][:2].lower() == "0x" else tokens[1]
        if tokens[0].endswith(":") or len(tokens[0]) % 2 or len(nxt) < len(tokens[0]):
            tokens = tokens[1:]
    out: List[str] = []
    for tok in tokens:
        pieces = _bytes(tok)
        if pieces is None:
            break
        out.extend(pieces)
    return "".join(out).lower()


class Scrubber:
    """Masks fixed value set (with variants) in text."""

    def __init__(self, items: List[Tuple[str, str]]):
        self._forms: List[Tuple[str, str]] = []
        seen = set()
        for label, value in items:
            for form in variants(value):
                if form not in seen:
                    seen.add(form)
                    self._forms.append((form, label))
        self._forms.sort(key=lambda fl: len(fl[0]), reverse=True)
        self._label = {form: label for form, label in self._forms}
        self._re = (re.compile("|".join(re.escape(f) for f, _ in self._forms))
                    if self._forms else None)
        self.max_len = max((len(f) for f, _ in self._forms), default=0)
        ci = {}
        for label, value in items:
            if len(value) >= MIN_EDGE_CHARS:
                for form in (value, value[::-1]):
                    ci.setdefault(form.lower(), label)
        self._ci_label = ci
        self._ci_re = (re.compile("|".join(re.escape(f) for f in sorted(ci, key=len, reverse=True)), re.I)
                       if ci else None)
        windows: Dict[str, Tuple[str, str]] = {}
        for label, value in items:
            if "\n" in value.strip() or len(value) > MAX_RUN_VALUE_CHARS:
                continue
            for form in (value, value[::-1], value.encode("utf-8").hex()):
                form = form.lower()
                width = max(MIN_LINE_CHARS, len(form) // 2)
                for i in range(len(form) - width + 1):
                    windows.setdefault(form[i:i + width], (form, label))
        self._windows = windows
        self._win_re = (re.compile("|".join(re.escape(w) for w in sorted(windows, key=len, reverse=True)), re.I)
                        if windows else None)
        self._hex_forms = [(value.encode("utf-8").hex(), label) for label, value in items
                           if len(value.encode("utf-8")) >= MIN_EDGE_CHARS]

    def __bool__(self) -> bool:
        return self._re is not None

    def _edge_forms(self):
        return [(f, l) for f, l in self._forms if len(f) >= MIN_EDGE_CHARS]

    def scrub(self, text: Any, *, edges: bool = True) -> Any:
        """``text`` masked; ``edges`` also masks forms cut at start/end."""
        if not isinstance(text, str) or self._re is None or not text:
            return text
        if "\n" in text:
            text = _WRAPPED_RUN.sub(self._mask_wrapped, text)
        if self._hex_forms and _HEXDUMP_HINT.search(text):
            text = self._mask_hexdump(text)
        out = self._re.sub(lambda m: _mask(self._label[m.group(0)]), text)
        if self._ci_re is not None:
            out = self._ci_re.sub(lambda m: _mask(self._ci_label[m.group(0).lower()]), out)
        if self._win_re is not None:
            out = self._mask_runs(out)
        if edges:
            parts = _CUT_MARKERS.split(out)
            out = "".join(p if i % 2 else self._mask_edges(p) for i, p in enumerate(parts))
        return out

    def _mask_wrapped(self, m: "re.Match[str]") -> str:
        """Forms spanning line breaks, masked as one."""
        text = m.group(0)
        lines = re.split(r"[ \t]*\r?\n", text)
        joined = "".join(lines)
        ends, total = [], 0
        for line in lines:
            total += len(line)
            ends.append(total)
        hidden: Dict[int, str] = {}
        for hit in self._re.finditer(joined):
            first = next(i for i, e in enumerate(ends) if hit.start() < e)
            last = next(i for i, e in enumerate(ends) if hit.end() <= e)
            if last > first:
                for i in range(first, last + 1):
                    hidden[i] = self._label[hit.group(0)]
        if not hidden:
            return text
        out: List[str] = []
        for i, line in enumerate(lines):
            if i not in hidden:
                out.append(line)
            elif i == 0 or i - 1 not in hidden:
                out.append(_mask(hidden[i]))
        return "\n".join(out)

    def _mask_runs(self, text: str) -> str:
        """Window hits grown to longest run of their form, masked."""
        spans: List[Tuple[int, int, str]] = []
        for hit in self._win_re.finditer(text):
            s, e = hit.start(), hit.end()
            if spans and s < spans[-1][1]:
                continue
            form, label = self._windows[hit.group(0).lower()]
            o = form.find(hit.group(0).lower())
            while e < len(text) and o + (e - s) < len(form) and text[e].lower() == form[o + (e - s)]:
                e += 1
            while s > 0 and o > 0 and text[s - 1].lower() == form[o - 1] and (not spans or s > spans[-1][1]):
                s, o = s - 1, o - 1
            spans.append((s, e, label))
        if not spans:
            return text
        out, pos = [], 0
        for s, e, label in spans:
            out.append(text[pos:s] + _mask(label))
            pos = e
        out.append(text[pos:])
        return "".join(out)

    def _mask_hexdump(self, text: str) -> str:
        """Separated hex-dump lines spelling value hex, masked as one."""
        lines = text.split("\n")
        hexes = [_dump_line_hex(line) for line in lines]
        hidden: Dict[int, str] = {}
        i = 0
        while i < len(lines):
            if not hexes[i]:
                i += 1
                continue
            j = i
            ends, total = [], 0
            while j < len(lines) and hexes[j]:
                total += len(hexes[j])
                ends.append(total)
                j += 1
            stream = "".join(hexes[i:j])
            for form, label in self._hex_forms:
                start = stream.find(form)
                while start != -1 and start % 2:
                    start = stream.find(form, start + 1)
                if start == -1:
                    continue
                first = next(k for k, e in enumerate(ends) if start < e)
                last = next(k for k, e in enumerate(ends) if start + len(form) <= e)
                for k in range(first, last + 1):
                    hidden[i + k] = label
            i = j
        if not hidden:
            return text
        out: List[str] = []
        for k, line in enumerate(lines):
            if k not in hidden:
                out.append(line)
            elif k == 0 or k - 1 not in hidden:
                out.append(_mask(hidden[k]))
        return "\n".join(out)

    def _mask_edges(self, text: str) -> str:
        best_end = best_start = 0
        end_label = start_label = ""
        for form, label in self._edge_forms():
            for n in range(min(len(form) - 1, len(text)), MIN_EDGE_CHARS - 1, -1):
                if n <= best_end:
                    break
                if text.endswith(form[:n]):
                    best_end, end_label = n, label
                    break
            for n in range(min(len(form) - 1, len(text)), MIN_EDGE_CHARS - 1, -1):
                if n <= best_start:
                    break
                if text.startswith(form[-n:]):
                    best_start, start_label = n, label
                    break
        if best_end and best_start and best_end + best_start > len(text):
            return _mask(end_label)
        if best_end:
            text = text[:len(text) - best_end] + _mask(end_label)
        if best_start:
            text = _mask(start_label) + text[best_start:]
        return text

    def scrub_obj(self, obj: Any, _depth: int = 0) -> Any:
        """Every string in JSON-like value (dict keys too), masked."""
        if self._re is None or _depth > 32:
            return obj
        if isinstance(obj, str):
            return self.scrub(obj)
        if isinstance(obj, dict):
            return {self.scrub(k, edges=False) if isinstance(k, str) else k: self.scrub_obj(v, _depth + 1)
                    for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            items = [self.scrub_obj(v, _depth + 1) for v in obj]
            return type(obj)(items) if isinstance(obj, tuple) else items
        if isinstance(obj, (bytes, bytearray)):
            return self.scrub(bytes(obj).decode("utf-8", "replace")).encode("utf-8")
        return obj


# ── binding ───────────────────────────────────────────────────────────────

_ACTIVE: contextvars.ContextVar[Optional[BoundValues]] = contextvars.ContextVar(
    "outis_bound_values", default=None)
_LIVE_LOCK = threading.Lock()
_LIVE: Dict[int, BoundValues] = {}
_KEY_PATHS: contextvars.ContextVar[Tuple[str, ...]] = contextvars.ContextVar(
    "outis_bound_key_paths", default=())


_EXTRA: contextvars.ContextVar[Tuple[Tuple[str, str], ...]] = contextvars.ContextVar(
    "outis_scrub_also", default=())
_LIVE_EXTRA: Dict[int, Tuple[Tuple[str, str], ...]] = {}
_SESSION_ITEMS: Dict[str, Tuple[Tuple[str, str], ...]] = {}
MAX_REMEMBERED_SESSIONS = 512
MAX_REMEMBERED_VALUES = 64


def active() -> Optional[BoundValues]:
    return _ACTIVE.get()


def _scrubber_for(bound: BoundValues) -> Scrubber:
    cached = bound.__dict__.get("_scrubber")
    if cached is None:
        cached = Scrubber(bound.items())
        object.__setattr__(bound, "_scrubber", cached)
    return cached


_SCRUBBER_CACHE: Dict[Tuple[Tuple[str, str], ...], Scrubber] = {}


def _scrubber_of(items: Tuple[Tuple[str, str], ...]) -> Scrubber:
    with _LIVE_LOCK:
        cached = _SCRUBBER_CACHE.get(items)
    if cached is None:
        cached = Scrubber(list(items))
        with _LIVE_LOCK:
            if len(_SCRUBBER_CACHE) >= 32:
                _SCRUBBER_CACHE.clear()
            _SCRUBBER_CACHE[items] = cached
    return cached


def active_scrubber() -> Optional[Scrubber]:
    """Running call scrubber (bound + earlier chat values); None when none."""
    bound = _ACTIVE.get()
    extra = _EXTRA.get()
    if not extra:
        return _scrubber_for(bound) if bound is not None else None
    items = tuple(bound.items()) if bound is not None else ()
    return _scrubber_of(tuple(dict.fromkeys(items + extra)))


def remember(key: str, items: Any) -> None:
    """Remember ``items`` for chat ``key`` so later calls mask them. Memory only."""
    items = tuple((str(l), str(v)) for l, v in (items or ()) if v)
    if not key or not items:
        return
    with _LIVE_LOCK:
        old = _SESSION_ITEMS.pop(key, ())
        _SESSION_ITEMS[key] = tuple(dict.fromkeys(old + items))[-MAX_REMEMBERED_VALUES:]
        while len(_SESSION_ITEMS) > MAX_REMEMBERED_SESSIONS:
            _SESSION_ITEMS.pop(next(iter(_SESSION_ITEMS)))


def remembered(key: str) -> Tuple[Tuple[str, str], ...]:
    with _LIVE_LOCK:
        return _SESSION_ITEMS.get(key, ()) if key else ()


def forget(key: str) -> None:
    with _LIVE_LOCK:
        _SESSION_ITEMS.pop(key, None)


@contextlib.contextmanager
def scrub_also(items: Any) -> Iterator[None]:
    """Mask ``items`` in everything inside, bound or not."""
    items = tuple(dict.fromkeys((str(l), str(v)) for l, v in (items or ()) if v))
    if not items:
        yield
        return
    token = _EXTRA.set(tuple(dict.fromkeys(_EXTRA.get() + items)))
    key = object()
    with _LIVE_LOCK:
        _LIVE_EXTRA[id(key)] = items
    try:
        yield
    finally:
        with _LIVE_LOCK:
            _LIVE_EXTRA.pop(id(key), None)
        _EXTRA.reset(token)


@contextlib.contextmanager
def bind(bound: BoundValues) -> Iterator[Scrubber]:
    """Bind ``bound`` for calls inside; yields scrubber."""
    if not isinstance(bound, BoundValues):
        raise TypeError("bind() takes a BoundValues")
    token = _ACTIVE.set(bound)
    key = id(bound)
    with _LIVE_LOCK:
        _LIVE[key] = bound
    try:
        yield _scrubber_for(bound)
    finally:
        with _LIVE_LOCK:
            _LIVE.pop(key, None)
        _ACTIVE.reset(token)


def scrub_live(text: str) -> str:
    """``text`` with every process-wide bound value masked (logs)."""
    with _LIVE_LOCK:
        live = list(_LIVE.values())
        extra = [i for items in _LIVE_EXTRA.values() for i in items]
    if (not live and not extra) or not isinstance(text, str):
        return text
    if len(live) == 1 and not extra:
        return _scrubber_for(live[0]).scrub(text, edges=False)
    items: List[Tuple[str, str]] = []
    for bound in live:
        items.extend(bound.items())
    return _scrubber_of(tuple(dict.fromkeys(items + extra))).scrub(text, edges=False)


def scrub_result(result: Any) -> Any:
    """Tool result with active values masked (unchanged when none)."""
    scrubber = active_scrubber()
    return scrubber.scrub_obj(result) if scrubber else result


class ScrubbedError(RuntimeError):
    """Stand-in for exception whose text carried bound value."""


def scrub_exception(exc: BaseException) -> Optional[BaseException]:
    """``ScrubbedError`` replacing ``exc`` if it leaks active value, else None."""
    scrubber = active_scrubber()
    if not scrubber:
        return None
    try:
        text = str(exc)
    except Exception:
        text = ""
    clean = scrubber.scrub(text)
    if clean == text:
        return None
    return ScrubbedError(f"{type(exc).__name__}: {clean}")


def scrubbing_progress_cb(progress_cb):
    """``progress_cb`` wrapped to scrub payloads whole."""
    scrubber = active_scrubber()
    if progress_cb is None or not scrubber:
        return progress_cb

    async def _cb(payload):
        return await progress_cb(scrubber.scrub_obj(payload))
    return _cb


# ── local delivery ────────────────────────────────────────────────────────

def active_key_paths() -> Tuple[str, ...]:
    """Running call's local key files (containment binds them)."""
    return _KEY_PATHS.get()


_PROCESS_STARTED = time.time()
_KEY_RUN_RE = re.compile(r"^[0-9a-f]{16}$")
_swept = False


def sweep_stale_key_dirs(root: Optional[str] = None) -> int:
    """Remove per-run key folders left by earlier killed process. Returns count."""
    from src.constants import BOUND_KEY_DIR
    root = root or BOUND_KEY_DIR
    removed = 0
    try:
        entries = list(os.scandir(root))
    except OSError:
        return 0
    for entry in entries:
        try:
            if (_KEY_RUN_RE.match(entry.name) and entry.is_dir(follow_symlinks=False)
                    and entry.stat(follow_symlinks=False).st_mtime < _PROCESS_STARTED):
                shutil.rmtree(entry.path, ignore_errors=True)
                removed += 1
        except OSError:
            pass
    return removed


@contextlib.contextmanager
def local_env(tool: str = "", *, root: Optional[str] = None) -> Iterator[Dict[str, str]]:
    """Env entries for local process; key files 0600 in fresh 0700 folder, removed after."""
    global _swept
    bound = _ACTIVE.get()
    if bound is None:
        yield {}
        return
    env = dict(bound.env)
    if not bound.key_files or tool not in PROCESS_TOOLS:
        yield env
        return
    from src.constants import BOUND_KEY_DIR
    root = root or BOUND_KEY_DIR
    os.makedirs(root, mode=0o700, exist_ok=True)
    if not _swept:
        _swept = True
        sweep_stale_key_dirs(root)
    run_dir = os.path.join(root, _random.token_hex(8))
    os.mkdir(run_dir, 0o700)
    made: List[str] = []
    token = None
    try:
        for i, (name, value) in enumerate(bound.key_files.items()):
            path = os.path.join(run_dir, f"key{i}")
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
            made.append(path)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(value if value.endswith("\n") else value + "\n")
            env[name] = path
        token = _KEY_PATHS.set(tuple(made))
        yield env
    finally:
        if token is not None:
            _KEY_PATHS.reset(token)
        shutil.rmtree(run_dir, ignore_errors=True)


# ── remote delivery (ssh stdin) ───────────────────────────────────────────

def remote_prelude(bound: Optional[BoundValues]) -> Tuple[str, List[str]]:
    """(shell text, stdin lines) exporting bound values remotely.

    Values base64 on stdin, names only in text; key files removed by caller EXIT trap.
    """
    if bound is None:
        return "", []
    parts: List[str] = []
    lines: List[str] = []
    for name, value in bound.env.items():
        parts.append(f'IFS= read -r {name} || exit 1; {name}=$(printf %s "${name}" | base64 -d) || exit 1; '
                     f"export {name}; ")
        lines.append(base64.b64encode(value.encode("utf-8")).decode("ascii"))
    for name, value in bound.key_files.items():
        body = value if value.endswith("\n") else value + "\n"
        parts.append('ody_t=$( (umask 077; mktemp 2>/dev/null || mktemp -p "$HOME") ) || exit 1; '
                     'ody_k="$ody_k $ody_t"; IFS= read -r ody_v || exit 1; '
                     f'printf %s "$ody_v" | base64 -d > "$ody_t" || exit 1; unset ody_v; '
                     f'{name}=$ody_t; export {name}; ')
        lines.append(base64.b64encode(body.encode("utf-8")).decode("ascii"))
    return "".join(parts), lines

