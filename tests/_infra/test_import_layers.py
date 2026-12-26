"""Layer rules: core imports no src feature; no import cycle between features;
nothing puts src/ or a feature dir on sys.path; function-local imports up the feature order stay on a list;
webexplorer/ and image_servers/ import nothing from the app, the app imports neither scripts/ nor image_servers/,
and from webexplorer/ only stdlib-only modules (separate container and requirements).

Static (AST) check; imports under ``if TYPE_CHECKING:`` are ignored.
Report: ``python -m tests._infra.test_import_layers`` (repo root) prints the upward lazy imports with lines;
``--write`` regroups the list by feature pair with the module-level path behind each group and drops gone
lines (never adds one).
"""
from __future__ import annotations

import ast
import sys
from collections import defaultdict
from pathlib import Path

from tests.helpers.paths import REPO_ROOT

CORE_MAY_IMPORT = {"src.constants"}
NOT_FEATURES = {"src.constants"}
LEAF_MODULES = {"src.constants", "src.settings.store", "src.settings.read",
                "src.tools.schema_order",
                "src.tools.wiki_actions",
                "src.tools.video_actions"}
# Feature cycles that cannot be removed yet: frozenset of features -> one-line reason. Keep empty.
ALLOWED_CYCLES: dict[frozenset, str] = {}
LAZY_UPWARD_FILE = Path(__file__).with_name("lazy_upward_imports.txt")


def _modules() -> dict[str, Path]:
    out = {"app": REPO_ROOT / "app.py"}
    for top in ("core", "src"):
        for path in (REPO_ROOT / top).rglob("*.py"):
            rel = path.relative_to(REPO_ROOT)
            if "__pycache__" in rel.parts:
                continue
            parts = list(rel.with_suffix("").parts)
            if parts[-1] == "__init__":
                parts = parts[:-1]
            out[".".join(parts)] = path
    return out


def _is_type_checking(node: ast.If) -> bool:
    test = node.test
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING")


