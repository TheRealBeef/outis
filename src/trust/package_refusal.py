"""package-manager installs in bash / python / host_shell refused, never reviewed.

Only ``install_packages`` installs (PyPI details, known-vs-new policy, user's card). Deterministic: command
tokens, ``-c`` / ``eval`` / heredoc bodies fed to an interpreter, Python runner strings (subprocess,
os.system, ...) and pip imports. Indirection (``$PIP install``, a script file) is left to the sandbox pip
shim (docker/sandbox/outis-pip-shim).
"""
from __future__ import annotations

import ast
import json
import posixpath
import re
import shlex
from typing import Iterable, List, Optional, Tuple

from src.constants import SHELL_TOOLS

_PIP = re.compile(r"^pip[0-9.]*$")
_VERBS = {
    "pip": frozenset({"install", "download", "wheel"}),
    "uv": frozenset({"add", "sync", "tool", "run"}),
    "pipx": frozenset({"install", "inject", "run", "upgrade", "upgrade-all", "reinstall", "reinstall-all",
                       "runpip"}),
    "poetry": frozenset({"add", "install", "update", "sync"}),
    "pdm": frozenset({"add", "install", "update", "sync"}),
    "pipenv": frozenset({"install", "sync", "update"}),
    "conda": frozenset({"install", "create", "update", "upgrade"}),
    "npm": frozenset({"install", "i", "in", "ins", "inst", "insta", "instal", "isnt", "isnta", "isntal",
                      "isntall", "add", "ci", "clean-install", "install-clean", "isntall-clean",
                      "install-test", "it", "install-ci-test", "cit", "update", "up", "upgrade", "udpate",
                      "exec", "x"}),
    "pnpm": frozenset({"add", "install", "i", "update", "up", "upgrade", "dlx"}),
    "yarn": frozenset({"add", "install", "upgrade", "up", "dlx", "global"}),
    "bun": frozenset({"add", "a", "install", "i", "update", "x"}),
    "deno": frozenset({"install", "add"}),
    "cargo": frozenset({"install", "binstall"}),
    "gem": frozenset({"install", "i", "update"}),
    "bundle": frozenset({"install", "update", "add"}),
    "go": frozenset({"install", "get"}),
    "apt": frozenset({"install", "reinstall", "upgrade", "full-upgrade", "dist-upgrade", "build-dep", "source"}),
    "snap": frozenset({"install", "refresh"}),
    "flatpak": frozenset({"install", "update"}),
    "brew": frozenset({"install", "reinstall", "upgrade", "tap"}),
    "port": frozenset({"install", "upgrade"}),
    "apk": frozenset({"add", "fix", "upgrade"}),
    "dnf": frozenset({"install", "in", "reinstall", "update", "upgrade", "localinstall", "groupinstall"}),
    "zypper": frozenset({"install", "in", "update", "up", "dist-upgrade", "dup"}),
    "composer": frozenset({"require", "install", "update", "global"}),
    "luarocks": frozenset({"install"}),
    "setup.py": frozenset({"install", "develop", "easy_install"}),
}
_ALIASES = {
    "mamba": "conda", "micromamba": "conda", "bundler": "bundle", "apt-get": "apt", "aptitude": "apt",
    "yum": "dnf", "microdnf": "dnf",
}
_OPTION_VERBS = {
    "dpkg": re.compile(r"^(?:-i|--install|-[A-Za-z]*i[A-Za-z]*)$"),
    "pacman": re.compile(r"^(?:-[SU][A-Za-z]*|--sync|--upgrade)$"),
    "nix-env": re.compile(r"^(?:-i[A-Za-z]*|--install)$"),
}
_ALWAYS = frozenset({"uvx", "pnpx", "bunx", "easy_install", "cpanm", "cpan"})
_NPX_LOCAL = frozenset({"--no-install", "--no"})

