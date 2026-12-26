"""``settings_values``: real settings store on a temp ``settings.json``.

    values = settings_values(monkeypatch, tmp_path, automation_timezone="Europe/Berlin")
    values["lookout_mode"] = "off"        # written through, caches invalidated

Unlike patching ``get_setting`` / ``load_settings`` with a lambda, unset keys
read ``DEFAULT_SETTINGS`` (as in the app), every module sees the same store
(no import-bound fakes left behind), and ``save_settings`` / ``update_settings``
write the same file. Not for tests of the store's own file handling.
"""

from __future__ import annotations

import json
import os
from collections.abc import MutableMapping


class SettingsValues(MutableMapping):
    """Saved settings (not defaults); each change rewrites the file."""

    def __init__(self, path):
        self.path = str(path)

    def _read(self):
        try:
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data):
        from src.settings import store
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
        os.replace(tmp, self.path)
        store._invalidate_caches()

    def __getitem__(self, key):
        return self._read()[key]

    def __setitem__(self, key, value):
        self.update({key: value})

    def __delitem__(self, key):
        data = self._read()
        del data[key]
        self._write(data)

    def __iter__(self):
        return iter(self._read())

    def __len__(self):
        return len(self._read())

    def update(self, other=(), **kw):
        data = self._read()
        data.update(dict(other, **kw))
        self._write(data)

    def effective(self, key, default=None):
        """What ``get_setting`` returns (saved, else DEFAULT_SETTINGS, else ``default``)."""
        from src.settings.store import get_setting
        return get_setting(key, default)


def settings_values(monkeypatch, tmp_path, **values) -> SettingsValues:
    """Point the store (and ``src.constants.SETTINGS_FILE``) at ``tmp_path`` and save ``values``."""
    from src import constants
    from src.settings import store
    path = os.path.join(str(tmp_path), "settings.json")
    monkeypatch.setattr(store, "SETTINGS_FILE", path)
    monkeypatch.setattr(constants, "SETTINGS_FILE", path)
    monkeypatch.setattr(store, "_settings_cache", None)
    handle = SettingsValues(path)
    handle._write(dict(values))
    return handle
