"""Containment API invariants: uncontainable requests never execute."""

import asyncio

import pytest

from src.sandbox import containment


@pytest.fixture(autouse=True)
def _isolated_store(tmp_path, monkeypatch):
    """Keep grant records out of ./data for every test in this module."""
    store = tmp_path / "containment_grants.json"
    monkeypatch.setattr(containment, "_store_path", lambda: store)
    return store


@pytest.fixture
def workspace(tmp_path):
    path = tmp_path / "ws"
    path.mkdir()
    return str(path)


@pytest.fixture
def no_spawn(monkeypatch):
    """Record spawn attempts and refuse them, so "did not execute" is provable."""
    attempts = []

    async def _refuse(*args, **kwargs):
        attempts.append(args)
        raise AssertionError("containment spawned a process it should not have")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _refuse)
    return attempts


def mechanism(name, rank, provides, *, available=True):
    return containment.Mechanism(
        name=name,
        rank=rank,
        available=lambda: available,
        provides=lambda spec, _provides=frozenset(provides): _provides,
    )


def install(monkeypatch, *mechanisms):
    monkeypatch.setattr(containment, "MECHANISMS", tuple(mechanisms))


def enforcing(monkeypatch):
    monkeypatch.setattr(containment, "CONTAINMENT_MODE", containment.MODE_ENFORCING)


# ── Deterministic failure: the request does not execute ───────────────────
async def test_uncontainable_request_does_not_execute(monkeypatch, workspace, no_spawn):
    """No mechanism for a required dimension: no process."""
    enforcing(monkeypatch)
    # The only mechanism available cannot do filesystem, which is required.
    install(monkeypatch, mechanism(
        "group_only", 10, {containment.PROCESS_TREE, containment.WALL_CLOCK},
    ))

    spec = containment.agent_spec(workspace, {"PATH": "/usr/bin"}, 5)
    try:
        grant = containment.acquire(spec, owner="session-1")
    except containment.ContainmentUnavailable as exc:
        result = containment.unavailable_tool_result(exc, tool="bash")
    else:  # pragma: no cover
        result = await containment.run(grant, "echo hello")

    assert no_spawn == [], "an uncontainable request reached a spawn"
    assert result["exit_code"] == 1
    assert "command not executed" in result["error"]
    assert "filesystem" in result["error"]
    assert result["containment"]["contained"] is False
    assert result["containment"]["executed"] is False
    assert result["containment"]["unenforced_required"] == ["filesystem"]
    assert "output" not in result


# ── Best-effort dimensions degrade, they do not refuse ────────────────────


# ── Mechanism selection: strongest first, command-independent ─────────────


# ── Durable records: one owner, one record ────────────────────────────────
