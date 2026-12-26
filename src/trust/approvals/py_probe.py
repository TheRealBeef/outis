"""read-only Python probe check (AST, allowlist), for ``python -c`` and short python tool code.

A probe passes only when every call is on an allowlist (builtins, module functions, data methods), every
import is a known module, ``open`` reads only, and no name, attribute or alias can reach anything else.
Unknown shape = not a probe (reviewed as before). Imports run the module's top-level code, so only stdlib
(minus process / network / native modules) and the sandbox image's own packages import.
"""
from __future__ import annotations

import ast
import sys
from typing import Dict, Optional

from src.constants import PY_PROBE_MAX_CHARS, PY_PROBE_PACKAGES

# importing these is refused outright (process, network, native code, code loading)
_IMPORT_DENY = frozenset({
    "subprocess", "socket", "ssl", "http", "urllib", "urllib3", "requests", "httpx", "aiohttp", "ftplib",
    "smtplib", "poplib", "imaplib", "nntplib", "telnetlib", "xmlrpc", "webbrowser", "socketserver", "selectors",
    "select", "asyncio", "ctypes", "cffi", "multiprocessing", "threading", "_thread", "concurrent", "pty", "tty",
    "termios", "fcntl", "signal", "mmap", "resource", "builtins", "__main__", "code", "codeop", "runpy", "pdb",
    "bdb", "trace", "pickle", "pickletools", "marshal", "shelve", "dbm", "sqlite3", "zipimport", "site",
    "sysconfig", "ensurepip", "venv", "distutils", "setuptools", "pip", "tempfile", "atexit", "gc", "faulthandler",
    "tracemalloc", "readline", "rlcompleter", "pydoc", "idlelib", "tkinter", "turtle", "turtledemo", "msvcrt",
    "winreg", "_winapi", "posix", "nt", "_posixsubprocess", "email", "mailbox", "smtpd", "wsgiref", "uuid",
})

_BUILTIN_CALLS = frozenset({
    "print", "len", "sorted", "dict", "list", "set", "tuple", "frozenset", "str", "repr", "int", "float", "bool",
    "bytes", "min", "max", "sum", "any", "all", "enumerate", "zip", "range", "reversed", "isinstance",
    "issubclass", "type", "hasattr", "callable", "round", "abs", "format", "hex", "oct", "bin", "chr", "ord",
    "divmod", "pow", "id", "dir", "open", "ascii", "slice",
})
_BUILTIN_VALUES = _BUILTIN_CALLS | frozenset({
    "Exception", "ValueError", "KeyError", "TypeError", "ImportError", "ModuleNotFoundError", "AttributeError",
    "OSError", "FileNotFoundError", "IndexError", "StopIteration", "NotImplemented", "Ellipsis",
})
_KEY_CALLS = frozenset({"sorted", "min", "max"})

_MODULE_CALLS = frozenset({
    "importlib.util.find_spec", "importlib.metadata.version", "importlib.metadata.metadata",
    "importlib.metadata.requires",
    "inspect.signature", "inspect.getsource", "inspect.getsourcelines", "inspect.getdoc", "inspect.getfile",
    "inspect.getsourcefile", "inspect.getfullargspec", "inspect.cleandoc", "inspect.isclass", "inspect.isfunction",
    "inspect.ismodule", "inspect.ismethod", "inspect.isbuiltin", "inspect.isroutine",
    "json.load", "json.loads", "json.dumps",
    "pathlib.Path", "pathlib.PurePath", "pathlib.PurePosixPath", "pathlib.Path.cwd", "pathlib.Path.home",
    "os.listdir", "os.getcwd", "os.stat", "os.lstat", "os.scandir", "os.walk",
    "os.path.exists", "os.path.isfile", "os.path.isdir", "os.path.islink", "os.path.getsize",
    "os.path.getmtime", "os.path.join", "os.path.basename", "os.path.dirname", "os.path.abspath",
    "os.path.realpath", "os.path.splitext", "os.path.split", "os.path.relpath", "os.path.normpath",
    "sys.getsizeof",
    "platform.python_version", "platform.platform", "platform.machine", "platform.system", "platform.release",
    "shutil.which", "shutil.disk_usage", "glob.glob", "pkgutil.iter_modules",
    "re.compile", "re.search", "re.match", "re.fullmatch", "re.findall", "re.finditer", "re.split", "re.escape",
    "re.sub", "re.subn",
    "collections.Counter", "collections.OrderedDict", "pprint.pprint", "pprint.pformat",
    "textwrap.dedent", "textwrap.shorten", "textwrap.fill", "textwrap.indent",
    "csv.reader", "csv.DictReader", "tomllib.load", "tomllib.loads",
    "xml.etree.ElementTree.parse", "xml.etree.ElementTree.fromstring",
})
_MODULE_CALL_PREFIXES = ("math.", "statistics.")
# module attributes never read (environment, loaded modules, frames)
_MODULE_READ_DENY = ("os.environ", "os.environb", "os.getenv", "sys.modules", "sys._getframe", "sys.settrace",
                     "sys.setprofile", "inspect.currentframe", "inspect.stack", "inspect.getmembers",
                     "inspect.getmodule")
