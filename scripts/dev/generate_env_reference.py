#!/usr/bin/env python3
"""Generate env-var reference.

    python3 scripts/dev/generate_env_reference.py [--check | --stdout | --list]

Finds reads three ways: direct reads keyed by OUTIS_* (any receiver), calls to
detected env-reader helpers, and a regex sweep for reads inside string literals.
"""
import argparse
import ast
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_PATH = REPO_ROOT / "docker" / "ENVIRONMENT.md"
PREFIX = "OUTIS_"

SOURCE_ROOTS = (
    "app.py",
    "core",
    "scripts",
    "image_servers",
    "src",
    "tests",
    "webexplorer",
)

ENVIRON_READERS = ("get", "setdefault", "pop")

EXCLUDED_FILES = ("scripts/dev/generate_env_reference.py",)

# Text sweep for reads AST can't see; lookahead skips subscript assignment.
TEXT_READ_RE = re.compile(
    r"""(?:os\.)?(?:environ\.(?:get|setdefault|pop)|getenv)\(\s*['"]([A-Z][A-Z0-9_]+)['"]"""
    r"""|environ\[\s*['"]([A-Z][A-Z0-9_]+)['"]\s*\](?!\s*=[^=])"""
)

ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")

IGNORED_NAMES: frozenset[str] = frozenset({"WANT"})

NAME_PATTERNS: tuple[tuple[str, str, str, str], ...] = (
    ("{}<NAME>", "src/models/hosts.py", "ENV_NAME_PREFIX", "valid_env_name"),
    ("<NAME>{}", "src/models/hosts.py", "ENV_NAME_SUFFIX", "valid_env_name"),
)

AREA_ORDER = (
    "Deployment and first run",
    "Server, network and storage",
    "Data directories and paths",
    "Model routing and providers",
    "Embeddings and vector store",
    "Agent loop and tool execution",
    "Approvals, sandbox shell and MCP",
    "Automations and Tasks",
    "Container and workspace mounts",
    "Email",
    "Calendar, notes and single-user mode",
    "Upload and media limits",
    "Search",
    "Web explorer service",
    "Outbound address guards",
    "Memory and skills",
    "Speech and vision models",
    "Auth and internal API",
    "Process and platform environment",
    "Testing, capture and development tooling",
    "Build and release metadata",
)

USER = "user"
INTERNAL = "internal"


@dataclass
class Read:
    """One place a variable is read."""

    path: str
    lineno: int
    how: str
    default: str | None

    @property
    def location(self) -> str:
        return f"{self.path}:{self.lineno}"


@dataclass
class Variable:
    name: str
    reads: list[Read] = field(default_factory=list)

    @property
    def primary(self) -> Read:
        """Read to quote: app code over tooling over tests."""
        return min(self.reads, key=_read_rank)

    @property
    def defaults(self) -> list[str]:
        seen = []
        for read in sorted(self.reads, key=_read_rank):
            shown = read.default if read.default is not None else "unset"
            if shown not in seen:
                seen.append(shown)
        return seen

    @property
    def test_only(self) -> bool:
        return all(read.path.startswith("tests/") for read in self.reads)


def _read_rank(read: "Read") -> tuple[int, int, str, int]:
    """Sort key: app > tooling > tests; explicit default first within tier."""
    if read.path.startswith("tests/"):
        tier = 3
    elif read.path.startswith("scripts/"):
        tier = 2
    else:
        tier = 0
    return (tier, 0 if read.default is not None else 1, read.path, read.lineno)


def iter_source_files(repo_root: Path):
    for entry in SOURCE_ROOTS:
        target = repo_root / entry
        if target.is_file():
            candidates = [target]
        elif target.is_dir():
            candidates = sorted(target.rglob("*.py"))
        else:
            continue
        for path in candidates:
            if "__pycache__" in path.parts:
                continue
            if path.relative_to(repo_root).as_posix() in EXCLUDED_FILES:
                continue
            yield path


def _read_text(path: Path) -> str:
    """File text; removed file reads as empty."""
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _fold(node: ast.AST, constants: dict[str, ast.AST]) -> str:
    """Render default expr, resolving one level of module literal / dataclass default."""
    if isinstance(node, ast.Name) and node.id in constants:
        return ast.unparse(constants[node.id])
    if isinstance(node, ast.Attribute):
        resolved = constants.get(f".{node.attr}")
        if resolved is not None:
            return ast.unparse(resolved)
    return ast.unparse(node)


def _collect_constants(tree: ast.Module) -> dict[str, ast.AST]:
    """Module-level `NAME = <expr>` bindings plus dataclass defaults keyed `.field`."""
    constants: dict[str, ast.AST] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    constants[target.id] = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.value is not None:
                constants[node.target.id] = node.value
        elif isinstance(node, ast.ClassDef):
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    if stmt.value is not None:
                        constants.setdefault(f".{stmt.target.id}", stmt.value)
    return constants


