"""Deleting a project for good sorts its files (src/projects/purge_sort.py): structure sort, the user's plan,
push / bundle before removal, knowledge into the wiki folder, the rest zipped, failure keeps the project;
Trash restore brings a binned wiki folder back."""
import os
import subprocess
from pathlib import Path

import pytest

from tests.projects._projects_helpers import db, settings  # noqa: F401
from src import constants as C  # noqa: E402
from src.data.trash import TrashError  # noqa: E402
from src.projects import purge_sort, spot, store as projects  # noqa: E402

OWNER = "alice"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


def _git(cwd, *args):
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(cwd), "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": "/dev/null"}
    return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@x", "-c", "init.defaultBranch=main",
                           *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout


def _repo(path: Path, remote: str = "") -> Path:
    path.mkdir(parents=True)
    _git(path, "init", "-q")
    (path / "main.py").write_text("print('hi')\n")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "first")
    if remote:
        _git(path, "remote", "add", "origin", remote)
    return path


def _tree(root: Path, files: dict) -> None:
    for rel, data in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())


def _project(name="Robot arm"):
    pid = projects.create(OWNER, name)["id"]
    return pid, projects.files_dir(pid, create=True)


# ── sort by structure ─────────────────────────────────────────────────────


# ── purge runs the sort ───────────────────────────────────────────────────

def _forge(monkeypatch, remote_ok):
    monkeypatch.setattr(purge_sort, "_forge_base", lambda: "forge")
    monkeypatch.setattr(purge_sort, "_on_forge", lambda url, base: remote_ok(url))
    monkeypatch.setattr(purge_sort, "_forge_token", lambda owner: "")
    monkeypatch.setattr(purge_sort, "_push_allowed", lambda owner, url, linked: True)


def test_purge_pushes_unpushed_commits_and_drops_uncommitted_work_before_removal(db, tmp_path, monkeypatch):
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    _forge(monkeypatch, lambda url: url == str(bare))
    pid, root = _project()
    repo = _repo(root / "firmware", remote=str(bare))
    _git(repo, "push", "-q", "origin", "HEAD:refs/heads/main")
    (repo / "main.py").write_text("print('unpushed')\n")
    _git(repo, "commit", "-qam", "second")
    (repo / "wip.py").write_text("x = 1\n")
    (repo / ".venv").mkdir()
    (repo / ".venv" / "pyvenv.cfg").write_text("home=/usr")
    projects.trash_project(OWNER, pid)
    projects.trash_purge(OWNER, pid)
    heads = _git(bare, "for-each-ref", "--format=%(refname:short) %(subject)", "refs/heads")
    assert "main second" in heads
    assert not [ln for ln in heads.splitlines() if ln.startswith(C.PROJECT_PURGE_KEPT_BRANCH + "/")]
    assert "wip.py" not in _git(bare, "ls-tree", "-r", "--name-only", "main")
    assert not projects.exists(OWNER, pid) and not (projects.workspace_base() / pid).exists()


def test_a_failed_push_keeps_the_project_its_files_and_shows_in_needs_you(db, tmp_path, monkeypatch):
    gone = tmp_path / "missing.git"
    _forge(monkeypatch, lambda url: url == str(gone))
    pid, root = _project()
    _repo(root / "firmware", remote=str(gone))
    _tree(root, {"photos/a.png": PNG})
    projects.trash_project(OWNER, pid)
    with pytest.raises(TrashError) as err:
        projects.trash_purge(OWNER, pid)
    assert err.value.status == 409 and "not deleted" in str(err.value)
    assert projects.exists(OWNER, pid)
    stash = projects.files_now(pid)
    assert (stash / "firmware" / "main.py").is_file() and (stash / "photos" / "a.png").is_file()
    n, items = projects.purge_needs_you(OWNER)
    assert n == 1 and items[0]["id"] == pid and items[0]["link"]["kind"] == "trash"
    assert projects.purge_needs_you_dismiss(OWNER, pid) and projects.purge_needs_you(OWNER)[0] == 0


# ── restore brings the wiki folder back ───────────────────────────────────


# ── archive keeps the files first ─────────────────────────────────────────