_METHODS = frozenset({
    "get", "keys", "values", "items", "copy", "index", "count", "startswith", "endswith", "join", "split",
    "rsplit", "splitlines", "strip", "lstrip", "rstrip", "lower", "upper", "title", "capitalize", "casefold",
    "replace", "find", "rfind", "partition", "rpartition", "format", "zfill", "ljust", "rjust", "center",
    "isdigit", "isalpha", "isalnum", "isspace", "isupper", "islower", "isidentifier", "encode", "decode",
    "read", "readline", "readlines", "read_text", "read_bytes", "exists", "is_file", "is_dir", "is_symlink",
    "iterdir", "glob", "rglob", "stat", "resolve", "absolute", "relative_to", "with_suffix", "with_name",
    "joinpath", "group", "groups", "groupdict", "span", "start", "end", "bit_length", "most_common",
    "append", "extend", "add", "sort",
    "pop", "popitem", "setdefault", "insert", "remove", "discard", "update", "clear", "reverse", "union",
    "intersection", "difference", "symmetric_difference", "issubset", "issuperset", "isdecimal", "isnumeric",
    "translate", "removeprefix", "removesuffix", "sub", "subn", "expandtabs", "swapcase", "hex", "fromkeys",
    "getroot", "iter", "findall", "iterfind", "itertext", "findtext",
})
_DUNDER_READS = frozenset({"__file__", "__name__", "__doc__", "__version__", "__all__", "__path__",
                           "__qualname__", "__module__"})
_OPEN_MODE_CHARS = frozenset("rbt")
_OPEN_KWARGS = frozenset({"mode", "encoding", "errors", "newline", "buffering"})
_FIND_SPEC = "importlib.util.find_spec"
# keyword arguments that hand a function a callable (or evaluate text): never on module calls
_CALLABLE_KWARGS = frozenset({"default", "cls", "object_hook", "object_pairs_hook", "parse_float", "parse_int",
                              "parse_constant", "onerror", "onexc", "predicate", "key", "opener", "eval_str",
                              "globals", "locals", "factory", "dialect"})
_MAX_POSITIONAL = {"os.walk": 2, "textwrap.indent": 2}
_PRINT_FILES = frozenset({"sys.stdout", "sys.stderr"})


def _module_allowed(name: str) -> bool:
    top = name.split(".", 1)[0]
    if not top or top in _IMPORT_DENY:
        return False
    return top in sys.stdlib_module_names or top in PY_PROBE_PACKAGES


class _Refused(Exception):
    pass