def _env_name(node: ast.AST, constants: dict[str, ast.AST]) -> str | None:
    """Variable name a call/subscript argument refers to, if any."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        bound = constants.get(node.id)
        if isinstance(bound, ast.Constant) and isinstance(bound.value, str):
            return bound.value
        return SHARED_NAME_CONSTANTS.get(node.id)
    if isinstance(node, ast.Attribute):
        return SHARED_NAME_CONSTANTS.get(node.attr)
    return None


SHARED_NAME_CONSTANTS: dict[str, str] = {}


def _shared_name_constants(repo_root: Path) -> dict[str, str]:
    found: dict[str, str] = {}
    for path in iter_source_files(repo_root):
        text = _read_text(path)
        if "_ENV" not in text:
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for key, value in _collect_constants(tree).items():
            if (key.endswith("_ENV") and isinstance(value, ast.Constant)
                    and isinstance(value.value, str) and ENV_NAME_RE.match(value.value)):
                found.setdefault(key, value.value)
    return found


def _is_environ(node: ast.AST | None) -> bool:
    """Whether receiver looks like env mapping (`environ`, names containing `env`)."""
    if isinstance(node, ast.Attribute):
        return "env" in node.attr.lower()
    if isinstance(node, ast.Name):
        return "env" in node.id.lower()
    if isinstance(node, ast.Call):
        return any(_is_environ(arg) for arg in node.args) or _is_environ(
            getattr(node.func, "value", None)
        )
    return False


def find_env_reader_helpers(tree: ast.Module) -> dict[str, tuple[int, bool]]:
    """Module functions reading env from a parameter.

    Returns name -> (name-param index, env-like receiver?). Nested functions count.
    """
    helpers: dict[str, tuple[int, bool]] = {}
    for func in ast.walk(tree):
        if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        params = [arg.arg for arg in func.args.posonlyargs + func.args.args]
        if not params:
            continue
        for node in ast.walk(func):
            arg = None
            envish = False
            if isinstance(node, ast.Call):
                attr = getattr(node.func, "attr", None)
                base = getattr(node.func, "value", None)
                if node.args and attr in ENVIRON_READERS:
                    arg = node.args[0]
                    envish = _is_environ(base)
                elif node.args and (attr == "getenv" or getattr(node.func, "id", None) == "getenv"):
                    arg = node.args[0]
                    envish = True
            elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
                arg = node.slice
                envish = _is_environ(node.value)
            if isinstance(arg, ast.Name) and arg.id in params:
                index = params.index(arg.id)
                if envish or func.name not in helpers:
                    helpers[func.name] = (index, envish)
                if envish:
                    break
    changed = True
    while changed:
        changed = False
        for func in ast.walk(tree):
            if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)) or func.name in helpers:
                continue
            params = [arg.arg for arg in func.args.posonlyargs + func.args.args]
            for node in ast.walk(func):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
                    continue
                inner = helpers.get(node.func.id)
                if inner is None or len(node.args) <= inner[0]:
                    continue
                arg = node.args[inner[0]]
                if isinstance(arg, ast.Name) and arg.id in params:
                    helpers[func.name] = (params.index(arg.id), inner[1])
                    FORWARDING_HELPERS.add(func.name)
                    changed = True
                    break
    return helpers


FORWARDING_HELPERS: set[str] = set()


def _string_constants(node: ast.AST | None, constants: dict[str, ast.AST],
                      local: dict[str, ast.AST], depth: int = 0) -> list[str]:
    """Env-shaped string literals an iterable expr can yield (follows names, dict .get/.values/.items)."""
    if node is None or depth > 3:
        return []
    if isinstance(node, ast.Name):
        bound = local.get(node.id, constants.get(node.id))
        return _string_constants(bound, constants, local, depth + 1)
    if isinstance(node, ast.Call):
        base = getattr(node.func, "value", None)
        if getattr(node.func, "attr", None) in ("get", "values", "items", "keys"):
            return _string_constants(base, constants, local, depth + 1)
        return []
    out: list[str] = []
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            if ENV_NAME_RE.match(child.value):
                out.append(child.value)
    return out


def _loop_names(tree: ast.Module, constants: dict[str, ast.AST]) -> dict[int, dict[str, list[str]]]:
    """Per function id: loop vars bound to literal name lists."""
    loops: dict[int, dict[str, list[str]]] = {}
    scopes = [tree] + [n for n in ast.walk(tree)
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    for scope in scopes:
        local: dict[str, ast.AST] = {}
        for node in ast.walk(scope):
            if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                    and isinstance(node.targets[0], ast.Name):
                local[node.targets[0].id] = node.value
        found: dict[str, list[str]] = {}
        for node in ast.walk(scope):
            iters = []
            if isinstance(node, (ast.For, ast.AsyncFor)) and isinstance(node.target, ast.Name):
                iters.append((node.target.id, node.iter))
            elif isinstance(node, ast.comprehension) and isinstance(node.target, ast.Name):
                iters.append((node.target.id, node.iter))
            for target, iterable in iters:
                names = _string_constants(iterable, constants, local)
                if names:
                    found.setdefault(target, [])
                    found[target] += [n for n in names if n not in found[target]]
        loops[id(scope)] = found
    return loops


def _enclosing_scopes(tree: ast.Module) -> dict[int, int]:
    """Node id -> innermost enclosing function (or module) id."""
    owner: dict[int, int] = {}

    def visit(node: ast.AST, scope: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            inner = child if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else scope
            owner[id(child)] = id(inner)
            visit(child, inner)

    visit(tree, tree)
    return owner


def _fstring_pattern(node: ast.AST) -> str | None:
    """`f"PREFIX_{x}_SUFFIX"` -> `PREFIX_<NAME>_SUFFIX`, for dynamic reads."""
    if not isinstance(node, ast.JoinedStr):
        return None
    parts = []
    for value in node.values:
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            parts.append(value.value)
        else:
            parts.append("<NAME>")
    pattern = "".join(parts)
    literal = re.sub(r"<[^>]*>", "", pattern)
    return pattern if literal and re.fullmatch(r"[A-Z0-9_]+", literal) else None


def _counts(name: str, envish: bool) -> bool:
    """OUTIS_* from any receiver; others only from env mapping."""
    if name.startswith(PREFIX):
        return True
    shape = name.replace("<NAME>", "X")
    return envish and bool(ENV_NAME_RE.match(shape)) and name not in IGNORED_NAMES


def scan_file(path: Path, repo_root: Path) -> list[tuple[str, Read]]:
    """All env reads in one file."""
    rel = path.relative_to(repo_root).as_posix()
    text = _read_text(path)
    if "environ" not in text and "getenv" not in text and PREFIX not in text:
        return []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []

    constants = _collect_constants(tree)
    helpers = find_env_reader_helpers(tree)
    loops = _loop_names(tree, constants)
    owner = _enclosing_scopes(tree)
    results: list[tuple[str, Read]] = []
    seen_by_ast: set[str] = set()

    for node in ast.walk(tree):
        arg = None
        how = None
        default_node = None
        envish = False

        if isinstance(node, ast.Call):
            func = node.func
            attr = getattr(func, "attr", None)
            base = getattr(func, "value", None)
            if node.args and attr in ENVIRON_READERS and base is not None:
                arg = node.args[0]
                how = f"environ.{attr}"
                default_node = node.args[1] if len(node.args) > 1 else None
                envish = _is_environ(base)
            elif node.args and attr == "getenv" and base is not None:
                arg = node.args[0]
                how = "os.getenv"
                default_node = node.args[1] if len(node.args) > 1 else None
                envish = True
            elif isinstance(func, ast.Name) and func.id in helpers:
                index, envish = helpers[func.id]
                if len(node.args) > index:
                    arg = node.args[index]
                    how = f"{func.id}()"
                    if len(node.args) > index + 1 and func.id not in FORWARDING_HELPERS:
                        default_node = node.args[index + 1]
            elif isinstance(func, ast.Name) and func.id == "getenv" and node.args:
                arg = node.args[0]
                how = "os.getenv"
                default_node = node.args[1] if len(node.args) > 1 else None
                envish = True
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
            arg = node.slice
            how = "environ[...]"
            envish = _is_environ(node.value)

        if arg is None:
            continue
        names: list[str] = []
        name = _env_name(arg, constants)
        if name:
            names = [name]
        elif isinstance(arg, ast.Name) and envish:
            names = loops.get(owner.get(id(node), id(tree)), {}).get(arg.id, [])
            if not names:
                names = loops.get(id(tree), {}).get(arg.id, [])
            if names:
                how = f"{how} (loop over names)"
        elif envish:
            pattern = _fstring_pattern(arg)
            if pattern:
                names = [pattern]
                how = f"{how} (name built at runtime)"
        default = _fold(default_node, constants) if default_node is not None else None
        for name in names:
            if not _counts(name, envish or name.startswith(PREFIX)):
                continue
            results.append((name, Read(rel, node.lineno, how, default)))
            seen_by_ast.add(name)

    # Pass 3: reads AST can't reach
    for lineno, line in enumerate(text.splitlines(), start=1):
        for match in TEXT_READ_RE.finditer(line):
            name = match.group(1) or match.group(2)
            if name in seen_by_ast or not _counts(name, True):
                continue
            results.append((name, Read(rel, lineno, "read in generated code", None)))
    return results


def _module_string(tree: ast.Module, name: str) -> str | None:
    bound = _collect_constants(tree).get(name)
    if isinstance(bound, ast.Constant) and isinstance(bound.value, str):
        return bound.value
    return None


def scan_name_patterns(repo_root: Path) -> list[tuple[str, Read]]:
    """Admin-named vars (e.g. `api_key_env`) read after NAME_PATTERNS validator; each validator call = read."""
    trees: dict[str, ast.Module] = {}
    calls: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for path in iter_source_files(repo_root):
        rel = path.relative_to(repo_root).as_posix()
        text = _read_text(path)
        validators = [v for _, _, _, v in NAME_PATTERNS if v in text]
        if not validators:
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        trees[rel] = tree
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                called = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                if called in validators:
                    calls[called].append((rel, node.lineno))
    results = []
    for template, anchor_file, constant, validator in NAME_PATTERNS:
        tree = trees.get(anchor_file)
        value = _module_string(tree, constant) if tree is not None else None
        if not value:
            continue
        pattern = template.format(value)
        for rel, lineno in calls.get(validator, []):
            results.append((pattern, Read(rel, lineno, f"name checked by {validator}()", None)))
    return results


def collect(repo_root: Path = REPO_ROOT) -> dict[str, Variable]:
    variables: dict[str, Variable] = {}
    SHARED_NAME_CONSTANTS.clear()
    SHARED_NAME_CONSTANTS.update(_shared_name_constants(repo_root))
    for path in iter_source_files(repo_root):
        for name, read in scan_file(path, repo_root):
            variables.setdefault(name, Variable(name)).reads.append(read)
    for name, read in scan_name_patterns(repo_root):
        variables.setdefault(name, Variable(name)).reads.append(read)
    for variable in variables.values():
        variable.reads.sort(key=_read_rank)
    return dict(sorted(variables.items()))


VARIABLE_NOTES: dict[str, tuple[str, str, str]] = {
    "PARAKEET_MODEL": (
        "Speech and vision models", USER,
        "Model name the optional Parakeet speech server loads (onnx-asr); default Parakeet TDT 0.6B v3.",
    ),
    "PARAKEET_HOST": (
        "Speech and vision models", USER,
        "Address the optional Parakeet speech server listens on.",
    ),
    "PARAKEET_PORT": (
        "Speech and vision models", USER,
        "Port the optional Parakeet speech server listens on; add it as a host in Settings > Hosts.",
    ),
    "OUTIS_KOKORO_DIR": (
        "Speech and vision models", USER,
        "Folder with the Kokoro-82M ONNX model and voices (the image sets /opt/outis-kokoro; a checkout defaults to data/models/kokoro, filled by scripts/ops/fetch_kokoro.py).",
    ),
    "OUTIS_KOKORO_THREADS": (
        "Speech and vision models", USER,
        "onnxruntime threads per Kokoro synthesis (default 4), so server speech leaves cores for the model engine and the sandbox.",
    ),
    "ORT_DISABLE_TELEMETRY": (
        "Speech and vision models", INTERNAL,
        "Set to 1 by the app before onnxruntime loads (and by the images): without it onnxruntime sends usage telemetry to Microsoft during inference.",
    ),
    "OUTIS_TRUSTED_MCP_SERVERS": (
        "Approvals, sandbox shell and MCP", USER,
        "Comma-separated trusted MCP server ids / names (tools in every request, MCP trust rule R1: unattended non-destructive writes, results and instructions trusted, run API use); merged with the Settings list.",
    ),
    "OUTIS_TRUSTED_INTEGRATIONS": (
        "Approvals, sandbox shell and MCP", USER,
        "Comma-separated integration names `api_call` may reach for every request; only those are sealed as backends.",
    ),
    "OUTIS_SHELL_SSH_TARGET": (
        "Approvals, sandbox shell and MCP", USER,
        "`user@host` of a sandbox container; when set, the agent's bash/python tools run there over SSH instead of inside the app container.",
    ),
    "OUTIS_SHELL_SSH_KEY": (
        "Approvals, sandbox shell and MCP", USER,
        "Private key file for the sandbox SSH connection.",
    ),
    "OUTIS_SHELL_SSH_KNOWN_HOSTS": (
        "Approvals, sandbox shell and MCP", USER,
        "known_hosts file pinning the sandbox host key.",
    ),
    "OUTIS_SHELL_SSH_PORT": (
        "Approvals, sandbox shell and MCP", USER,
        "SSH port of the sandbox container when it is not 22.",
    ),
    "OUTIS_HOST_SHELL_SSH_TARGET": (
        "Approvals, sandbox shell and MCP", USER,
        "`user@host` (a dedicated, unprivileged user) for \"Run on host\": a bash/python call with run_scope host runs there over SSH after the user's own card; unset = no host runs.",
    ),
    "OUTIS_HOST_SHELL_SSH_KEY": (
        "Approvals, sandbox shell and MCP", USER,
        "Private key file for the host SSH connection (default /app/.ssh/host_ed25519).",
    ),
    "OUTIS_HOST_SHELL_SSH_KNOWN_HOSTS": (
        "Approvals, sandbox shell and MCP", USER,
        "known_hosts file pinning the host's SSH key (default /app/.ssh/known_hosts_host).",
    ),
    "OUTIS_HOST_SHELL_SSH_PORT": (
        "Approvals, sandbox shell and MCP", USER,
        "SSH port of the host when it is not 22.",
    ),
    "OUTIS_HOST_SHELL_WORKDIR": (
        "Approvals, sandbox shell and MCP", USER,
        "Directory a host run starts in (default: the SSH user's login directory).",
    ),
    "OUTIS_SHELL_PKG_SSH_TARGET": (
        "Approvals, sandbox shell and MCP", USER,
        "`user@host` of a separate package user in the sandbox (e.g. `pyadmin@sandbox`) that runs the Python packages installs and owns the venvs (agent user read-only); unset = installs run as the agent's sandbox user and the page warns.",
    ),
    "OUTIS_VIDEO_FRAME_RENDERER": (
        "Upload and media limits", USER,
        "Who draws video animation clips: `browser` (default: WebExplorer's Chromium plays the Gallery's SVG; the engine draws with a job note when it cannot) or `engine` (the built-in frame engine only).",
    ),
    "OUTIS_VISUAL_RENDER_PROCESS": (
        "Upload and media limits", USER,
        "Run visual-tool renders, inspect_media SVG looks and SVG posters in warm worker processes so they never stall the app's requests; unset = on, `0` = in the app process (tests).",
    ),
    "OUTIS_SHELL_SSH_MUX": (
        "Approvals, sandbox shell and MCP", USER,
        "Share one SSH master connection (ControlMaster) for sandbox shell calls; unset = on, `0` = a fresh connection per call. `-R` bridge calls and background jobs always connect directly.",
    ),
    "OUTIS_SHELL_SSH_MUX_DIR": (
        "Approvals, sandbox shell and MCP", USER,
        "Folder for the SSH master sockets (default /tmp/outis-ssh-<uid>; private 0700; too long a path turns reuse off).",
    ),
    "OUTIS_SHELL_PKG_SSH_KEY": (
        "Approvals, sandbox shell and MCP", USER,
        "Private key file for the package user's SSH connection (default /app/.ssh/sandbox_pkg_ed25519).",
    ),
    "OUTIS_SHELL_PKG_SSH_KNOWN_HOSTS": (
        "Approvals, sandbox shell and MCP", USER,
        "known_hosts file for the package user's connection (default: OUTIS_SHELL_SSH_KNOWN_HOSTS, the same sandbox).",
    ),
    "OUTIS_SHELL_PKG_SSH_PORT": (
        "Approvals, sandbox shell and MCP", USER,
        "SSH port for the package user (default: OUTIS_SHELL_SSH_PORT).",
    ),
    "OUTIS_SANDBOX_PY_BASELINE": (
        "Approvals, sandbox shell and MCP", USER,
        "Baseline Python venv of the sandbox image whose python the python tool prefers and every package venv layers on (default /opt/outis-py).",
    ),
    "OUTIS_SANDBOX_PYENV_ROOT": (
        "Approvals, sandbox shell and MCP", USER,
        "Sandbox folder holding the extra Python package venvs of Settings > Agent Tools > Python packages (default /workspace/.outis/pyenv).",
    ),
    "OUTIS_PYPI_BASE_URL": (
        "Approvals, sandbox shell and MCP", USER,
        "Base URL the Python packages page's PyPI browser reads (default https://pypi.org; a mirror with the same JSON API).",
    ),
    "OUTIS_FORGE_URL": (
        "Approvals, sandbox shell and MCP", USER,
        "Base URL of the user's Forgejo for the agent's git (https://host[:port], or http://name:port for a Forgejo on the same host reached over docker0); used while the forge_url setting is empty. The stack sets it from FORGEJO_URL, which also opens exactly that host and port in the egress proxy and reaches the sandbox.",
    ),
    "OUTIS_EGRESS_PROXY": (
        "Approvals, sandbox shell and MCP", USER,
        "Egress proxy the Git forge card's check goes through, as the sandbox's git does (default http://172.30.99.3:8888, the stack's egress-proxy on sandbox-net; by IP, since tinyproxy only admits that subnet).",
    ),
    "OUTIS_SHELL_WORKDIR": (
        "Approvals, sandbox shell and MCP", USER,
        "Working directory of the sandbox shell, as shown to the model and the approval reviewer (default /workspace).",
    ),
    "OUTIS_SCRIPT_TOOLS": (
        "Approvals, sandbox shell and MCP", USER,
        "0 turns off the per-run script tool bridge (agent python / bash scripts calling Outis tools); 1 forces it on. Unset = on, except for a remote sandbox shared by several app users.",
    ),
    "OUTIS_SHELL_TOOL_SOCKET_DIR": (
        "Approvals, sandbox shell and MCP", USER,
        "Directory inside the sandbox container where ssh creates the forwarded script tool bridge socket (default /tmp; must be writable by the sandbox user).",
    ),
    "OUTIS_SHELL_REVIEW_TRIGGERS_FILE": (
        "Approvals, sandbox shell and MCP", USER,
        "File of regex patterns (one per line) that send a shell command to the approval reviewer; used when the `approval_watch_patterns` setting is empty.",
    ),
    "OUTIS_SHELL_BLOCKED_FILE": (
        "Approvals, sandbox shell and MCP", USER,
        "File of regex patterns for shell commands that are always refused; used when the `approval_blocked_patterns` setting is empty.",
    ),
    "OUTIS_MCP_AUTO_RECONNECT": (
        "Approvals, sandbox shell and MCP", USER,
        "Set to 0 to turn off automatic MCP reconnects and per-call timeouts and get the upstream call path back.",
    ),
    "OUTIS_MCP_OSV_CHECK": (
        "Approvals, sandbox shell and MCP", USER,
        "Set to 0 to skip the OSV malware lookup that runs before an npx / uvx / pipx MCP server starts; a package with a MAL- advisory is not started.",
    ),
    "OUTIS_MCP_OSV_FAIL_CLOSED": (
        "Approvals, sandbox shell and MCP", USER,
        "Set to 1 to refuse to start an npx / uvx / pipx MCP server when OSV can't be reached; the default starts it with a warning in the log.",
    ),
    "OUTIS_VAULT_DIR": (
        "Data directories and paths", USER,
        "Folder of the notes vault (one sub-folder per user that Obsidian can open, e.g. a Syncthing folder); default `<data dir>/vault`.",
    ),
    "OUTIS_MANUAL": (
        "Data directories and paths", USER,
        "Set to 0 to stop installing the app manual into each user's wiki folder `Manual/` (read-only pages, refreshed on upgrade); pages already installed stay.",
    ),
    "OUTIS_RESEARCH_VAULT": (
        "Data directories and paths", USER,
        "Each research mirrored as generated wiki pages in the owner's vault (`Research/<Name>/`): `1` (default) re-renders its pages a moment after it changes, `manual` only queues them, `0` turns the mirror off.",
    ),
    "OUTIS_LOG_REDACT": (
        "Agent loop and tool execution", USER,
        "Set to 0, false, no or off to stop masking tokens, keys and passwords in the app's log output.",
    ),
    "OUTIS_TOKEN_ROUTE_GATE": (
        "Auth and internal API", USER,
        "Set to 0, false, no or off to let `ody_` API tokens reach every route again (exclusive `agent:run` / `log:write` tokens still reach only their routes); by default they reach only chat, sessions, history, models, uploads, chat images, `/api/v1/chat` and the companion routes.",
    ),
    "OUTIS_SOURCE_URL": (
        "Auth and internal API", USER,
        "Public URL of this install's source code (AGPL-3.0 section 13), linked from Settings > Account > About and the login footer; unset links github.com/TheRealBeef/outis.",
    ),
    "OUTIS_CSRF_GATE": (
        "Auth and internal API", USER,
        "Set to 0, false, no or off to stop refusing cookie-authed POST/PUT/PATCH/DELETE `/api/` calls that come from another origin (`Sec-Fetch-Site` cross-site or same-site, or a foreign `Origin`); on by default.",
    ),
    "OUTIS_AUTOMATION_UNATTENDED_TOOLS": (
        "Automations and Tasks", USER,
        "Comma-separated tools (`api_call`, or `<mcp server>:<tool>`) scheduled automations may run without an approval card; merged with the Settings list.",
    ),
    "OUTIS_TICKTICK_SYNC": (
        "Automations and Tasks", USER,
        "Set to 0, false, no or off to stop seeding the per-owner TickTick pull automation; \"Sync now\" still works and task reminders keep running.",
    ),
    "FONTCONFIG_FILE": (
        "Process and platform environment", INTERNAL,
        "Fontconfig file (standard). The SVG rasteriser includes it (default /etc/fonts/fonts.conf) in the per-SVG config that hands rsvg the fonts an SVG embeds.",
    ),
    "OUTIS_EVAL_URL": (
        "Testing, capture and development tooling", INTERNAL,
        "Base URL of the running app that scripts/evals/eval_outis.py drives; `--base-url` wins.",
    ),
    "OUTIS_EVAL_USER": (
        "Testing, capture and development tooling", INTERNAL,
        "Login user for scripts/evals/eval_outis.py when `--username` is not given.",
    ),
    "OUTIS_EVAL_PASSWORD": (
        "Testing, capture and development tooling", INTERNAL,
        "Login password for scripts/evals/eval_outis.py when `--password` is not given; read once, never stored.",
    ),
    "OUTIS_TEST_CHROMIUM": (
        "Testing, capture and development tooling", INTERNAL,
        "Path to a Chromium binary for the local browser tests when the Playwright download is not used.",
    ),
    "OUTIS_TEST_NODE": (
        "Testing, capture and development tooling", INTERNAL,
        "Path to the node binary the JS module tests run (tests/helpers/node.py); otherwise node on PATH, then the venv's.",
    ),
    "OUTIS_SMOKE_LOG": (
        "Testing, capture and development tooling", INTERNAL,
        "Any value makes the local browser tests print the end of the test server's log on teardown.",
    ),
    "OUTIS_TEST_APP_SERVER_PREFORK": (
        "Testing, capture and development tooling", INTERNAL,
        "Set to 0 to stop the browser tests' server pool from booting the next app server in the "
        "background; each server then boots and stops on its test's clock (for timing comparisons).",
    ),
    "OUTIS_TEST_ORDER": (
        "Testing, capture and development tooling", INTERNAL,
        "Set to collected to keep the collected test order under -n N --dist worksteal; by default "
        "tests/_infra/xdist_order.py starts each worker's slice with the browser tests.",
    ),
    "OUTIS_TEST_APP_SERVER_SHARED": (
        "Testing, capture and development tooling", INTERNAL,
        "Set to 1 to make every browser test module share one app server per worker, as the modules "
        "with APP_SERVER_SHARED = True do (used to check a module before setting that flag); 0 turns "
        "sharing off everywhere.",
    ),
    "OUTIS_WEB_VIEW_SYNC": (
        "Testing, capture and development tooling", INTERNAL,
        "Set to 0 to keep web view settings per browser instead of syncing them to the account (test servers use 0 so seeded localStorage holds).",
    ),
    "OUTIS_UX_SHOTS": (
        "Testing, capture and development tooling", INTERNAL,
        "Directory where some local browser tests also save screenshots for a visual check.",
    ),
    "OUTIS_ADMIN_USER": (
        "Deployment and first run", USER,
        "Username for the admin account created on first run. Setup uses env vars "
        "first, then an interactive prompt, then a random password.",
    ),
    "OUTIS_ADMIN_PASSWORD": (
        "Deployment and first run", USER,
        "Password for the admin account created on first run. Setup refuses a value "
        "shorter than its minimum length rather than silently falling back.",
    ),
    "OUTIS_SKIP_ADMIN_PROMPT": (
        "Deployment and first run", USER,
        "Any non-empty value suppresses the interactive admin-credential prompt even "
        "on a TTY, for unattended installs.",
    ),
    "OUTIS_INPROCESS_AUTOMATIONS": (
        "Deployment and first run", USER,
        "Set to 0, false, no or off to stop the in-process automation runner, for "
        "deployments where an external worker starts the runs.",
    ),
    "OUTIS_INPROCESS_POLLERS": (
        "Deployment and first run", USER,
        "The same off switch for the in-process email pollers, when "
        "`outis-mail poll-scheduled` is the sole external driver.",
    ),
    "OUTIS_STARTUP_WARMUPS": (
        "Deployment and first run", USER,
        "Opt-in startup pings of the configured model endpoints. Off by default "
        "because they compete with the first seconds of UI use.",
    ),
    "OUTIS_MODEL_KEEPALIVE": (
        "Deployment and first run", USER,
        "Opt-in periodic model keep-alive pings. Off by default: the ping path runs "
        "model discovery, so stale LAN endpoints add background pressure.",
    ),
    "OUTIS_SLOW_REQUEST_LOG_SECONDS": (
        "Deployment and first run", USER,
        "Request duration in seconds above which the middleware logs a slow-request "
        "warning.",
    ),
    "OUTIS_REQUIRE_TOOL_INDEX_READY": (
        "Deployment and first run", USER,
        "Set truthy to make semantic tool-index readiness gate startup. Off by "
        "default so an install stays available on deterministic tool selection.",
    ),
    "OUTIS_VECTOR_WARMUP": (
        "Deployment and first run", USER,
        "Set to 0, false, no or off to skip the background ChromaDB connect of the "
        "memory and RAG stores at startup; they then connect on first use. Launched "
        "test app servers set it to 0.",
    ),
    "OUTIS_TOOL_INDEX_PREWARM": (
        "Deployment and first run", USER,
        "Set to 0, false, no or off to skip background initialization of semantic "
        "tool retrieval at startup.",
    ),
    "OUTIS_CONTAINER_NETWORK_MODE": (
        "Deployment and first run", USER,
        "Declares the container's Docker network mode. Set to `host` to skip "
        "host-gateway probing when discovering local model endpoints.",
    ),

    "OUTIS_DATA_DIR": (
        "Data directories and paths", USER,
        "Root directory for every persisted file. Prefer this over the per-path "
        "overrides; the rest of `src/constants.py` derives from it.",
    ),
    "OUTIS_MAIL_ATTACHMENTS_DIR": (
        "Data directories and paths", USER,
        "Dedicated override for the mail attachment store, which otherwise lives "
        "under the data directory.",
    ),
    "OUTIS_INTERNAL_BASE": (
        "Auth and internal API", USER,
        "Base URL the in-app tool layer uses for loopback HTTP calls. Set it when "
        "the app is not reachable at the port it thinks it is bound to.",
    ),

    "OUTIS_AGENT_TIME_LEDGER": (
        "Model routing and providers", USER,
        "On by default. Set 0, false, no or off to stop timing agent runs, model calls and tools "
        "into data/agent_time.db (the agent_time_ledger setting also turns it off).",
    ),
    "OUTIS_LOCAL_MODEL_GATE": (
        "Model routing and providers", USER,
        "On by default. Set 0, false, no or off to drop the gate that checks a local "
        "endpoint before routing a request to it.",
    ),
    "OUTIS_MLX_IMAGE_VLM_MODEL": (
        "Model routing and providers", USER,
        "Vision-language model id for the MLX image server script. Required unless "
        "`--vlm-model` is passed on the command line.",
    ),
    "OUTIS_DEBUG_LLM_SHAPE": (
        "Model routing and providers", INTERNAL,
        "Truthy logs the shape of streamed provider chunks. Debugging aid for "
        "provider response parsing.",
    ),

    "OUTIS_TOOL_APPROVAL_GATE": (
        "Agent loop and tool execution", USER,
        "Security-relevant. On by default: after external content enters a run, "
        "tools that execute code, mutate state or cause external side effects need "
        "a separate approval. Set to 0 to opt out.",
    ),
    "OUTIS_MCP_ALLOWED_COMMANDS": (
        "Agent loop and tool execution", USER,
        "Security-relevant. Comma-separated allowlist of MCP launcher basenames the "
        "agent may start. Empty by default, and the deny list still wins.",
    ),
    "OUTIS_PYTHON_TOOL_SITE_PACKAGES": (
        "Agent loop and tool execution", USER,
        "Security-relevant. Absolute package roots, separated by the platform path "
        "separator, exposed to the sandboxed Python tool. Empty exposes none.",
    ),
    "OUTIS_DISABLE_MCP": (
        "Agent loop and tool execution", USER,
        "Truthy skips the built-in MCP server (only the email server is built in), "
        "as an escape hatch for compatibility problems; "
        "user-added servers still connect. Launched test app servers set it "
        "(tests/helpers/app_server_pool.py); the `builtin_mcp` fixture turns it back off.",
    ),
    "OUTIS_SCRIPT_HOST": (
        "Agent loop and tool execution", USER,
        "Default host for the run-script action. `localhost`, `127.0.0.1`, `local` "
        "and empty run locally; any other value runs over SSH.",
    ),
    "OUTIS_CAPTURE_MODEL_REQUESTS": (
        "Agent loop and tool execution", INTERNAL,
        "Truthy writes model-request snapshots for local debugging. The marker file "
        "`/tmp/outis_capture_model_requests` enables the same thing.",
    ),

    "OUTIS_WORKSPACE_MOUNTS": (
        "Container and workspace mounts", USER,
        "`host=container` path pairs separated by commas or semicolons, so the agent "
        "can translate a container path back to the host path a user typed.",
    ),
    "OUTIS_WORKSPACE_HOST_ROOT": (
        "Container and workspace mounts", USER,
        "Single host-side root, paired with the container root below. Simpler than "
        "the explicit mount list when there is only one mount.",
    ),
    "OUTIS_WORKSPACE_CONTAINER_ROOT": (
        "Container and workspace mounts", USER,
        "Container-side root that the host root maps onto. An `or` fallback, not a "
        "read default, supplies `/workspace` when it is unset.",
    ),
    "OUTIS_WORKSPACE_DEFAULT": (
        "Container and workspace mounts", USER,
        "Default workspace path the admin-only workspace route reports. Empty means "
        "no default is configured.",
    ),

    "OUTIS_IMAP_TIMEOUT_SECONDS": (
        "Email", USER,
        "IMAP socket timeout in seconds, clamped to 5-300. A non-numeric value falls "
        "back to 30 rather than failing.",
    ),
    "OUTIS_MAIL_CA_FILE": (
        "Email", USER,
        "PEM file with an extra CA or self-signed certificate to trust for IMAP and "
        "SMTP. Mail servers must otherwise present a publicly trusted certificate "
        "for the host name in the account settings.",
    ),
    "OUTIS_DOCUMENT_OWNER": (
        "Email", USER,
        "Owner stamped on documents the email MCP server creates. Stdio MCP tools "
        "get no authenticated user, so without this a draft is invisible.",
    ),
    "OUTIS_EMAIL_AUTHSERV_ID": (
        "Email", USER,
        "Security-relevant. When set, an RFC 8058 one-click unsubscribe trusts only an "
        "Authentication-Results header from this authserv-id (your mail server's name); "
        "unset trusts the topmost one.",
    ),
    "OUTIS_EMAIL_FIXTURE": (
        "Email", INTERNAL,
        "Exactly `1`, plus a fixture file on disk, makes the email MCP server serve "
        "fixtures instead of a real mailbox.",
    ),

    "OUTIS_SINGLE_USER": (
        "Calendar, notes and single-user mode", USER,
        "Security-relevant. On by default. Set to 0 on a real multi-user install so "
        "unauthenticated calendar writes are rejected rather than absorbed.",
    ),
    "OUTIS_FALLBACK_OWNER": (
        "Calendar, notes and single-user mode", USER,
        "Owner address that single-user mode attributes an unauthenticated request "
        "to. Only reachable while single-user mode is on.",
    ),
    "OUTIS_ALLOW_PRIVATE_CALDAV": (
        "Calendar, notes and single-user mode", USER,
        "Security-relevant. Truthy lets CalDAV sync reach private and link-local "
        "addresses. Off by default; this is an SSRF guard.",
    ),

    "OUTIS_CHAT_UPLOAD_MAX_BYTES": (
        "Upload and media limits", USER, "Maximum bytes accepted for a chat attachment.",
    ),
    "OUTIS_GALLERY_UPLOAD_MAX_BYTES": (
        "Upload and media limits", USER, "Maximum bytes accepted for a gallery upload.",
    ),
    "OUTIS_GALLERY_TRANSFORM_UPLOAD_MAX_BYTES": (
        "Upload and media limits", USER,
        "Maximum bytes accepted for an image handed to a gallery transform.",
    ),
    "OUTIS_EDITOR_DRAFT_MAX_BYTES": (
        "Upload and media limits", USER, "Maximum bytes accepted for a saved editor draft.",
    ),
    "OUTIS_MEMORY_IMPORT_MAX_BYTES": (
        "Upload and media limits", USER, "Maximum bytes accepted for a memory import file.",
    ),
    "OUTIS_PERSONAL_UPLOAD_MAX_BYTES": (
        "Upload and media limits", USER,
        "Maximum bytes accepted for a writing-style sample upload.",
    ),
    "OUTIS_EMAIL_COMPOSE_UPLOAD_MAX_BYTES": (
        "Upload and media limits", USER,
        "Maximum bytes accepted for an attachment added while composing mail.",
    ),
    "OUTIS_STT_MAX_AUDIO_BYTES": (
        "Upload and media limits", USER,
        "Maximum bytes accepted for an audio file submitted for transcription.",
    ),
    "OUTIS_ICS_MAX_BYTES": (
        "Upload and media limits", USER, "Maximum bytes accepted for an imported ICS file.",
    ),


    "OUTIS_INTERNAL_TOKEN": (
        "Auth and internal API", USER,
        "Security-relevant. Token that lets the in-app tool layer reach admin-gated "
        "routes over loopback. Unset generates a fresh per-process token, which is "
        "what you want unless something outside the process needs the same value.",
    ),

    "OUTIS_SKIP_RUN_HINT": (
        "Testing, capture and development tooling", INTERNAL,
        "Any non-empty value suppresses the `start the server with` hint at the end "
        "of setup. `outis dev` sets it because it starts the server itself.",
    ),
    "OUTIS_TEST_STATIC_ORIGIN": (
        "Testing, capture and development tooling", INTERNAL,
        "Origin an already-running static server is serving the repository from, so "
        "snapshot tooling reuses it instead of starting its own.",
    ),
    "OUTIS_TEST_STATIC_PORT": (
        "Testing, capture and development tooling", INTERNAL,
        "Fixed port for the test suite's static server. Unset takes an ephemeral "
        "port, which is what keeps parallel runs from colliding.",
    ),
    "OUTIS_TEST_NETWORK": (
        "Testing, capture and development tooling", INTERNAL,
        "Set to 1 to let the test suite resolve non-local host names. Unset, "
        "tests/helpers/offline_network.py fails those lookups at once, as on an "
        "offline machine.",
    ),
    "OUTIS_UPDATE_GOLDEN": (
        "Testing, capture and development tooling", INTERNAL,
        "Set to 1 to re-record the golden files of the refactor guard tests "
        "(agent turn stream, LLM stream parsing, document pane snapshot) instead "
        "of comparing against them. Run with -n 0 and review the diff.",
    ),
    "OUTIS_SFT_TRACE_CAPTURE": (
        "Testing, capture and development tooling", INTERNAL,
        "On by default, but only for owners whose name starts with `sft_`. Set 0, "
        "false, no or off to stop writing training traces.",
    ),
    "OUTIS_SFT_TRACE_DIR": (
        "Testing, capture and development tooling", INTERNAL,
        "Directory the SFT trace JSONL files are written to. Defaults to "
        "`sft_traces` under the data directory.",
    ),
    "OUTIS_SFT_FORCE_UTC_TIMEZONE": (
        "Testing, capture and development tooling", INTERNAL,
        "Truthy forces `sft_` accounts to UTC for deterministic batch generation. "
        "Interactive accounts still follow the browser timezone.",
    ),
    "OUTIS_SFT_DISABLE_WORKSPACE_TOOLS": (
        "Testing, capture and development tooling", INTERNAL,
        "On by default. Keeps synthetic personal-assistant fixtures out of workspace "
        "mode; set 0, false, no or off to let them through.",
    ),
    "OUTIS_RUNTIME_REVISION": (
        "Testing, capture and development tooling", INTERNAL,
        "Revision string stamped into each captured SFT trace record, so a trace can "
        "be tied back to the build that produced it.",
    ),

    "OUTIS_BUILD_VERSION": (
        "Build and release metadata", INTERNAL,
        "Overrides the build-version string the API and UI report, without touching "
        "the public application version.",
    ),
    "OUTIS_SOURCE_COMMIT": (
        "Build and release metadata", INTERNAL,
        "Overrides the source commit reported for runtime provenance, for builds "
        "that ship without a git directory.",
    ),

    '<NAME>_MODEL_TOKEN': (
        'Model routing and providers', USER,
        'Same as `MODEL_HOST_<NAME>`, the suffix form of a model host token variable.',
    ),
    'ALLOWED_ORIGINS': (
        'Server, network and storage', USER,
        'Comma-separated CORS origins the API accepts.',
    ),
    'APP_BIND': (
        'Server, network and storage', USER,
        'Address the server binds to; 0.0.0.0 to listen on every interface.',
    ),
    'APP_PORT': (
        'Server, network and storage', USER,
        'Port the server listens on; also used to build loopback URLs and companion pairing links.',
    ),
    'ARCHIVE_FOLDER': (
        'Email', INTERNAL,
        'IMAP archive folder name for the built-in email MCP server when it runs on env credentials.',
    ),
    'AUTH_ENABLED': (
        'Server, network and storage', USER,
        'Security-relevant. `false` turns off login and treats every request as the single owner; for a private single-user machine only.',
    ),
    'BRAVE_API_KEY': (
        'Search', USER,
        'Brave Search API key when none is saved in Settings > Search.',
    ),
    'CI': (
        'Testing, capture and development tooling', INTERNAL,
        'Set by CI runners; `pytest -n auto` then uses every core instead of a third.',
    ),
    'CHROMADB_CONNECT_TIMEOUT': (
        'Embeddings and vector store', USER,
        'Seconds to wait when connecting to ChromaDB before vector features fall back.',
    ),
    'CHROMADB_HOST': (
        'Embeddings and vector store', USER,
        'ChromaDB host for memory, RAG and the tool index.',
    ),
    'CHROMADB_PORT': (
        'Embeddings and vector store', USER,
        'ChromaDB port; tests set it to a closed port so they never touch a real store.',
    ),
    'CLEANUP_ENABLED': (
        'Deployment and first run', USER,
        '`False` turns off the periodic cleanup of old temporary files.',
    ),
    'CLEANUP_INTERVAL_HOURS': (
        'Deployment and first run', USER,
        'Hours between cleanup runs.',
    ),
    'COMPANION_BASE_URL': (
        'Server, network and storage', USER,
        "Base URL the companion app pairs against when it differs from the server's own address.",
    ),
    'DATABASE_URL': (
        'Server, network and storage', USER,
        'SQLAlchemy database URL; default SQLite under the data directory.',
    ),
    'DATA_DIR': (
        'Testing, capture and development tooling', INTERNAL,
        'Data directory for eval scripts and a few email tests; the app itself reads OUTIS_DATA_DIR.',
    ),
    'DEMO_ALLOW_WIPE': (
        'Testing, capture and development tooling', INTERNAL,
        '`1` lets the demo email seeder wipe a mailbox that does not look like a demo target.',
    ),
    'DEMO_IMAP_HOST': (
        'Testing, capture and development tooling', INTERNAL,
        'IMAP host for the demo email seeder.',
    ),
    'DEMO_IMAP_PASSWORD': (
        'Testing, capture and development tooling', INTERNAL,
        'IMAP password for the demo email seeder.',
    ),
    'DEMO_IMAP_PORT': (
        'Testing, capture and development tooling', INTERNAL,
        'IMAP port for the demo email seeder.',
    ),
    'DEMO_IMAP_USER': (
        'Testing, capture and development tooling', INTERNAL,
        'IMAP user for the demo email seeder.',
    ),
    'EMAIL_ALLOW_PRIVATE_IPS': (
        'Outbound address guards', USER,
        '`true` lets mail servers on private addresses through the email address guard.',
    ),
    'EMAIL_BLOCK_PRIVATE_IPS': (
        'Outbound address guards', USER,
        '`true` refuses mail servers on private addresses.',
    ),
    'EMAIL_CACHE_DB': (
        'Email', INTERNAL,
        'Cache database path for the email MCP server; the app passes it in.',
    ),
    'EMAIL_LIST_CACHE_TTL_SECONDS': (
        'Email', INTERNAL,
        'Seconds the email MCP server caches a folder listing.',
    ),
    'EMAIL_SOCKET_TIMEOUT': (
        'Email', INTERNAL,
        'Socket timeout in seconds for the email MCP server.',
    ),
    'EMBEDDING_API_KEY': (
        'Embeddings and vector store', USER,
        'API key for `EMBEDDING_URL`; never sent to a different endpoint saved on Settings > Hosts.',
    ),
    'EMBEDDING_BATCH_SIZE': (
        'Embeddings and vector store', USER,
        'Texts per embedding request.',
    ),
    'EMBEDDING_BLOCK_PRIVATE_IPS': (
        'Outbound address guards', USER,
        '`true` refuses embedding endpoints on private addresses.',
    ),
    'EMBEDDING_MAX_CHARS': (
        'Embeddings and vector store', USER,
        'Characters per chunk sent to the embedding model (at least 200).',
    ),
    'EMBEDDING_MODEL': (
        'Embeddings and vector store', USER,
        'Embedding model when none is chosen on Settings > Hosts.',
    ),
    'EMBEDDING_URL': (
        'Embeddings and vector store', USER,
        'Embedding endpoint URL when none is chosen on Settings > Hosts; unset uses the built-in FastEmbed model.',
    ),
    'FASTEMBED_CACHE_PATH': (
        'Embeddings and vector store', USER,
        'Where FastEmbed keeps its downloaded model; default under the data directory.',
    ),
    'FASTEMBED_MODEL': (
        'Embeddings and vector store', USER,
        'Built-in FastEmbed model used when no embedding endpoint is set; unset uses BAAI/bge-small-en-v1.5. A change re-embeds every stored vector on next start.',
    ),
    'FASTEMBED_THREADS': (
        'Embeddings and vector store', USER,
        'CPU threads FastEmbed may use; empty lets it decide.',
    ),
    'GOOGLE_API_KEY': (
        'Search', USER,
        'Google Programmable Search API key when none is saved in Settings > Search.',
    ),
    'GOOGLE_OAUTH_CLIENT_ID': (
        'Email', USER,
        'Google OAuth client id for connecting Gmail accounts.',
    ),
    'GOOGLE_OAUTH_CLIENT_SECRET': (
        'Email', USER,
        'Google OAuth client secret for connecting Gmail accounts.',
    ),
    'GOOGLE_OAUTH_REDIRECT_URI': (
        'Email', USER,
        'Explicit Google OAuth redirect URI when the derived one is wrong behind a proxy.',
    ),
    'GOOGLE_PSE_CX': (
        'Search', USER,
        'Google Programmable Search engine id when none is saved in Settings > Search.',
    ),
    'HF_HUB_DISABLE_SYMLINKS': (
        'Process and platform environment', INTERNAL,
        'Set to 1 by the app so Hugging Face downloads work on file systems without symlinks.',
    ),
    'HF_HUB_DISABLE_SYMLINKS_WARNING': (
        'Process and platform environment', INTERNAL,
        'Set to 1 by the app to silence the matching Hugging Face warning.',
    ),
    'HF_TOKEN': (
        'Testing, capture and development tooling', INTERNAL,
        'Hugging Face token for the diffusion server script.',
    ),
    'HUGGING_FACE_HUB_TOKEN': (
        'Testing, capture and development tooling', INTERNAL,
        'Older Hugging Face token name for the diffusion server script.',
    ),
    'IMAGE_BLOCK_PRIVATE_IPS': (
        'Outbound address guards', USER,
        '`true` refuses image-generation endpoints on private addresses.',
    ),
    'INTEGRATION_API_BLOCK_PRIVATE_IPS': (
        'Outbound address guards', USER,
        '`true` refuses integration API calls to private addresses.',
    ),
    'LLM_CA_BUNDLE': (
        'Model routing and providers', USER,
        'Extra CA bundle trusted for model endpoints only (self-signed LAN servers).',
    ),
    'LLM_CONNECT_TIMEOUT': (
        'Model routing and providers', USER,
        'Seconds to wait when connecting to a model endpoint.',
    ),
    'LLM_HOST': (
        'Model routing and providers', USER,
        'Host scanned first for local model servers, and the default embedding host.',
    ),
    'LLM_HOSTS': (
        'Model routing and providers', USER,
        'Comma-separated extra hosts scanned for model servers.',
    ),
    'LM_STUDIO_URL': (
        'Model routing and providers', USER,
        'LM Studio address added to model discovery.',
    ),
    'LOCALHOST_BYPASS': (
        'Server, network and storage', USER,
        'Security-relevant. `true` lets requests from 127.0.0.1 skip login; keep `false` behind a reverse proxy.',
    ),
    'LOG_LEVEL': (
        'Testing, capture and development tooling', INTERNAL,
        'Log level for the command-line scripts under scripts/.',
    ),
    'MODEL_HOST_<NAME>': (
        'Model routing and providers', USER,
        "Token variable for a model host, named in Settings > Hosts (`api_key_env`, also embeddings); only names starting with `MODEL_HOST_` or ending in `_MODEL_TOKEN` are read, so a host field cannot point at the app's other secrets.",
    ),
    'OAUTH_REDIRECT_BASE_URL': (
        'Server, network and storage', USER,
        'Base URL for OAuth redirects (MCP servers, Gmail) when the server is reached through a proxy; read only while Settings > Users & server > Public URL is empty.',
    ),
    'OUTIS_EMAIL_OWNER': (
        'Email', USER,
        'Fallback owner binding for the built-in email MCP server; OUTIS_MCP_EMAIL_OWNER wins.',
    ),
    'OUTIS_MCP_EMAIL_OWNER': (
        'Email', USER,
        'Owner binding for the built-in email MCP server; missing ownership fails closed.',
    ),
    'OUTIS_MCP_WIKI_OWNER': (
        'Approvals, sandbox shell and MCP', USER,
        'Outis user whose wiki the wiki MCP server (python -m src.vault.mcp_server) uses; needed when there are several wikis, else refused.',
    ),
    'ODY_EVAL_OWNER': (
        'Testing, capture and development tooling', INTERNAL,
        'Owner name the tool-use eval scripts run as.',
    ),
    'ODY_TOOLS_FD': (
        'Process and platform environment', INTERNAL,
        'File descriptor of the script tool bridge, passed by the app to agent scripts and read once by the client.',
    ),
    'OLLAMA_BASE_URL': (
        'Model routing and providers', USER,
        'Ollama address added to model discovery.',
    ),
    'OLLAMA_URL': (
        'Model routing and providers', USER,
        'Older name for the Ollama address, also added to model discovery.',
    ),
    'OPENAI_API_KEY': (
        'Model routing and providers', USER,
        'OpenAI API key used when an OpenAI endpoint has no key saved.',
    ),
    'PATH': (
        'Process and platform environment', INTERNAL,
        'Executable search path handed to tool subprocesses.',
    ),
    'PYTEST_XDIST_AUTO_NUM_WORKERS': (
        'Testing, capture and development tooling', INTERNAL,
        'Worker count for `pytest -n auto`; unset = a third of the cores (all of them under CI).',
    ),
    'PYTEST_XDIST_WORKER': (
        'Testing, capture and development tooling', INTERNAL,
        'xdist worker id; test helpers give each worker its own data directory.',
    ),
    'PLAYWRIGHT_BROWSERS_PATH': (
        'Web explorer service', INTERNAL,
        'Where Playwright finds its Chromium; the WebExplorer image sets /ms-playwright.',
    ),
    'PYTHONPATH': (
        'Process and platform environment', INTERNAL,
        'Extended for the built-in MCP server subprocesses so they can import the app.',
    ),
    'REMINDER_WEBHOOK_BLOCK_PRIVATE_IPS': (
        'Outbound address guards', USER,
        '`true` refuses notification webhooks on private addresses.',
    ),
    'REQUESTS_CA_BUNDLE': (
        'Process and platform environment', INTERNAL,
        'CA bundle for CalDAV requests when SSL_CERT_FILE is unset.',
    ),
    'REQUEST_HARD_TIMEOUT': (
        'Server, network and storage', USER,
        'Seconds after which a non-streaming request is cut off with a 504.',
    ),
    'RESPONSE_COMPRESSION_ENABLED': (
        'Server, network and storage', USER,
        'Set to 0, false, no or off to turn off gzip compression of responses.',
    ),
    'SEARXNG_GENERAL_ENGINES': (
        'Search', USER,
        'Engines SearXNG is asked to use for general web search.',
    ),
    'SEARXNG_INSTANCE': (
        'Search', USER,
        'SearXNG URL used when the `search_url` setting is empty.',
    ),
    'SECURE_COOKIES': (
        'Server, network and storage', USER,
        '`true` or `false` forces the Secure flag on session cookies; empty decides from the request scheme.',
    ),
    'SERPER_API_KEY': (
        'Search', USER,
        'Serper API key when none is saved in Settings > Search.',
    ),
    'SSL_CERT_FILE': (
        'Process and platform environment', INTERNAL,
        'CA bundle for CalDAV requests.',
    ),
    'TAVILY_API_KEY': (
        'Search', USER,
        'Tavily API key when none is saved in Settings > Search.',
    ),
    'TMPDIR': (
        'Process and platform environment', INTERNAL,
        'Temporary directory for tool and MCP subprocesses.',
    ),
    'TRASH_FOLDER': (
        'Email', INTERNAL,
        'IMAP trash folder name for the email MCP server when it runs on env credentials.',
    ),
    'TZ': (
        'Testing, capture and development tooling', INTERNAL,
        'Timezone; a timestamp skill test clears it.',
    ),
    'WEBEXPLORER_ARCHIVE': (
        'Web explorer service', USER,
        'Set to false to stop the page reader falling back to web.archive.org copies.',
    ),
    'WEBEXPLORER_CACHE': (
        'Web explorer service', USER,
        "Set to false to turn off the page reader's disk cache.",
    ),
    'WEBEXPLORER_CACHE_DIR': (
        'Web explorer service', USER,
        'Cache directory of the page reader container.',
    ),
    'WEBEXPLORER_CACHE_MAX_MB': (
        'Web explorer service', USER,
        'Size cap of the page reader cache in MB.',
    ),
    'WEBEXPLORER_DENYLIST': (
        'Web explorer service', USER,
        'File of host names the page reader refuses.',
    ),
    'WEBEXPLORER_IMPERSONATE': (
        'Web explorer service', USER,
        "Browser fingerprint the page reader's HTTP client imitates (`auto` picks one).",
    ),
    'WEBEXPLORER_LOG_LEVEL': (
        'Web explorer service', USER,
        'Log level of the page reader container.',
    ),
    'WEBEXPLORER_MAX_CONCURRENCY': (
        'Web explorer service', USER,
        'Pages the page reader fetches at once.',
    ),
    'WEBEXPLORER_EXTRACT_MEMORY_MB': (
        'Web explorer service', USER,
        'Estimated MB of page and PDF extraction the page reader runs at once; bigger pages wait their turn (default fits a 768 MB container).',
    ),
    'WEBEXPLORER_WORKERS': (
        'Web explorer service', USER,
        'Idle pre-imported extraction worker processes the page reader keeps for PDFs and big pages (default 1; each ~100 MB, gone after 2 idle minutes; 0 = a fresh process per job).',
    ),
    'WEBEXPLORER_EXTRACT_QUEUE_SECONDS': (
        'Web explorer service', USER,
        'Seconds a big page waits for extraction memory before the read fails as busy.',
    ),
    'WEBEXPLORER_PAGE_TTL': (
        'Web explorer service', USER,
        'Seconds a cached page stays fresh.',
    ),
    'WEBEXPLORER_PDF': (
        'Web explorer service', USER,
        'Set to false to stop the page reader extracting PDFs.',
    ),
    'WEBEXPLORER_PDF_MAX_BYTES': (
        'Web explorer service', USER,
        'Largest PDF the page reader downloads.',
    ),
    'WEBEXPLORER_PDF_MAX_PAGES': (
        'Web explorer service', USER,
        'Pages read from one PDF.',
    ),
    'WEBEXPLORER_PDF_TIMEOUT': (
        'Web explorer service', USER,
        'Seconds allowed for one PDF extraction.',
    ),
    'WEBEXPLORER_RENDER': (
        'Web explorer service', USER,
        'Set to false to stop the page reader rendering JavaScript pages in headless Chromium.',
    ),
    'WEBEXPLORER_FRAMES': (
        'Web explorer service', USER,
        'Draw video animation frames from the Gallery SVG in headless Chromium (`/v1/frames`); `0` = off, the app falls back to its own engine with a job note (default on).',
    ),
    'WEBEXPLORER_FRAMES_WORKERS': (
        'Web explorer service', USER,
        'Chromium browsers (one page each) drawing one frame capture side by side; set to the CPUs the container gets, ~0.75 GB each at 1080p (default 2).',
    ),
    'WEBEXPLORER_FRAMES_CONCURRENCY': (
        'Web explorer service', USER,
        'Frame captures run at once (default 1).',
    ),
    'WEBEXPLORER_FRAMES_QUEUE_SECONDS': (
        'Web explorer service', USER,
        'Seconds a frame capture waits for a free slot before answering busy (default 30).',
    ),
    'WEBEXPLORER_FRAMES_IDLE_SECONDS': (
        'Web explorer service', USER,
        'Seconds the warm frame browsers stay after the last capture before they close (default 120).',
    ),
    'WEBEXPLORER_FRAMES_SVG_MAX_BYTES': (
        'Web explorer service', USER,
        'Largest SVG a frame capture accepts (default 64000000).',
    ),
    'WEBEXPLORER_FRAMES_MAX_SECONDS': (
        'Web explorer service', USER,
        'Longest one frame capture may run (default 1800).',
    ),
    'WEBEXPLORER_RENDER_CONCURRENCY': (
        'Web explorer service', USER,
        'JavaScript renders the page reader runs at once (default 1).',
    ),
    'WEBEXPLORER_RENDER_MAX_BYTES': (
        'Web explorer service', USER,
        "Bytes one render may download in total across the page's requests.",
    ),
    'WEBEXPLORER_RENDER_MAX_REQUESTS': (
        'Web explorer service', USER,
        'Requests one rendered page may make.',
    ),
    'WEBEXPLORER_RENDER_MEMORY_MB': (
        'Web explorer service', USER,
        "Memory cap of one render's browser process tree; over it the render is killed.",
    ),
    'WEBEXPLORER_RENDER_QUEUE_SECONDS': (
        'Web explorer service', USER,
        'Seconds a read waits for a free renderer before it keeps the static text.',
    ),
    'WEBEXPLORER_RENDER_SANDBOX': (
        'Web explorer service', USER,
        "Set to true to run Chromium's own sandbox (needs user namespaces the hardened container does not grant).",
    ),
    'WEBEXPLORER_RENDER_TIMEOUT': (
        'Web explorer service', USER,
        'Seconds one render (load plus steps) may take before it is killed.',
    ),
    'WEBEXPLORER_TOKEN': (
        'Web explorer service', USER,
        'Shared bearer token between the app and the page reader container; both sides must match.',
    ),
    'WEBEXPLORER_URL': (
        'Web explorer service', USER,
        'URL of the page reader container; empty = the page reader is not deployed.',
    ),
    'WEBEXPLORER_USER_AGENT': (
        'Web explorer service', USER,
        "User agent the page reader sends; empty uses the impersonated browser's.",
    ),
    'WEBEXPLORER_USE_SYSTEM_PROXY': (
        'Web explorer service', USER,
        "`true` lets the page reader use the container's HTTP proxy settings.",
    ),
    'WEB_FETCH_USER_AGENT': (
        'Search', USER,
        "User agent for the app's own page fetches.",
    ),
    'XDG_CACHE_HOME': (
        'Process and platform environment', INTERNAL,
        "Cache root; the page reader's default cache lives under it.",
    ),
    'YDC_API_KEY': (
        'Search', USER,
        'You.com API key when none is saved in Settings > Search. Without one, the free search is used.',
    ),
    'YOUTUBE_API_KEY': (
        'Search', USER,
        'YouTube Data API key for video search; without it the tool falls back to scraping.',
    ),
}


GENERATED_WARNING = "Generated by scripts/dev/generate_env_reference.py. Do not edit."

INTRO = """Most settings are in the app. These variables are for the deployment, and most installs
need only a few of them.

