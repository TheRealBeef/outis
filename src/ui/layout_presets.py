"""``layout_presets`` pref bounds; entries opaque."""
import json
import re

from src.constants import (
    LAYOUT_PRESET_IDS,
    LAYOUT_PRESET_NAME_MAX,
    LAYOUT_PRESETS_MAX,
    LAYOUT_PRESETS_MAX_BYTES,
    LAYOUT_SIZE_CLASSES,
)

_ID = re.compile(r"^u-[a-z0-9]{4,24}$")
_STATE_KEYS = ("layout", "arrangement")


def _state(entry: dict) -> dict:
    return {key: entry[key] for key in _STATE_KEYS if isinstance(entry.get(key), dict)}


def normalize_store(value):
    """Stored pref for ``value``; ValueError if invalid or too big."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("layout_presets must be an object")
    if len(json.dumps(value, separators=(",", ":"))) > LAYOUT_PRESETS_MAX_BYTES:
        raise ValueError("Saved layouts are too large; delete some first.")
    raw_saved = value.get("saved") or []
    if not isinstance(raw_saved, list):
        raise ValueError("saved must be a list")
    if len(raw_saved) > LAYOUT_PRESETS_MAX:
        raise ValueError(f"At most {LAYOUT_PRESETS_MAX} saved layouts.")
    saved, ids, names = [], set(), set()
    for entry in raw_saved:
        if not isinstance(entry, dict):
            raise ValueError("each saved layout must be an object")
        name = " ".join(str(entry.get("name") or "").split())
        pid = entry.get("id")
        if not name or len(name) > LAYOUT_PRESET_NAME_MAX:
            raise ValueError(f"A layout name is 1 to {LAYOUT_PRESET_NAME_MAX} characters.")
        if not isinstance(pid, str) or not _ID.match(pid) or pid in ids or name.lower() in names:
            raise ValueError("Saved layouts need unique ids and names.")
        ids.add(pid)
        names.add(name.lower())
        at = entry.get("at")
        saved.append({"id": pid, "name": name, "at": at if isinstance(at, (int, float)) else 0, **_state(entry)})
    by_size = {}
    raw_by = value.get("bySize") or {}
    if not isinstance(raw_by, dict):
        raise ValueError("bySize must be an object")
    for cls, entry in raw_by.items():
        if cls not in LAYOUT_SIZE_CLASSES or not isinstance(entry, dict) or not isinstance(entry.get("state"), dict):
            continue
        active = entry.get("active")
        by_size[cls] = {"state": _state(entry["state"]), "active": active if isinstance(active, str) else None}
    active = value.get("active")
    if not (isinstance(active, str) and (active in LAYOUT_PRESET_IDS or active in ids)):
        active = None
    last = value.get("lastSize")
    return {
        "v": 1,
        "active": active,
        "saved": saved,
        "perSize": value.get("perSize") is True,
        "bySize": by_size,
        "lastSize": last if last in LAYOUT_SIZE_CLASSES else None,
    }


def saved_names(value) -> list[str]:
    """Saved layout names (for ui_control set_layout)."""
    if not isinstance(value, dict) or not isinstance(value.get("saved"), list):
        return []
    return [e["name"] for e in value["saved"] if isinstance(e, dict) and isinstance(e.get("name"), str)]
