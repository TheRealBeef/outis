"""Saved settings for one test: ``values`` over the current settings, seen by every settings reader."""
from __future__ import annotations


def override(monkeypatch, values: dict | None = None, **more) -> dict:
    """Patch the merged settings (layers on earlier overrides); returns the live ``values`` dict
    (later edits apply)."""
    from src.settings import store
    live = values if values is not None else {}
    live.update(more)
    below = store._merged
    monkeypatch.setattr(store, "_merged", lambda: {**below(), **live})
    return live