_SH = re.compile(r"^(?:ba|z|da|k|a)?sh$")
_PY = re.compile(r"^(?:python[0-9.]*|pypy[0-9.]*)$")
_SEPARATORS = frozenset({";", "&&", "||", "|", "&", "(", ")", "|&", ";;", "\n"})
_PY_RUNNERS = frozenset({
    "system", "popen", "run", "call", "check_call", "check_output", "Popen", "getoutput", "getstatusoutput",
    "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp", "spawnvpe", "execl", "execle",
    "execlp", "execlpe", "execv", "execve", "execvp", "execvpe", "posix_spawn", "posix_spawnp", "spawn",
    "create_subprocess_exec", "create_subprocess_shell", "startfile",
})
_PY_IMPORT_LOADERS = frozenset({"run_module", "import_module", "__import__", "find_spec"})
_HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")


def _norm(tok: str) -> str:
    base = posixpath.basename(tok.rstrip("/")) if "/" in tok else tok
    return base.lower()


def _manager(tok: str) -> str:
    name = _norm(tok)
    if name.startswith("-m") and len(name) > 2:
        name = name[2:]
    if _PIP.match(name):
        return "pip"
    return _ALIASES.get(name, name)


def _match_at(tokens: List[str], i: int) -> Optional[Tuple[str, List[str]]]:
    """(what, package words) when tokens[i:] start a package install, else None."""
    name = _manager(tokens[i])
    rest = tokens[i + 1:]
    if name in _ALWAYS:
        return name, [t for t in rest if not t.startswith("-")][:1] if name == "uvx" else []
    if name == "npx":
        if _NPX_LOCAL & set(rest):
            return None
        return "npx", []
    if name in _OPTION_VERBS:
        for tok in rest:
            if _OPTION_VERBS[name].match(tok):
                return f"{name} {tok}", []
        return None
    verbs = _VERBS.get(name)
    if verbs is None:
        return None
    prev_opt = False
    for j, tok in enumerate(rest):
        if tok.startswith("-"):
            prev_opt = "=" not in tok
            continue
        if tok.lower() in verbs:
            return f"{name} {tok}", rest[j + 1:]
        if prev_opt:
            prev_opt = False
            continue
        break
    if name == "yarn" and i == 0 and not rest:
        return "yarn", []
    return None


def _pip_names(words: Iterable[str]) -> List[str]:
    """Plain package names in pip / uv args (no options, paths, URLs, requirement files)."""
    out: List[str] = []
    skip = False
    for w in words:
        if skip:
            skip = False
            continue
        if w.startswith("-"):
            skip = "=" not in w and w in {"-r", "--requirement", "-c", "--constraint", "-t", "--target",
                                          "-e", "--editable", "-i", "--index-url", "--extra-index-url",
                                          "--prefix", "--root", "-f", "--find-links", "-d", "--dest",
                                          "--python", "--proxy", "--cache-dir", "--src", "--platform"}
            continue
        if w in _SEPARATORS:
            break
        if re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]*(?:\[[A-Za-z0-9,._-]*\])?(?:[=<>!~]=?[A-Za-z0-9.*+!_-]+)?$", w) \
                and not re.search(r"\.(?:whl|tar|gz|zip|txt)$", w, re.I):
            out.append(w)
    return out[:5]


_LOOKUP = re.compile(r"\$\(\s*(?:which|command\s+-v|type\s+-[pP])\s+([\w./+-]+)\s*\)|"
                     r"`\s*(?:which|command\s+-v|type\s+-[pP])\s+([\w./+-]+)\s*`")


def _tokens(text: str) -> Optional[List[str]]:
    text = _LOOKUP.sub(lambda m: m.group(1) or m.group(2), text)
    text = text.replace("$'", "'").replace('$"', '"')
    text = text.replace("`", " ; ").replace("$(", " ; ")
    try:
        lexer = shlex.shlex(text, posix=True, punctuation_chars=";&|()<>")
        lexer.whitespace_split = True
        lexer.commenters = "#"
        return list(lexer)
    except ValueError:
        return None


