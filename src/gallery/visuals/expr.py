"""Safe maths expressions for scene numbers (``"x": "80 + 400*t/dur"``).

Own tokenizer + recursive-descent parser compiled to closures; never ``eval``. Floats only (no big ints, no
attribute access, no strings). Grammar: sums of products of powers; ``^`` / ``**`` right-associative and tighter
than unary minus (``-2^2`` = -4); ``%`` = floored modulo; calls only to ``FUNCS``. ``vector=True`` compiles the
same grammar over numpy arrays (``VFUNCS``; same maths-error checks, any bad cell fails the whole expression).
"""
from __future__ import annotations

import math
import re
from typing import Callable, Dict, FrozenSet, Iterable, List, Optional, Tuple

Env = Dict[str, float]


class ExprError(ValueError):
    """Bad expression (parse or maths); message is model-facing."""


def _lerp(a, b, u):
    return a + (b - a) * u


def _clamp(v, lo, hi):
    return max(lo, min(hi, v)) if lo <= hi else max(hi, min(lo, v))


def _sqrt(v):
    if v < 0:
        raise ExprError(f"sqrt of a negative number ({v:g})")
    return math.sqrt(v)


def _log(v):
    if v <= 0:
        raise ExprError(f"log of {v:g} (needs > 0)")
    return math.log(v)


def _asin(v):
    if not -1 <= v <= 1:
        raise ExprError(f"asin of {v:g} (needs -1 to 1)")
    return math.asin(v)


def _acos(v):
    if not -1 <= v <= 1:
        raise ExprError(f"acos of {v:g} (needs -1 to 1)")
    return math.acos(v)


def _exp(v):
    if v > 700:
        raise ExprError(f"exp({v:g}) is too large")
    return math.exp(v)


def _round(v, places=0.0):
    p = int(max(-6, min(6, places)))
    return float(round(v, p))


def _sign(v):
    return (v > 0) - (v < 0)


def _rand(v, seed=0.0):
    """Repeatable pseudo-random 0..1 for a number (same input, same output): flicker, jitter, scatter."""
    x = math.sin(float(v) * 12.9898 + float(seed) * 78.233) * 43758.5453
    return x - math.floor(x)


def _noise(v, seed=0.0):
    """Smooth value noise -1..1 (random values at whole numbers, eased in between): wobble, drift."""
    i = math.floor(v)
    f = v - i
    u = f * f * (3 - 2 * f)
    return (_rand(i, seed) + (_rand(i + 1, seed) - _rand(i, seed)) * u) * 2 - 1


FUNCS: Dict[str, Tuple[int, Optional[int], Callable]] = {
    "sin": (1, 1, math.sin), "cos": (1, 1, math.cos), "tan": (1, 1, math.tan),
    "asin": (1, 1, _asin), "acos": (1, 1, _acos), "atan": (1, 1, math.atan), "atan2": (2, 2, math.atan2),
    "abs": (1, 1, abs), "min": (1, None, min), "max": (1, None, max), "lerp": (3, 3, _lerp),
    "clamp": (3, 3, _clamp), "floor": (1, 1, math.floor), "ceil": (1, 1, math.ceil), "round": (1, 2, _round),
    "sqrt": (1, 1, _sqrt), "exp": (1, 1, _exp), "log": (1, 1, _log), "sign": (1, 1, _sign),
    "rand": (1, 2, _rand), "noise": (1, 2, _noise),
}
CONSTS = {"pi": math.pi, "tau": math.tau}


def _vfuncs() -> Dict[str, Tuple[int, Optional[int], Callable]]:
    """numpy twins of FUNCS (same names, arity and domain errors)."""
    import numpy as np

    def chk(ok, msg):
        if not np.all(ok):
            raise ExprError(msg)

    def sqrt(v):
        chk(np.asarray(v) >= 0, "sqrt of a negative number")
        return np.sqrt(v)

    def log(v):
        chk(np.asarray(v) > 0, "log of a number <= 0 (needs > 0)")
        return np.log(v)

    def asin(v):
        chk(np.abs(v) <= 1, "asin outside -1 to 1")
        return np.arcsin(v)

    def acos(v):
        chk(np.abs(v) <= 1, "acos outside -1 to 1")
        return np.arccos(v)

    def exp(v):
        chk(np.asarray(v) <= 700, "exp(...) is too large")
        return np.exp(v)

    def clamp(v, lo, hi):
        return np.clip(v, np.minimum(lo, hi), np.maximum(lo, hi))

    def rnd(v, places=0.0):
        p = int(max(-6, min(6, float(np.ravel(places)[0]))))
        return np.round(v, p)

    def vmin(*a):
        return a[0] if len(a) == 1 else np.minimum.reduce(np.broadcast_arrays(*a))

    def vmax(*a):
        return a[0] if len(a) == 1 else np.maximum.reduce(np.broadcast_arrays(*a))

    def vrand(v, seed=0.0):
        x = np.sin(np.asarray(v, dtype=float) * 12.9898 + np.asarray(seed, dtype=float) * 78.233) * 43758.5453
        return x - np.floor(x)

    def vnoise(v, seed=0.0):
        v = np.asarray(v, dtype=float)
        i = np.floor(v)
        f = v - i
        u = f * f * (3 - 2 * f)
        return (vrand(i, seed) + (vrand(i + 1, seed) - vrand(i, seed)) * u) * 2 - 1

    return {
        "rand": (1, 2, vrand), "noise": (1, 2, vnoise),
        "sin": (1, 1, np.sin), "cos": (1, 1, np.cos), "tan": (1, 1, np.tan),
        "asin": (1, 1, asin), "acos": (1, 1, acos), "atan": (1, 1, np.arctan), "atan2": (2, 2, np.arctan2),
        "abs": (1, 1, np.abs), "min": (1, None, vmin), "max": (1, None, vmax), "lerp": (3, 3, _lerp),
        "clamp": (3, 3, clamp), "floor": (1, 1, np.floor), "ceil": (1, 1, np.ceil), "round": (1, 2, rnd),
        "sqrt": (1, 1, sqrt), "exp": (1, 1, exp), "log": (1, 1, log), "sign": (1, 1, np.sign),
    }


