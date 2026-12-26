"""ChromaDB / embedding load switches."""
from __future__ import annotations

VECTOR_SETTING_KEYS = ("memory_vectors", "wiki_vectors", "tool_vectors")


def _on(key: str) -> bool:
    from src.settings.read import setting_bool
    return setting_bool(key)


def memory_vectors_enabled() -> bool:
    return _on("memory_vectors")


def wiki_vectors_enabled() -> bool:
    return _on("wiki_vectors")


def tool_vectors_enabled() -> bool:
    return _on("tool_vectors")


def vectors_off() -> bool:
    """True when no use may load ChromaDB / embeddings."""
    return not any(_on(key) for key in VECTOR_SETTING_KEYS)