def _commands(tokens: List[str]) -> List[List[List[str]]]:
    """Pipelines -> commands -> words."""
    pipes: List[List[List[str]]] = [[[]]]
    for tok in tokens:
        if tok == "|":
            pipes[-1].append([])
        elif tok in _SEPARATORS:
            pipes.append([[]])
        elif tok in ("<", ">", ">>", "<<", "<<<", "<&", ">&"):
            pipes[-1][-1].append(tok)
        else:
            pipes[-1][-1].append(tok)
    return [[c for c in p if c] for p in pipes if any(p)]


def _interp(cmd: List[str]) -> Optional[Tuple[str, bool]]:
    """(lang, has script operand) for sh/python command words."""
    for k, tok in enumerate(cmd):
        name = _norm(tok)
        lang = "bash" if _SH.match(name) else "python" if _PY.match(name) else ""
        if not lang:
            continue
        rest = cmd[k + 1:]
        operand = any(not t.startswith("-") and t not in ("<", "<<", "<<<") for t in rest)
        return lang, operand
    return None


def _scan_bash(text: str, depth: int = 0) -> Optional[Tuple[str, List[str]]]:
    if depth > 4 or not text.strip():
        return None
    text, bodies = _split_heredocs(text)
    for lang, body in bodies:
        hit = _scan_python(body, depth + 1) if lang == "python" else _scan_bash(body, depth + 1)
        if hit:
            return hit
    tokens = _tokens(text)
    if tokens is None:
        return _scan_words(_dequote(text).split())
    for pipe in _commands(tokens):
        feeds = False
        for n, cmd in enumerate(pipe):
            hit = _scan_words(cmd)
            if hit:
                return hit
            for k, tok in enumerate(cmd):
                name = _norm(tok)
                if name == "eval" or tok in ("-c", "--command") or (
                        len(tok) > 2 and tok[0] == "-" and tok[1] != "-" and tok.endswith("c")):
                    inner = " ".join(cmd[k + 1:]) if name == "eval" else (cmd[k + 1] if k + 1 < len(cmd) else "")
                    owner = _interp(cmd[:k + 1])
                    if name == "eval" or owner:
                        lang = owner[0] if owner and name != "eval" else "bash"
                        hit = _scan_python(inner, depth + 1) if lang == "python" else _scan_bash(inner, depth + 1)
                        if hit:
                            return hit
            info = _interp(cmd)
            if n and info and not info[1]:
                feeds = True
        if feeds:
            for cmd in pipe:
                for tok in cmd:
                    hit = _scan_bash(tok, depth + 1) or _scan_python(tok, depth + 1, runner_only=False)
                    if hit:
                        return hit
    return None


def _scan_words(words: List[str]) -> Optional[Tuple[str, List[str]]]:
    for i in range(len(words)):
        hit = _match_at(words, i)
        if hit:
            return hit
    return None


def _dequote(text: str) -> str:
    return re.sub(r"[\"'\\`]", "", text)


def _split_heredocs(text: str) -> Tuple[str, List[Tuple[str, str]]]:
    """(text without heredoc bodies, [(lang, body)] for bodies fed to an interpreter)."""
    lines = text.split("\n")
    kept: List[str] = []
    bodies: List[Tuple[str, str]] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        kept.append(line)
        i += 1
        for m in _HEREDOC.finditer(line):
            word = m.group(2)
            body: List[str] = []
            while i < len(lines) and lines[i].strip() != word:
                body.append(lines[i])
                i += 1
            i += 1
            head = _tokens(line[:m.start()]) or []
            info = _interp(head)
            if info:
                bodies.append((info[0], "\n".join(body)))
    return "\n".join(kept), bodies


# ── python code ───────────────────────────────────────────────────────────