For switches, `1`, `true`, `yes` and `on` mean on; `0`, `false`, `no` and `off` mean off.
The `Default` column shows the value from the code."""

def check_notes(variables: dict[str, Variable]) -> list[str]:
    """Problems that make page wrong; empty = notes sound."""
    problems = []
    for name in variables:
        if name not in VARIABLE_NOTES:
            location = variables[name].primary.location
            problems.append(
                f"{name} is read at {location} but has no entry in VARIABLE_NOTES "
                f"in scripts/dev/generate_env_reference.py - add one, with the area, "
                f"whether an operator would ever set it, and one sentence on what "
                f"it does"
            )
    for name, (area, audience, summary) in VARIABLE_NOTES.items():
        if name not in variables:
            problems.append(
                f"{name} has a VARIABLE_NOTES entry but is no longer read anywhere "
                f"- remove the entry"
            )
        if area not in AREA_ORDER:
            problems.append(f"{name} has area {area!r}, which is not in AREA_ORDER")
        if audience not in (USER, INTERNAL):
            problems.append(f"{name} has audience {audience!r}")
        if not summary.endswith("."):
            problems.append(f"{name} summary should end with a full stop")
    return problems


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def _read_cell(variable: Variable) -> str:
    """File a var is read in, plus count of other files. No line numbers (churn)."""
    primary = variable.primary.path
    extra = len({read.path for read in variable.reads} - {primary})
    return f"`{primary}`" if extra <= 0 else f"`{primary}` (+{extra} more)"


def _default_cell(variable: Variable) -> str:
    default = variable.primary.default
    return "*unset*" if default is None else f"`{_cell(default)}`"


def _table(rows: list[Variable]) -> list[str]:
    lines = ["| Variable | Default | Read in | What it does |", "|---|---|---|---|"]
    for variable in rows:
        summary = VARIABLE_NOTES[variable.name][2]
        lines.append(
            f"| `{variable.name}` | {_default_cell(variable)} | "
            f"{_read_cell(variable)} | {_cell(summary)} |"
        )
    return lines


def _sections(variables: dict[str, Variable], audience: str) -> list[str]:
    by_area: dict[str, list[Variable]] = defaultdict(list)
    for variable in variables.values():
        area, own_audience, _ = VARIABLE_NOTES[variable.name]
        if own_audience == audience:
            by_area[area].append(variable)
    lines = []
    for area in AREA_ORDER:
        rows = by_area.get(area)
        if not rows:
            continue
        lines += ["", f"### {area}", ""]
        lines += _table(sorted(rows, key=lambda item: item.name))
    return lines


def render(variables: dict[str, Variable]) -> str:
    lines = [
        "# Environment variables",
        "",
        f"<!-- {GENERATED_WARNING} -->",
        "",
        INTRO,
        "",
        "## Variables you can set",
        "",
        "Names with `<NAME>` are patterns. You choose the full name in Settings.",
    ]
    lines += _sections(variables, USER)
    lines += ["", "## Internal and development-only variables", "",
              "Don't set these on a normal install."]
    lines += _sections(variables, INTERNAL)
    lines.append("")
    return "\n".join(lines)


def build(repo_root: Path = REPO_ROOT) -> tuple[str, dict[str, Variable], list[str]]:
    """Page text, its inventory, and notes problems."""
    variables = collect(repo_root)
    problems = check_notes(variables)
    if problems:
        # Undocumented var would KeyError and bury guidance.
        return "", variables, problems
    return render(variables), variables, problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="exit non-zero if the committed page is stale")
    parser.add_argument("--stdout", action="store_true",
                        help="print the page instead of writing it")
    parser.add_argument("--list", action="store_true",
                        help="print one variable name per line and nothing else")
    args = parser.parse_args(argv)

    page, variables, problems = build()

    if args.list:
        for name in variables:
            print(name)
        return 0

    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    if problems:
        return 1

    if args.stdout:
        print(page, end="")
        return 0

    try:
        relative = OUTPUT_PATH.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        relative = str(OUTPUT_PATH)
    current = OUTPUT_PATH.read_text(encoding="utf-8") if OUTPUT_PATH.exists() else None
    if args.check:
        if current == page:
            print(f"{relative} is up to date ({len(variables)} variables)")
            return 0
        print(f"error: {relative} is stale; run "
              f"python3 scripts/dev/generate_env_reference.py", file=sys.stderr)
        return 1

    if current == page:
        print(f"{relative} unchanged ({len(variables)} variables)")
        return 0
    OUTPUT_PATH.write_text(page, encoding="utf-8")
    print(f"wrote {relative} ({len(variables)} variables)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
