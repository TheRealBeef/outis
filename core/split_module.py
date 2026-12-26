"""Entry module of a file split into parts: one namespace for patches.

The entry re-exports every name of its parts. ``install_split_facade`` makes a
``setattr`` on the entry (``monkeypatch.setattr(entry, "x", v)``, ``mock.patch``,
plain assignment) also rebind ``x`` in every part that holds the same object, so
code in the parts sees the patch as it did when all of it lived in one module.
Names a part rebinds at runtime (``global x``) stay out of the entry dict and are
read from their part. A patch or delete of a part-only name remembers each part's own
object, so undo restores every part even when parts define the name differently.
"""

from __future__ import annotations

import sys
import types

_PARTS_KEY = "__split_parts__"
_SAVED_KEY = "__split_saved__"


class _SplitFacade(types.ModuleType):
    def __getattr__(self, name):
        for part in self.__dict__.get(_PARTS_KEY, ()):
            if name in part.__dict__:
                return part.__dict__[name]
        raise AttributeError(f"module {self.__name__!r} has no attribute {name!r}")

    def __setattr__(self, name, value):
        parts = self.__dict__.get(_PARTS_KEY, ())
        mine = self.__dict__.get(name, _MISSING)
        if mine is _MISSING and self._restore(name, value):
            return
        holders = {part: part.__dict__[name] for part in parts if name in part.__dict__}
        if mine is _MISSING and holders:
            self.__dict__[_SAVED_KEY].setdefault(name, {"parts": holders, "entry": False})
        for part, held in holders.items():
            if mine is _MISSING or held is mine:
                setattr(part, name, value)
        if mine is not _MISSING or not holders:
            super().__setattr__(name, value)

    def __delattr__(self, name):
        parts = self.__dict__.get(_PARTS_KEY, ())
        saved = self.__dict__[_SAVED_KEY]
        mine = self.__dict__.get(name, _MISSING)
        if mine is _MISSING:
            if self._restore(name, _MISSING):
                return
            holders = {part: part.__dict__[name] for part in parts if name in part.__dict__}
            if not holders:
                raise AttributeError(f"module {self.__name__!r} has no attribute {name!r}")
        else:
            holders = {part: part.__dict__[name] for part in parts if part.__dict__.get(name, _MISSING) is mine}
            super().__delattr__(name)
        saved[name] = {"parts": holders, "entry": mine is not _MISSING, "deleted": True}
        for part in holders:
            delattr(part, name)

    def _restore(self, name, value) -> bool:
        """Undo of a part-only patch / delete: each part gets back its own object. True when done."""
        rec = self.__dict__[_SAVED_KEY].get(name)
        if rec is None:
            return False
        held = rec["parts"]
        original = next(iter(held.values()), _MISSING)
        if rec.get("deleted"):
            if any(name in part.__dict__ for part in held):
                return False
        elif value is not _MISSING and value is not original:
            return False
        del self.__dict__[_SAVED_KEY][name]
        use_own = value is _MISSING or value is original
        for part, own in held.items():
            setattr(part, name, own if use_own else value)
        if rec.get("entry") and value is not _MISSING:
            super().__setattr__(name, value)
        return True


_MISSING = object()


def install_split_facade(entry_name: str, *part_names: str) -> None:
    """Turn module ``entry_name`` into a facade over ``part_names`` (already imported)."""
    entry = sys.modules[entry_name]
    entry.__dict__[_PARTS_KEY] = tuple(sys.modules[name] for name in part_names)
    entry.__dict__[_SAVED_KEY] = {}
    entry.__class__ = _SplitFacade