def _const_text(node: ast.AST) -> Optional[str]:
    """String value of a constant-ish expression; unknown parts become ``X``."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "X"
                       for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        left, right = _const_text(node.left), _const_text(node.right)
        if left is None and right is None:
            return None
        return (left or "X") + ("" if isinstance(node.op, ast.Add) else " ") + (right or "X")
    if isinstance(node, (ast.List, ast.Tuple)):
        parts = [_const_text(e) for e in node.elts]
        if not any(p is not None for p in parts):
            return None
        return " ".join(shlex.quote(p) if p is not None else "X" for p in parts)
    return None


def _call_name(func: ast.AST) -> str:
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def _scan_python(code: str, depth: int = 0, *, runner_only: bool = True) -> Optional[Tuple[str, List[str]]]:
    if depth > 4 or not code.strip():
        return None
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        if runner_only and not re.search(r"(?m)^\s*[!%]", code):
            return None
        stripped = "\n".join(re.sub(r"^\s*[!%]+", "", line) for line in code.split("\n"))
        return _scan_bash(stripped, depth + 1)
    runs = False
    strings: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == "pip":
                    return "import pip", []
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] == "pip":
                return "import pip", []
        elif isinstance(node, ast.Call):
            name = _call_name(node.func)
            if name in _PY_IMPORT_LOADERS and node.args:
                target = _const_text(node.args[0]) or ""
                if target.split(".")[0] == "pip":
                    return f"{name}('pip')", []
            if name == "main" and isinstance(node.func, ast.Attribute) and _call_name(node.func.value) == "pip":
                return "pip.main", []
            if name in _PY_RUNNERS:
                runs = True
                args = [_const_text(a) for a in node.args]
                if any(a is not None for a in args):
                    strings.append(" ".join(shlex.quote(a) if a is not None else "X" for a in args))
        if isinstance(node, (ast.Constant, ast.JoinedStr, ast.BinOp, ast.List, ast.Tuple)):
            text = _const_text(node)
            if text and len(text) < 20000:
                strings.append(text)
    if runs or not runner_only:
        for text in strings:
            hit = _scan_bash(text, depth + 1)
            if hit:
                return hit
    return None


# ── entry ─────────────────────────────────────────────────────────────────

def _code_of(tool_name: str, content) -> str:
    text = str(content or "")
    if text.lstrip().startswith("{"):
        try:
            payload = json.loads(text)
        except (TypeError, ValueError):
            return text
        if isinstance(payload, dict):
            return str(payload.get("code") or payload.get("command") or "")
    return text


def install_attempt(tool_name, content) -> Optional[Tuple[str, List[str]]]:
    """(what, package words) for a package-manager install in a shell / python call, else None."""
    if tool_name not in SHELL_TOOLS:
        return None
    code = _code_of(tool_name, content)
    if not code.strip():
        return None
    try:
        if tool_name == "python":
            return _scan_python(code)
        return _scan_bash(code)
    except RecursionError:
        return "unparsable install", []


def refusal(tool_name, content) -> Optional[str]:
    """Refusal text for the agent, or None. Independent of approval mode, grants and rules."""
    hit = install_attempt(tool_name, content)
    if hit is None:
        return None
    what, words = hit
    if tool_name == "host_shell":
        return (f"Refused: installing packages on the host is not allowed (`{what}`). It is the user's own "
                "machine: give the user the exact command and why, and let them run it. install_packages only "
                "installs into the sandbox. Do not retry with another spelling.")
    pyish = what.split(" ")[0] in ("pip", "uv", "uvx", "pipx", "poetry", "pdm", "pipenv", "conda",
                                   "setup.py", "import", "pip.main") or "pip" in what
    names = _pip_names(words) if pyish else []
    example = json.dumps({"packages": names or ["<name>"]})
    return (f"Refused: installing packages from the shell is not allowed (`{what}`). Python packages: "
            f"call the install_packages tool, e.g. install_packages {example} (optional \"scope\": "
            "\"chat\" for this chat's own venv); known packages are reviewed, new ones go to the user's card "
            "with their PyPI details. Requirement files, URLs and local paths are not installable. Other "
            "package managers (npm, apt, cargo, ...) are not available to you: say what you need and why. "
            "Do not retry with another spelling.")
