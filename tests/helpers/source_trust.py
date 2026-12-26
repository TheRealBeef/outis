"""per-source trust switches for tests."""
from __future__ import annotations


def distrust_all(monkeypatch) -> None:
    """Every source reads as untrusted for this test."""
    from src.trust import source_trust
    monkeypatch.setattr(source_trust, "is_trusted", lambda source, overrides=None: False)


def set_sources(monkeypatch, states: dict) -> None:
    """Store ``states``: {source: "trusted" | "untrusted"}."""
    import src.settings.store as settings
    real = settings.get_setting

    def fake(key, default=None):
        if key == "source_trust":
            return dict(states)
        return real(key, default)
    monkeypatch.setattr(settings, "get_setting", fake)


def distrust_uploads_live(ctx, base: str) -> None:
    """Launched app treats imports as untrusted (``chat_uploads_trusted`` off)."""
    res = ctx.request.post(base + "/api/auth/settings", data={"chat_uploads_trusted": False})
    assert res.ok, res.text()