def _vmod(a, b):
    import numpy as np
    if np.any(np.asarray(b) == 0):
        raise ZeroDivisionError
    return np.mod(a, b)


def _vdiv(a, b):
    import numpy as np
    if np.any(np.asarray(b) == 0):
        raise ZeroDivisionError
    return np.divide(a, b)


def _vpow(a, b):
    import numpy as np
    a_, b_ = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if np.any((a_ == 0) & (b_ < 0)):
        raise ZeroDivisionError
    if np.any((a_ < 0) & (b_ != np.round(b_))):
        raise ExprError("a negative number to a fractional power is not a real number")
    with np.errstate(over="ignore", invalid="ignore"):
        out = np.power(a_, b_)
    if not np.all(np.isfinite(out)):
        raise ExprError("power result is too large")
    return out
HELP = ("numbers, " + "{names}" + ", + - * / ^ % ( ), functions " + " ".join(FUNCS) + ", constants pi tau")
_TOKEN = re.compile(r"\s*(?:(\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|"
                    r"(\*\*|[-+*/^%(),]))")


def help_text(names: Iterable[str]) -> str:
    return HELP.format(names=" ".join(names))


class Expr:
    """Compiled expression: ``names`` it reads, ``eval(env)`` -> finite float (ExprError otherwise); a
    ``vector`` one: ``eval_array(env)`` -> finite numpy array (env values arrays or floats)."""
    __slots__ = ("src", "names", "_fn", "vector")

    def __init__(self, src: str, names: FrozenSet[str], fn: Callable[[Env], float], vector: bool = False):
        self.src, self.names, self._fn, self.vector = src, names, fn, vector

    def eval_array(self, env):
        import numpy as np
        try:
            with np.errstate(all="ignore"):
                out = np.asarray(self._fn(env), dtype=float)
        except ExprError:
            raise
        except ZeroDivisionError:
            raise ExprError("division by zero")
        except (OverflowError, ValueError, TypeError) as exc:
            raise ExprError(f"maths error ({exc})")
        if not np.all(np.isfinite(out)):
            raise ExprError("result is not a finite number for some cells")
        return out

    def eval(self, env: Env) -> float:
        try:
            out = self._fn(env)
        except ExprError:
            raise
        except ZeroDivisionError:
            raise ExprError("division by zero")
        except (OverflowError, ValueError, TypeError) as exc:
            raise ExprError(f"maths error ({exc})")
        if isinstance(out, complex) or not math.isfinite(out):
            raise ExprError("result is not a finite number")
        return float(out)

    def __repr__(self):
        return f"Expr({self.src!r})"


def _tokens(src: str) -> List[Tuple[str, str, int]]:
    out, pos = [], 0
    while pos < len(src):
        if src[pos:].strip() == "":
            break
        m = _TOKEN.match(src, pos)
        if not m or m.end() == pos:
            ch = src[pos:].lstrip()[:1]
            raise ExprError(f"unexpected {ch!r} at {len(src) - len(src[pos:].lstrip()) + 1}")
        num, name, op = m.groups()
        start = m.start(1 if num else 2 if name else 3) + 1
        out.append(("num", num, start) if num else ("name", name, start) if name else ("op", op, start))
        pos = m.end()
    return out


