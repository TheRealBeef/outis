"""Node runner for JS module tests: find node, run an ES module body, parse its JSON."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests.helpers.paths import REPO_ROOT

NODE_TIMEOUT = 30
NODE_ENV = "OUTIS_TEST_NODE"
LOADER = REPO_ROOT / "tests" / "helpers" / "js" / "loader.mjs"


def find_node() -> str | None:
    """``$OUTIS_TEST_NODE``, then PATH, then the running venv / repo venvs."""
    env = os.environ.get(NODE_ENV)
    if env and os.path.isfile(env):
        return env
    hit = shutil.which("node")
    if hit:
        return hit
    candidates = [Path(sys.executable).parent / "node"]
    candidates += [REPO_ROOT / name / "bin" / "node" for name in (".venv", "venv")]
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


requires_node = pytest.mark.skipif(find_node() is None, reason="node not installed")


def node_or_skip() -> str:
    node = find_node()
    if node is None:
        pytest.skip("node not installed")
    return node


def run_node(args, *, input=None, timeout=NODE_TIMEOUT, cwd=REPO_ROOT, env=None, check=True):
    """``node <args>``; raises AssertionError with stderr on non-zero exit when ``check``."""
    proc = subprocess.run(
        [node_or_skip(), *[str(a) for a in args]], input=input, cwd=cwd, env=env,
        text=True, capture_output=True, timeout=timeout,
    )
    if check and proc.returncode != 0:
        raise AssertionError(f"node exited {proc.returncode}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")
    return proc


def _specifier(module) -> str:
    if isinstance(module, Path):
        return module.resolve().as_uri()
    text = str(module)
    if text.startswith(("file:", "node:", "/static/", "data:")):
        return text
    return (REPO_ROOT / text).resolve().as_uri()


def module_source(body: str, imports=None) -> str:
    """ES module text: ``imports`` ({module: clause}) lines, then dedented ``body``."""
    lines = [f"import {clause} from {json.dumps(_specifier(mod))};" for mod, clause in (imports or {}).items()]
    return "\n".join(lines) + "\n" + textwrap.dedent(body)


def run_module(body: str, imports=None, *, timeout=NODE_TIMEOUT, parse=True, loader=False, cwd=REPO_ROOT, env=None):
    """Run an ES module body; JSON-decoded stdout (``parse=False``: raw stdout).

    ``imports`` maps a repo-relative path, Path, or file URI to an import clause
    (``"{ a, b }"``, ``"* as m"``). ``loader=True`` adds tests/helpers/js/loader.mjs
    (``/static/js`` specifiers, ``?v=`` stripped, stubs).
    """
    args = []
    if loader:
        args += ["--import", LOADER.as_uri()]
    args += ["--input-type=module", "-e", module_source(body, imports)]
    proc = run_node(args, timeout=timeout, cwd=cwd, env=env)
    return json.loads(proc.stdout) if parse else proc.stdout
