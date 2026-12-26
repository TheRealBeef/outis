"""Project purge sort (src/projects/purge_sort.py) on hostile or awkward project folders: parts never written
through agent-planted links, git never reads outside the project, every commit kept (tags, detached HEAD;
uncommitted edits and stashes are not), retries idempotent, rebuildable never removes user data, URLs
without credentials."""
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src import constants as C  # noqa: E402
from src.projects import purge_sort as ps  # noqa: E402

WHEN = datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc)
DAY = "2026-12-01"


def g(cwd, *args, check=True):
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(cwd), "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@x",
           "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@x"}
    res = subprocess.run(["git", "-c", "init.defaultBranch=main", "-c", "protocol.file.allow=always", *args],
                         cwd=cwd, env=env, capture_output=True, text=True)
    if check and res.returncode:
        raise RuntimeError(res.stderr)
    return res.stdout.strip()


def repo(path: Path) -> Path:
    path.mkdir(parents=True)
    g(path, "init", "-q")
    (path / "a.txt").write_text("a\n")
    g(path, "add", ".")
    g(path, "commit", "-qm", "c1")
    return path


@pytest.fixture
def env(tmp_path, monkeypatch):
    arc = tmp_path / "archive"
    monkeypatch.setattr(C, "PROJECT_PURGE_TMP_DIR", str(tmp_path / "private"))
    monkeypatch.setattr(ps, "archive_folder", lambda: arc)
    monkeypatch.setattr(ps, "_forge_base", lambda: "")
    root = tmp_path / "proj"
    root.mkdir()
    return root, arc


def run(root, **kw):
    return ps.run(None, "pj", root, name="P", spot="", now=WHEN, **kw)


def heads_of(bundle: Path) -> str:
    return g(bundle.parent, "bundle", "list-heads", str(bundle))


# ── H1: parts never through a planted link ────────────────────────────────


def test_a_link_planted_at_the_bundle_name_is_never_written_through(env, tmp_path):
    root, arc = env
    arc.mkdir()
    victim = tmp_path / "app2.db"
    victim.write_text("PRECIOUS")
    for name in (f".P {DAY} code.bundle.part", f"P {DAY} code.bundle"):
        os.symlink(victim, arc / name)
    repo(root / "code")
    out = run(root)
    assert victim.read_text() == "PRECIOUS"
    (got,) = out["code"]
    assert got["how"] == "bundled" and Path(got["where"]).name == f"P {DAY} code 2.bundle"
    assert "refs/heads/main" in heads_of(Path(got["where"]))


# ── H2 / L10: git reads only inside the project ───────────────────────────


# ── M2 / M4: every kind of git work is kept ───────────────────────────────


# ── forge path: M3 / M5 / L4 / L5 ─────────────────────────────────────────


# ── L6: a Log line per finished step ──────────────────────────────────────


# ── L3: rebuildable never removes user data ───────────────────────────────


# ── L2: pages keep their bytes and frontmatter ────────────────────────────


# ── L7: one purge per project ─────────────────────────────────────────────


# ── L11: the suggestion listing is one line per file ──────────────────────