def compile_expr(src: str, names: Iterable[str], vector: bool = False) -> Expr:
    """Parse ``src`` allowing variables ``names``; ExprError on anything else. ``vector``: numpy arrays."""
    from src.constants import VISUAL_EXPR_MAX_CHARS, VISUAL_EXPR_MAX_DEPTH
    funcs = _vfuncs() if vector else FUNCS
    mod, pow_ = (_vmod, _vpow) if vector else (_mod, _pow)
    div = _vdiv if vector else (lambda a, b: a / b)
    text = str(src or "").strip()
    allowed = frozenset(names)
    if not text:
        raise ExprError("empty expression")
    if len(text) > VISUAL_EXPR_MAX_CHARS:
        raise ExprError(f"expression over {VISUAL_EXPR_MAX_CHARS} characters")
    toks = _tokens(text)
    used: set = set()
    i = 0

    def peek(k: int = 0):
        return toks[i + k] if i + k < len(toks) else ("end", "", len(text) + 1)

    def take(kind: str, val: Optional[str] = None):
        nonlocal i
        tk = peek()
        if tk[0] != kind or (val is not None and tk[1] != val):
            want = repr(val) if val else kind
            got = "the end" if tk[0] == "end" else repr(tk[1])
            raise ExprError(f"expected {want} but found {got} at {tk[2]}")
        i += 1
        return tk

    def deep(depth: int):
        if depth > VISUAL_EXPR_MAX_DEPTH:
            raise ExprError(f"nested more than {VISUAL_EXPR_MAX_DEPTH} deep")

    def expr(depth: int):
        deep(depth)
        left = term(depth + 1)
        while peek()[0] == "op" and peek()[1] in ("+", "-"):
            op = take("op")[1]
            right = term(depth + 1)
            left = (lambda a, b: lambda e: a(e) + b(e))(left, right) if op == "+" else \
                (lambda a, b: lambda e: a(e) - b(e))(left, right)
        return left

    def term(depth: int):
        deep(depth)
        left = unary(depth + 1)
        while peek()[0] == "op" and peek()[1] in ("*", "/", "%"):
            op = take("op")[1]
            right = unary(depth + 1)
            if op == "*":
                left = (lambda a, b: lambda e: a(e) * b(e))(left, right)
            elif op == "/":
                left = (lambda a, b: lambda e: div(a(e), b(e)))(left, right)
            else:
                left = (lambda a, b: lambda e: mod(a(e), b(e)))(left, right)
        return left

    def unary(depth: int):
        deep(depth)
        if peek()[0] == "op" and peek()[1] in ("-", "+"):
            op = take("op")[1]
            inner = unary(depth + 1)
            return (lambda a: lambda e: -a(e))(inner) if op == "-" else inner
        return power(depth + 1)

    def power(depth: int):
        deep(depth)
        base = atom(depth + 1)
        if peek()[0] == "op" and peek()[1] in ("^", "**"):
            take("op")
            exp = unary(depth + 1)
            return (lambda a, b: lambda e: pow_(a(e), b(e)))(base, exp)
        return base

    def atom(depth: int):
        deep(depth)
        tk = peek()
        if tk[0] == "num":
            take("num")
            val = float(tk[1])
            if not math.isfinite(val):
                raise ExprError(f"number {tk[1][:20]} is too large")
            return lambda e: val
        if tk[0] == "op" and tk[1] == "(":
            take("op", "(")
            inner = expr(depth + 1)
            take("op", ")")
            return inner
        if tk[0] == "name":
            take("name")
            name = tk[1]
            if peek()[0] == "op" and peek()[1] == "(":
                if name not in FUNCS:
                    raise ExprError(f"unknown function {name!r}; use " + " ".join(FUNCS))
                take("op", "(")
                args = []
                if not (peek()[0] == "op" and peek()[1] == ")"):
                    args.append(expr(depth + 1))
                    while peek()[0] == "op" and peek()[1] == ",":
                        take("op", ",")
                        args.append(expr(depth + 1))
                take("op", ")")
                lo, hi, fn = funcs[name]
                if len(args) < lo or hi is not None and len(args) > hi:
                    want = f"{lo}" if lo == hi else f"{lo}+" if hi is None else f"{lo}-{hi}"
                    raise ExprError(f"{name}() takes {want} argument(s), got {len(args)}")
                return (lambda f, a: lambda e: f(*[x(e) for x in a]))(fn, tuple(args))
            if name in CONSTS:
                val = CONSTS[name]
                return lambda e: val
            if name in FUNCS:
                raise ExprError(f"{name} is a function: write {name}(...)")
            if name not in allowed:
                raise ExprError(f"unknown name {name!r}; allowed: " + help_text(sorted(allowed)))
            used.add(name)
            return lambda e: e[name]
        got = "the end" if tk[0] == "end" else repr(tk[1])
        raise ExprError(f"expected a number, name or ( but found {got} at {tk[2]}")

    fn = expr(0)
    if i < len(toks):
        tk = toks[i]
        raise ExprError(f"unexpected {tk[1]!r} at {tk[2]}")
    return Expr(text, frozenset(used), fn, vector)


def _mod(a: float, b: float) -> float:
    if b == 0:
        raise ZeroDivisionError
    return a % b


def _pow(a: float, b: float) -> float:
    if a == 0 and b < 0:
        raise ZeroDivisionError
    if abs(b) > 1e4 or (abs(a) > 1 and abs(b) * math.log10(abs(a)) > 300):
        raise ExprError("power result is too large")
    out = a ** b
    if isinstance(out, complex):
        raise ExprError(f"{a:g}^{b:g} is not a real number")
    return out


def looks_like_expr(v) -> bool:
    """A string that is not a plain number (with optional px / deg unit)."""
    if not isinstance(v, str):
        return False
    s = v.strip().removesuffix("px").removesuffix("°").strip()
    try:
        float(s)
        return False
    except ValueError:
        return bool(s)
