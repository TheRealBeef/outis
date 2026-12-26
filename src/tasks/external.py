"""Optional outside syncs of tasks (TickTick integration). Tasks import none of them.

A sync registers callbacks (src/app/core_hooks.py):
  tasks.changed(owner)  local tasks changed; push soon
  tasks.synced(owner)   True while a sync owns the owner's tasks (its apps remind, comments live there)
  tasks.tick()          reminder-loop tick (housekeeping)
"""
from __future__ import annotations

from core import hooks

CHANGED, SYNCED, TICK = "tasks.changed", "tasks.synced", "tasks.tick"


def changed(owner: str) -> None:
    hooks.run(CHANGED, owner or "")


def synced(owner: str) -> bool:
    return any(bool(r) for r in hooks.run(SYNCED, owner or ""))


def tick() -> None:
    hooks.run(TICK)