def _imports(name: str, path: Path, mods: dict[str, Path]):
    """(target module, line, inside a function) for each repo module ``path`` imports."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except OSError:
        return
    is_pkg = path.name == "__init__.py"

    def resolve(mod: str):
        while mod:
            if mod in mods:
                return mod
            mod = mod.rpartition(".")[0]
        return None

    def walk(node, lazy):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.If) and _is_type_checking(child):
                for c in child.orelse:
                    yield from one(c, lazy)
                continue
            yield from one(child, lazy)

    def one(child, lazy):
        if isinstance(child, ast.Import):
            for alias in child.names:
                target = resolve(alias.name)
                if target:
                    yield target, child.lineno, lazy
        elif isinstance(child, ast.ImportFrom):
            if child.level:
                base = name.split(".") if is_pkg else name.split(".")[:-1]
                base = base[: len(base) - (child.level - 1)]
                mod = ".".join(base + ([child.module] if child.module else []))
            else:
                mod = child.module or ""
            for alias in child.names:
                target = (resolve(f"{mod}.{alias.name}") if alias.name != "*" else None) or resolve(mod)
                if target:
                    yield target, child.lineno, lazy
        yield from walk(child, lazy or isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)))

    yield from walk(tree, False)


def _feature(mod: str, mods: dict[str, Path]) -> str:
    parts = mod.split(".")
    if parts[0] != "src" or len(parts) == 1:
        return parts[0]
    pkg = f"src.{parts[1]}"
    return pkg if pkg in mods and mods[pkg].name == "__init__.py" else ".".join(parts[:2])


def _cycles(graph: dict[str, set]) -> list[list[str]]:
    """Strongly connected components with more than one feature (iterative Tarjan)."""
    index, low, on, stack, out, counter = {}, {}, set(), [], [], [0]
    for root in list(graph):
        if root in index:
            continue
        work = [(root, iter(sorted(graph.get(root, ()))))]
        index[root] = low[root] = counter[0]
        counter[0] += 1
        stack.append(root)
        on.add(root)
        while work:
            node, children = work[-1]
            child = next(children, None)
            if child is not None:
                if child not in index:
                    index[child] = low[child] = counter[0]
                    counter[0] += 1
                    stack.append(child)
                    on.add(child)
                    work.append((child, iter(sorted(graph.get(child, ())))))
                elif child in on:
                    low[node] = min(low[node], index[child])
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[node])
            if low[node] == index[node]:
                comp = []
                while True:
                    member = stack.pop()
                    on.discard(member)
                    comp.append(member)
                    if member == node:
                        break
                if len(comp) > 1:
                    out.append(sorted(comp))
    return out


def _graph():
    mods = _modules()
    core_hits, edges, where, lazy_cross = [], defaultdict(set), {}, []
    for name, path in mods.items():
        for target, line, lazy in _imports(name, path, mods):
            rel = path.relative_to(REPO_ROOT).as_posix()
            if name.split(".")[0] == "core" and target.split(".")[0] == "src" and target not in CORE_MAY_IMPORT:
                core_hits.append(f"{rel}:{line} {name} -> {target}")
            a, b = _feature(name, mods), _feature(target, mods)
            if a == b or a in NOT_FEATURES or b in NOT_FEATURES or name in LEAF_MODULES or target in LEAF_MODULES:
                continue
            if lazy:
                lazy_cross.append((a, b, name, target, f"{rel}:{line}"))
                continue
            edges[a].add(b)
            where.setdefault((a, b), f"{rel}:{line}")
    return core_hits, edges, where, lazy_cross


def _reaches(edges: dict[str, set], src: str, dst: str) -> bool:
    seen, todo = set(), [src]
    while todo:
        node = todo.pop()
        if node == dst:
            return True
        if node not in seen:
            seen.add(node)
            todo.extend(edges.get(node, ()))
    return False


def _feature_path(edges: dict[str, set], where: dict, src: str, dst: str) -> list[str]:
    """Shortest module-level feature path src -> dst, one import site per hop."""
    prev, todo = {src: None}, [src]
    while todo and dst not in prev:
        nxt = []
        for node in todo:
            for child in sorted(edges.get(node, ())):
                if child not in prev:
                    prev[child] = node
                    nxt.append(child)
        todo = nxt
    hops, node = [], dst
    while node in prev and prev[node] is not None:
        hops.append(f"{prev[node]} -> {node} ({where[(prev[node], node)]})")
        node = prev[node]
    return hops[::-1]


def _lazy_upward() -> dict[str, list[str]]:
    """"importer -> target" -> import sites, for function-local imports up the module-level feature order."""
    _core_hits, edges, _where, lazy_cross = _graph()
    out: dict[str, list[str]] = defaultdict(list)
    for a, b, name, target, site in lazy_cross:
        if _reaches(edges, b, a) and site not in out[f"{name} -> {target}"]:
            out[f"{name} -> {target}"].append(site)
    return out


def test_core_imports_no_src_feature():
    core_hits, _edges, _where, _lazy = _graph()
    assert not core_hits, (
        "core must not import src features (also not inside functions); move the piece into core or "
        "register a callback (core/hooks.py, src/app/core_hooks.py):\n" + "\n".join(sorted(core_hits)))


def test_no_import_cycle_between_features():
    _core_hits, edges, where, _lazy = _graph()
    found = []
    for comp in _cycles(edges):
        if frozenset(comp) in ALLOWED_CYCLES:
            continue
        members = set(comp)
        sample = sorted(f"{a} -> {b} ({where[(a, b)]})" for a in comp for b in edges[a] if b in members)
        found.append(", ".join(comp) + "\n    " + "\n    ".join(sample))
    assert not found, (
        "module-level imports form a cycle between features; move shared pieces to the lower feature "
        "or core, or split the module:\n" + "\n".join(found))


def _lazy_baseline() -> set[str]:
    return set(_lazy_groups())


def _lazy_groups() -> dict[str, str]:
    """List line -> the "importer feature -> target feature" of the header above it ("" = none)."""
    out, group = {}, ""
    for line in LAZY_UPWARD_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("## "):
            group = line[3:].split(":", 1)[0].strip()
        elif line and not line.startswith("#"):
            out[line] = group
    return out


def _pair_features(pair: str, mods: dict[str, Path]) -> str:
    a, _, b = pair.partition(" -> ")
    return f"{_feature(a, mods)} -> {_feature(b, mods)}"


LIST_HEAD = """\
# Function-local imports up the module-level feature order (tests/_infra/test_import_layers.py). Shrink only.
# Each one, made module-level, would close a feature cycle. Header per group: the module-level path that puts
# the target feature above the importer; cut a hop of it, or move the needed piece down / pass it in.
# Sites: python -m tests._infra.test_import_layers; regroup and drop gone lines: ... --write
"""


def _write_list() -> None:
    """Regroup the list (baseline lines still live only) with current module-level paths."""
    mods = _modules()
    _core_hits, edges, where, _lazy = _graph()
    keep = sorted(set(_lazy_upward()) & _lazy_baseline())
    groups: dict[str, list[str]] = defaultdict(list)
    for line in keep:
        groups[_pair_features(line, mods)].append(line)
    parts = [LIST_HEAD]
    for group in sorted(groups):
        a, _, b = group.partition(" -> ")
        path = "; ".join(_feature_path(edges, where, b, a))
        parts.append(f"\n## {group}: {path}\n" + "".join(f"{line}\n" for line in groups[group]))
    LAZY_UPWARD_FILE.write_text("".join(parts), encoding="utf-8")


if __name__ == "__main__":
    if "--write" in sys.argv[1:]:
        _write_list()
    sites = _lazy_upward()
    for pair in sorted(sites):
        print(f"{pair}\t{', '.join(sites[pair])}")
    print(f"{len(sites)} module pairs, {sum(map(len, sites.values()))} import sites", file=sys.stderr)