class _Checker:
    """Walks one module; raises _Refused on anything outside the probe shape."""

    def __init__(self) -> None:
        self.imports: Dict[str, str] = {}
        self.locals: set = set()
        self.module_lists: Dict[str, tuple] = {}
        self.functions: set = set()

    def bind(self, name: str, module: Optional[str] = None) -> None:
        if name in _BUILTIN_VALUES or name.startswith("__") or name in self.imports or name in self.functions:
            raise _Refused(f"rebinds {name}")
        self.module_lists.pop(name, None)
        if module is None:
            self.locals.add(name)
        else:
            if name in self.locals:
                raise _Refused(f"rebinds {name}")
            self.imports[name] = module

    def bind_target(self, node: ast.AST, source: Optional[ast.AST] = None) -> None:
        if isinstance(node, ast.Name):
            self.bind(node.id)
            if source is not None and isinstance(source, (ast.List, ast.Tuple)) and source.elts and all(
                    isinstance(e, ast.Constant) and isinstance(e.value, str) for e in source.elts):
                self.module_lists[node.id] = tuple(e.value for e in source.elts)
        elif isinstance(node, (ast.Tuple, ast.List)):
            for elt in node.elts:
                self.bind_target(elt)
        elif isinstance(node, ast.Starred):
            self.bind_target(node.value)
        elif self.local_item(node):
            pass
        else:
            raise _Refused("assigns to an attribute or a non-local item")

    def local_item(self, node: ast.AST) -> bool:
        """``name[...]`` of a local (plain data: module values never reach locals)."""
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id in self.locals:
            self.expr(node.slice)
            return True
        return False

    def qualified(self, node: ast.AST) -> Optional[str]:
        """Module path of an import-rooted name / attribute chain, else None."""
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if isinstance(node, ast.Name) and node.id in self.imports:
            return ".".join([self.imports[node.id]] + list(reversed(parts)))
        return None

    def stmts(self, body) -> None:
        for node in body:
            self.stmt(node)

    def stmt(self, node: ast.stmt) -> None:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if not _module_allowed(alias.name):
                    raise _Refused(f"imports {alias.name}")
                if alias.asname:
                    self.bind(alias.asname, alias.name)
                else:
                    top = alias.name.split(".", 1)[0]
                    if self.imports.get(top) != top:
                        self.bind(top, top)
        elif isinstance(node, ast.ImportFrom):
            if node.level or not node.module or not _module_allowed(node.module):
                raise _Refused(f"imports from {node.module}")
            for alias in node.names:
                if alias.name == "*":
                    raise _Refused("star import")
                self.bind(alias.asname or alias.name, f"{node.module}.{alias.name}")
        elif isinstance(node, ast.Expr):
            self.expr(node.value)
        elif isinstance(node, ast.Assign):
            self.expr(node.value)
            self.no_module_value(node.value)
            for target in node.targets:
                self.bind_target(target)
        elif isinstance(node, ast.AnnAssign):
            if node.value is None or not isinstance(node.target, ast.Name):
                raise _Refused("annotation")
            self.expr(node.value)
            self.no_module_value(node.value)
            self.bind_target(node.target)
        elif isinstance(node, ast.AugAssign):
            if not ((isinstance(node.target, ast.Name) and node.target.id in self.locals)
                    or self.local_item(node.target)):
                raise _Refused("augmented assign")
            self.expr(node.value)
        elif isinstance(node, ast.Delete):
            for target in node.targets:
                if not self.local_item(target):
                    raise _Refused("del")
        elif isinstance(node, ast.For):
            self.expr(node.iter)
            self.no_module_value(node.iter, top=False)
            self.bind_target(node.target, node.iter)
            self.stmts(node.body)
            self.stmts(node.orelse)
        elif isinstance(node, ast.If):
            self.expr(node.test)
            self.stmts(node.body)
            self.stmts(node.orelse)
        elif isinstance(node, ast.With):
            for item in node.items:
                if not (isinstance(item.context_expr, ast.Call) and isinstance(item.context_expr.func, ast.Name)
                        and item.context_expr.func.id == "open"):
                    raise _Refused("with other than open")
                self.expr(item.context_expr)
                if item.optional_vars is not None:
                    self.bind_target(item.optional_vars)
            self.stmts(node.body)
        elif isinstance(node, ast.Try):
            self.stmts(node.body)
            for handler in node.handlers:
                if handler.type is not None:
                    self.expr(handler.type)
                if handler.name:
                    self.bind(handler.name)
                self.stmts(handler.body)
            self.stmts(node.orelse)
            self.stmts(node.finalbody)
        elif isinstance(node, ast.While):
            self.expr(node.test)
            self.stmts(node.body)
            self.stmts(node.orelse)
        elif isinstance(node, ast.FunctionDef):
            self.function_def(node)
        elif isinstance(node, ast.Return):
            if node.value is not None:
                self.expr(node.value)
                self.no_module_value(node.value)
        elif isinstance(node, (ast.Pass, ast.Break, ast.Continue)):
            pass
        elif isinstance(node, ast.Assert):
            self.expr(node.test)
            if node.msg is not None:
                self.expr(node.msg)
        else:
            raise _Refused(type(node).__name__)

    def function_def(self, node: ast.FunctionDef) -> None:
        """A plain helper ``def``: no decorators, annotations or ``*args``; its body is checked like the script (its
        parameters are locals); calls to it are then allowed, never rebinding it."""
        a = node.args
        if node.decorator_list or node.returns or a.vararg or a.kwarg or a.kwonlyargs or a.posonlyargs \
                or getattr(node, "type_params", None):
            raise _Refused("function form")
        if node.name in self.locals or node.name in self.functions:
            raise _Refused(f"rebinds {node.name}")
        for default in a.defaults:
            self.expr(default)
            self.no_module_value(default)
        for arg in a.args:
            if arg.annotation is not None:
                raise _Refused("annotation")
            if arg.arg in _BUILTIN_VALUES or arg.arg in self.imports or arg.arg in self.functions:
                raise _Refused(f"rebinds {arg.arg}")
            self.locals.add(arg.arg)
        self.functions.add(node.name)
        if any(isinstance(n, (ast.Global, ast.Nonlocal, ast.Yield, ast.YieldFrom, ast.Await))
               for n in ast.walk(node)):
            raise _Refused("function scope")
        self.stmts(node.body)

    def no_module_value(self, value: ast.AST, *, top: bool = True) -> None:
        """A bare module / function reference never goes into a local, alone or in a literal (no hidden alias).

        ``top`` False: loop source (its items, not itself, are bound)."""
        if top and self.qualified(value) is not None:
            raise _Refused("aliases a module value")
        if isinstance(value, (ast.List, ast.Tuple, ast.Set)):
            parts = value.elts
        elif isinstance(value, ast.Dict):
            parts = [k for k in value.keys if k is not None] + list(value.values)
        elif isinstance(value, ast.Starred):
            parts = [value.value]
        elif isinstance(value, ast.IfExp):
            parts = [value.body, value.orelse]
        elif isinstance(value, ast.BoolOp):
            parts = value.values
        elif isinstance(value, ast.NamedExpr):
            parts = [value.value]
        else:
            parts = []
        for part in parts:
            self.no_module_value(part)

    def expr(self, node: ast.AST) -> None:
        if isinstance(node, ast.Constant):
            return
        if isinstance(node, ast.Name):
            if not isinstance(node.ctx, ast.Load):
                raise _Refused("store")
            if node.id in self.locals or node.id in self.imports or node.id in _BUILTIN_VALUES \
                    or node.id in self.functions:
                return
            raise _Refused(f"unknown name {node.id}")
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr not in _DUNDER_READS:
                raise _Refused(f"dunder {node.attr}")
            if node.attr.startswith("_") and not node.attr.startswith("__"):
                raise _Refused(f"private {node.attr}")
            path = self.qualified(node)
            if path is not None and any(path == d or path.startswith(d + ".") for d in _MODULE_READ_DENY):
                raise _Refused(f"reads {path}")
            self.expr(node.value)
            return
        if isinstance(node, ast.Call):
            self.call(node)
            return
        if isinstance(node, ast.Subscript):
            self.expr(node.value)
            self.expr(node.slice)
            return
        if isinstance(node, ast.Slice):
            for part in (node.lower, node.upper, node.step):
                if part is not None:
                    self.expr(part)
            return
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            for elt in node.elts:
                self.expr(elt)
            return
        if isinstance(node, ast.Dict):
            for k in node.keys:
                if k is not None:
                    self.expr(k)
            for v in node.values:
                self.expr(v)
            return
        if isinstance(node, ast.Starred):
            self.expr(node.value)
            return
        if isinstance(node, ast.BinOp):
            self.expr(node.left)
            self.expr(node.right)
            return
        if isinstance(node, ast.UnaryOp):
            self.expr(node.operand)
            return
        if isinstance(node, ast.BoolOp):
            for v in node.values:
                self.expr(v)
            return
        if isinstance(node, ast.Compare):
            self.expr(node.left)
            for c in node.comparators:
                self.expr(c)
            return
        if isinstance(node, ast.IfExp):
            self.expr(node.test)
            self.expr(node.body)
            self.expr(node.orelse)
            return
        if isinstance(node, ast.JoinedStr):
            for v in node.values:
                self.expr(v)
            return
        if isinstance(node, ast.FormattedValue):
            self.expr(node.value)
            if node.format_spec is not None:
                self.expr(node.format_spec)
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            for gen in node.generators:
                if gen.is_async:
                    raise _Refused("async")
                self.expr(gen.iter)
                self.no_module_value(gen.iter, top=False)
                self.bind_target(gen.target, gen.iter)
                for cond in gen.ifs:
                    self.expr(cond)
            if isinstance(node, ast.DictComp):
                self.expr(node.key)
                self.expr(node.value)
            else:
                self.expr(node.elt)
            return
        if isinstance(node, ast.Lambda):
            a = node.args
            if a.vararg or a.kwarg or a.kwonlyargs or a.defaults or a.kw_defaults or a.posonlyargs:
                raise _Refused("lambda form")
            for arg in a.args:
                self.bind(arg.arg)
            self.expr(node.body)
            return
        if isinstance(node, ast.NamedExpr):
            self.expr(node.value)
            self.no_module_value(node.value)
            self.bind_target(node.target)
            return
        raise _Refused(type(node).__name__)

    def call(self, node: ast.Call) -> None:
        func = node.func
        for arg in node.args:
            self.expr(arg)
        for kw in node.keywords:
            if kw.arg is None:
                raise _Refused("**kwargs")
            self.expr(kw.value)
        sub_path = self.qualified(func)
        if sub_path in ("re.sub", "re.subn") or (sub_path is None and isinstance(func, ast.Attribute)
                                                 and func.attr in ("sub", "subn")):
            self.repl_arg(node, 1 if sub_path else 0)
        if isinstance(func, ast.Name) and func.id in _BUILTIN_CALLS and func.id not in self.locals \
                and func.id not in self.imports:
            if func.id == "open":
                self.open_call(node)
            if func.id in _KEY_CALLS:
                self.key_args(node)
            if func.id == "type" and (len(node.args) != 1 or node.keywords
                                      or isinstance(node.args[0], ast.Starred)):
                raise _Refused("type() builds a class")
            if func.id == "print":
                for kw in node.keywords:
                    if kw.arg == "file" and self.qualified(kw.value) not in _PRINT_FILES:
                        raise _Refused("print file")
            return
        path = self.qualified(func)
        if path is not None:
            if path in _MODULE_CALLS or path.startswith(_MODULE_CALL_PREFIXES):
                self.expr(func)
                if any(kw.arg in _CALLABLE_KWARGS for kw in node.keywords) \
                        or any(isinstance(arg, ast.Starred) for arg in node.args):
                    raise _Refused(f"{path} callable argument")
                if len(node.args) > _MAX_POSITIONAL.get(path, len(node.args)):
                    raise _Refused(f"{path} callable argument")
                if path == _FIND_SPEC:
                    self.find_spec_args(node)
                return
            raise _Refused(f"calls {path}")
        if isinstance(func, ast.Name) and func.id in self.functions:
            return
        if isinstance(func, ast.Attribute) and func.attr in _METHODS:
            self.expr(func.value)
            if func.attr == "sort":
                self.key_args(node)
            return
        raise _Refused("call target")

    def repl_arg(self, node: ast.Call, index: int) -> None:
        """``re.sub`` / ``pattern.sub`` call their replacement: only text, a lambda or the script's own ``def``."""
        repl = node.args[index] if len(node.args) > index else next(
            (kw.value for kw in node.keywords if kw.arg == "repl"), None)
        if repl is None or isinstance(repl, (ast.Constant, ast.JoinedStr, ast.Lambda)):
            return
        if isinstance(repl, ast.Name) and (repl.id in self.functions
                                           or (repl.id in self.locals and repl.id not in self.imports)):
            return
        raise _Refused("sub replacement")

    def open_call(self, node: ast.Call) -> None:
        mode = node.args[1] if len(node.args) > 1 else None
        if len(node.args) > 2:
            raise _Refused("open args")
        for kw in node.keywords:
            if kw.arg not in _OPEN_KWARGS:
                raise _Refused(f"open {kw.arg}")
            if kw.arg == "mode":
                mode = kw.value
        if mode is not None and not (isinstance(mode, ast.Constant) and isinstance(mode.value, str)
                                     and mode.value and set(mode.value) <= _OPEN_MODE_CHARS):
            raise _Refused("open mode")

    def key_args(self, node: ast.Call) -> None:
        for kw in node.keywords:
            if kw.arg == "key" and not (isinstance(kw.value, ast.Lambda) or (
                    isinstance(kw.value, ast.Name) and kw.value.id in self.functions) or (
                    isinstance(kw.value, ast.Name) and kw.value.id in _BUILTIN_CALLS
                    and kw.value.id not in self.locals and kw.value.id != "open")):
                raise _Refused("key function")

    def find_spec_args(self, node: ast.Call) -> None:
        """Dotted names import their parent package: same rule as imports."""
        if not node.args:
            raise _Refused("find_spec")
        arg = node.args[0]
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            names = (arg.value,)
        elif isinstance(arg, ast.Name) and arg.id in self.module_lists:
            names = self.module_lists[arg.id]
        else:
            raise _Refused("find_spec name")
        for name in names:
            if "." in name and not _module_allowed(name):
                raise _Refused(f"find_spec {name}")


def read_only_python(code: Optional[str]) -> bool:
    """True when ``code`` is a read-only probe (imports, reads, prints)."""
    text = str(code or "")
    if not text.strip() or len(text) > PY_PROBE_MAX_CHARS or "\x00" in text:
        return False
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return False
    try:
        _Checker().stmts(tree.body)
    except (_Refused, RecursionError):
        return False
    return True


def refusal_reason(code: Optional[str]) -> str:
    """Why ``code`` is not a probe ("" when it is); for tests and logs."""
    try:
        _Checker().stmts(ast.parse(str(code or "")).body)
    except _Refused as exc:
        return str(exc) or "refused"
    except (SyntaxError, ValueError, RecursionError) as exc:
        return type(exc).__name__
    return ""
