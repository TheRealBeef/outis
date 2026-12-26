"""Save / restore import state: ``sys.modules`` and parent-package attributes."""

import sys
import types
from contextlib import contextmanager

_ABSENT = object()


def _save_one(dotted_name):
    saved_mod = sys.modules.get(dotted_name, _ABSENT)
    pkg_name, _, attr = dotted_name.rpartition(".")
    pkg = sys.modules.get(pkg_name)
    saved_attr = getattr(pkg, attr, _ABSENT) if pkg is not None else _ABSENT
    return saved_mod, saved_attr


def _restore_parent_attr(dotted_name, saved_attr):
    pkg_name, _, attr = dotted_name.rpartition(".")
    pkg = sys.modules.get(pkg_name)
    if pkg is None:
        return
    if saved_attr is _ABSENT:
        if hasattr(pkg, attr):
            delattr(pkg, attr)
    else:
        setattr(pkg, attr, saved_attr)


def _restore_one(dotted_name, saved_mod, saved_attr):
    if saved_mod is _ABSENT:
        sys.modules.pop(dotted_name, None)
    else:
        sys.modules[dotted_name] = saved_mod
    _restore_parent_attr(dotted_name, saved_attr)


def clear_module(dotted_name):
    """Remove a module from sys.modules and its parent-package attribute."""
    _restore_one(dotted_name, _ABSENT, _ABSENT)


def clear_fake_database_modules():
    """Evict stubbed ``core.database`` (no ``__file__``); real one untouched."""
    parent = sys.modules.get("core")
    attr = getattr(parent, "database", None) if parent is not None else None
    mod = sys.modules.get("core.database") or attr
    if mod is None or isinstance(getattr(mod, "__file__", None), str):
        return
    sys.modules.pop("core.database", None)
    if parent is not None and attr is mod:
        delattr(parent, "database")


def clear_fake_endpoint_resolver_modules(*extra_modules):
    """Evict stubbed ``src.models.endpoints`` plus ``src.models.routes.models`` and ``extra_modules``."""
    parent = sys.modules.get("src")
    attr = getattr(parent, "endpoint_resolver", None) if parent is not None else None
    mod = sys.modules.get("src.models.endpoints") or attr
    if mod is None or getattr(mod, "__file__", None):
        return
    sys.modules.pop("src.models.endpoints", None)
    if parent is not None and attr is mod:
        delattr(parent, "endpoint_resolver")
    clear_module("src.models.routes.models")
    for name in extra_modules:
        clear_module(name)


@contextmanager
def preserve_import_state(*module_names):
    """Restore named modules on exit: sys.modules first, then parent attributes."""
    saved = {name: _save_one(name) for name in module_names}
    try:
        yield
    finally:
        for name, (saved_mod, _) in saved.items():
            if saved_mod is _ABSENT:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = saved_mod
        for name, (_, saved_attr) in saved.items():
            _restore_parent_attr(name, saved_attr)


# prefixes where a leaked stub breaks imports
_GUARDED_PREFIXES = ("src.", "core.")


def bare_module_stubs():
    """``src.*``/``core.*`` names bound to a bare ModuleType without ``__file__``."""
    found = set()
    for name, mod in list(sys.modules.items()):
        if not name.startswith(_GUARDED_PREFIXES):
            continue
        if type(mod) is not types.ModuleType:
            continue
        if getattr(mod, "__file__", None):
            continue
        found.add(name)
    return found


def forget_modules(monkeypatch, *module_names):
    """Drop modules (and parent attributes) for one test; next import is fresh, monkeypatch restores."""
    for name in module_names:
        monkeypatch.setitem(sys.modules, name, None)
        del sys.modules[name]
        pkg_name, _, attr = name.rpartition(".")
        pkg = sys.modules.get(pkg_name)
        if pkg is not None:
            monkeypatch.delattr(pkg, attr, raising=False)


def fresh_core_auth(monkeypatch, *also_forget):
    """Freshly imported ``core.auth`` with fake hashing; import state restored after the test.

    ``also_forget``: modules bound to core.auth (e.g. ``src.app.routes.auth``) re-imported fresh too.
    """
    import importlib

    forget_modules(monkeypatch, "core.auth", *also_forget)
    auth_mod = importlib.import_module("core.auth")
    monkeypatch.setattr(auth_mod, "_hash_password", lambda password: f"hash:{password}")
    monkeypatch.setattr(auth_mod, "_verify_password", lambda password, hashed: hashed == f"hash:{password}")
    return auth_mod
