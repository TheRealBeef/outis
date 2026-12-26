"""Per-user prefs API, JSON-file backed."""
import json
import threading
from typing import Optional
from fastapi import APIRouter, HTTPException, Request
from core.atomic_io import atomic_write_json
from core.deps import get_current_user
from src.constants import (
    APP_PREF_VALUE_MAX_BYTES, APP_SYNC_PREF_TYPES,
    HOME_DASHBOARD_PREF_KEY, KEYBINDS_PREF_KEY, LAYOUT_PRESETS_PREF_KEY, TRUST_BADGE_PREF_KEY, USER_PREFS_FILE,
    WEB_TOGGLE_PREF_KEY,
    WEB_VIEW_PREF_KEY, GRAPH_VIEWS_PREF_KEY, SPEECH_PREF_KEY, WIKI_STARRED_PREF_KEY, WIKI_STARRED_MAX,
    WIKI_TREE_SORT_PREF_KEY, WIKI_TREE_SORTS,
    PROJECT_BOARD_VIEWS_PREF_KEY,
)

PREFS_FILE = USER_PREFS_FILE
PREFS_LOCK = threading.RLock()

# browser-owned keys only; server-owned keys never exposed.
USER_EDITABLE_PREF_KEYS = frozenset({
    WEB_TOGGLE_PREF_KEY,
    "theme", "custom-themes",
    "window_layout",
    "memory_enabled", "skills_enabled",
    "auto_memory", "auto_skills", "auto_approve_skills",
    HOME_DASHBOARD_PREF_KEY,
    LAYOUT_PRESETS_PREF_KEY,
    KEYBINDS_PREF_KEY,
    TRUST_BADGE_PREF_KEY,
    *APP_SYNC_PREF_TYPES,
    WEB_VIEW_PREF_KEY,
    GRAPH_VIEWS_PREF_KEY,
    SPEECH_PREF_KEY,
    WIKI_STARRED_PREF_KEY,
    WIKI_TREE_SORT_PREF_KEY,
    PROJECT_BOARD_VIEWS_PREF_KEY,
})
_JSON_TYPES = {"str": str, "list": list, "dict": dict, "int": int}


def _validated(key: str, value):
    """server-side schema checks; null resets."""
    if key == HOME_DASHBOARD_PREF_KEY and value is not None:
        from src.ui.home_dashboard import normalize_layout
        try:
            return normalize_layout(value)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    if key == LAYOUT_PRESETS_PREF_KEY:
        from src.ui.layout_presets import normalize_store
        try:
            return normalize_store(value)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    if key == KEYBINDS_PREF_KEY:
        if value is None:
            return {}
        from src.settings.schema import keybinds_value
        try:
            return keybinds_value(value)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    if key == TRUST_BADGE_PREF_KEY:
        return value is True
    if key == GRAPH_VIEWS_PREF_KEY:
        from src.settings.graph_views import normalize_views
        try:
            return normalize_views(value)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    if key == PROJECT_BOARD_VIEWS_PREF_KEY:
        from src.projects.nav import normalize_views
        try:
            return normalize_views(value)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    if key == WIKI_STARRED_PREF_KEY:
        if value is None:
            return []
        if not isinstance(value, list) or not all(isinstance(v, str) and 0 < len(v) <= 64 for v in value):
            raise HTTPException(status_code=422, detail="wiki_starred must be a list of page ids")
        return list(dict.fromkeys(value))[:WIKI_STARRED_MAX]
    if key == WIKI_TREE_SORT_PREF_KEY:
        if value is None:
            return WIKI_TREE_SORTS[0]
        if value not in WIKI_TREE_SORTS:
            raise HTTPException(status_code=422, detail=f"wiki_tree_sort is one of {', '.join(WIKI_TREE_SORTS)}")
        return value
    if key == WEB_VIEW_PREF_KEY:
        from src.ui.web_view_prefs import validate_patch
        try:
            return validate_patch(value)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    if key in APP_SYNC_PREF_TYPES and value is not None:
        kinds = APP_SYNC_PREF_TYPES[key]
        if isinstance(value, bool) or not isinstance(value, tuple(_JSON_TYPES[k] for k in kinds)):
            raise HTTPException(status_code=422, detail=f"{key} must be a {' or '.join(kinds)}")
        if len(json.dumps(value)) > APP_PREF_VALUE_MAX_BYTES:
            raise HTTPException(status_code=422, detail=f"{key} is too large")
        if key == "calendar_week_start" and value not in ("mon", "sun"):
            raise HTTPException(status_code=422, detail="calendar_week_start must be mon or sun")
        return value
    if key == SPEECH_PREF_KEY:
        from src.settings.speech_pref import clean_pref
        try:
            return clean_pref(value)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    return value


def _editable_key(key: str) -> str:
    if key not in USER_EDITABLE_PREF_KEYS:
        raise HTTPException(status_code=404, detail="Unknown preference")
    return key


def _load():
    try:
        with open(PREFS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save(prefs):
    atomic_write_json(PREFS_FILE, prefs, indent=2)


def _load_for_user(user: Optional[str] = None) -> dict:
    all_prefs = _load()
    users = all_prefs.get("_users")
    if isinstance(users, dict):
        if user is None:
            prefs = next(iter(users.values()), {})
            return dict(prefs) if isinstance(prefs, dict) else {}
        prefs = users.get(user, {})
        return dict(prefs) if isinstance(prefs, dict) else {}
    # Flat store = single-user only; never copied to named user.
    return dict(all_prefs) if user is None else {}


def _save_for_user(user: Optional[str], prefs: dict):
    all_prefs = _load()
    if user is None:
        users = all_prefs.get("_users")
        if isinstance(users, dict):
            first_key = next(iter(users), None)
            if first_key is not None:
                users[first_key] = prefs
                _save(all_prefs)
                return
        _save(prefs)
        return
    if not isinstance(all_prefs.get("_users"), dict):
        all_prefs = dict(all_prefs)
        all_prefs["_users"] = {}
    all_prefs["_users"][user] = prefs
    _save(all_prefs)


def setup_prefs_routes():
    router = APIRouter(prefix="/api/prefs", tags=["preferences"])

    @router.get("")
    async def get_all_prefs(request: Request):
        user = get_current_user(request)
        prefs = _load_for_user(user)
        return {k: v for k, v in prefs.items() if k in USER_EDITABLE_PREF_KEYS}

    @router.get("/{key}")
    async def get_pref(request: Request, key: str):
        _editable_key(key)
        user = get_current_user(request)
        prefs = _load_for_user(user)
        return {"key": key, "value": prefs.get(key)}

    @router.put("/{key}")
    async def set_pref(request: Request, key: str, body: dict):
        _editable_key(key)
        user = get_current_user(request)
        value = _validated(key, body.get("value"))
        with PREFS_LOCK:
            prefs = _load_for_user(user)
            if key == WEB_VIEW_PREF_KEY:
                from src.ui.web_view_prefs import merge
                try:
                    value = merge(prefs.get(key), value)
                except ValueError as exc:
                    raise HTTPException(status_code=422, detail=str(exc))
            prefs[key] = value
            _save_for_user(user, prefs)
        return {"key": key, "value": prefs[key]}

    return router
