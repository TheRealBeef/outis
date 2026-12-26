"""Home dashboard widgets, layout validation, weather cache."""
from __future__ import annotations

import re
import threading
import time
from typing import Any, Callable

from src.constants import (
    HOME_COMING_UP_DAYS,
    HOME_COMING_UP_DAYS_MAX,
    HOME_TASK_FILTER_ID_CHARS,
    HOME_WEATHER_CACHE_MAX,
    HOME_WEATHER_CACHE_SECONDS,
    HOME_WEATHER_ERROR_CACHE_SECONDS,
)

LAYOUT_VERSION = 1
SIZES = ("small", "large")
DETAILS = ("rows", "counts")
UNITS = ("metric", "imperial")
ROWS_MIN, ROWS_MAX = 1, 10
TODAY_DAYS_MAX = 7
CITY_MAX_CHARS = 100

_ROWS = ("int", 5, (ROWS_MIN, ROWS_MAX))
_DETAIL = ("choice", "rows", DETAILS)

WIDGETS: tuple[dict, ...] = (
    {"id": "needs_you", "label": "Needs you", "size": "large", "window": None,
     "opts": {"rows": _ROWS, "detail": _DETAIL}},
    {"id": "today", "label": "Today", "size": "large", "window": "tasks",
     "opts": {"rows": _ROWS, "detail": _DETAIL, "days": ("int", 1, (1, TODAY_DAYS_MAX))}},
    {"id": "coming_up", "label": "Coming up", "size": "small", "window": "tasks",
     "opts": {"rows": _ROWS, "detail": _DETAIL, "days": ("int", HOME_COMING_UP_DAYS, (1, HOME_COMING_UP_DAYS_MAX))}},
    {"id": "task_filter", "label": "Saved filter", "size": "small", "window": "tasks", "hidden": True,
     "opts": {"filter": ("text", "", HOME_TASK_FILTER_ID_CHARS), "rows": _ROWS, "detail": _DETAIL}},
    {"id": "running", "label": "Running", "size": "small", "window": "running",
     "opts": {"rows": _ROWS, "detail": _DETAIL}},
    {"id": "projects", "label": "Projects", "size": "small", "window": "projects",
     "opts": {"rows": _ROWS, "detail": _DETAIL}},
    {"id": "knowledge_new", "label": "New in knowledge", "size": "small", "window": None,
     "opts": {"detail": _DETAIL}},
    {"id": "mail", "label": "Mail", "size": "small", "window": "email",
     "opts": {"rows": ("int", 3, (ROWS_MIN, ROWS_MAX)), "detail": _DETAIL}},
    {"id": "automations", "label": "Automations", "size": "small", "window": "automations",
     "opts": {"rows": _ROWS, "detail": _DETAIL}},
    {"id": "recent_chats", "label": "Recent chats", "size": "small", "window": None,
     "opts": {"rows": _ROWS, "detail": _DETAIL}},
    {"id": "model_hosts", "label": "Model hosts", "size": "small", "window": None,
     "opts": {}},
    {"id": "weather", "label": "Weather", "size": "small", "window": None,
     "opts": {"city": ("text", "", CITY_MAX_CHARS), "units": ("choice", "metric", UNITS)}},
    {"id": "capture", "label": "Quick add", "size": "small", "window": None, "hidden": True,
     "opts": {}},
)
WIDGET_IDS = tuple(w["id"] for w in WIDGETS)
_BY_ID = {w["id"]: w for w in WIDGETS}
_LAYOUT_KEYS = {"v", "widgets", "phone"}
_WIDGET_KEYS = {"id", "size", "hidden", "opts"}
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def catalog() -> list[dict]:
    """Widget list for browser: ids, labels, sizes, option specs."""
    out = []
    for w in WIDGETS:
        opts = {}
        for name, (kind, default, bound) in w["opts"].items():
            spec: dict[str, Any] = {"kind": kind, "default": default}
            if kind == "int":
                spec["min"], spec["max"] = bound
            elif kind == "choice":
                spec["choices"] = list(bound)
            else:
                spec["max_chars"] = bound
            opts[name] = spec
        out.append({"id": w["id"], "label": w["label"], "size": w["size"], "sizes": list(SIZES),
                    "window": w["window"], "hidden": bool(w.get("hidden")), "opts": opts})
    return out


def _default_opts(widget_id: str) -> dict:
    return {name: spec[1] for name, spec in _BY_ID[widget_id]["opts"].items()}


def _default_widget(widget_id: str) -> dict:
    return {"id": widget_id, "size": _BY_ID[widget_id]["size"], "hidden": bool(_BY_ID[widget_id].get("hidden")),
            "opts": _default_opts(widget_id)}


def default_layout() -> dict:
    return {"v": LAYOUT_VERSION, "widgets": [_default_widget(i) for i in WIDGET_IDS], "phone": None}


def _opt_value(widget_id: str, name: str, value: Any) -> Any:
    kind, _default, bound = _BY_ID[widget_id]["opts"][name]
    if kind == "int":
        if isinstance(value, bool) or not isinstance(value, int) or not bound[0] <= value <= bound[1]:
            raise ValueError(f"{widget_id}.{name} must be a whole number {bound[0]}-{bound[1]}")
        return value
    if kind == "choice":
        if value not in bound:
            raise ValueError(f"{widget_id}.{name} must be one of {', '.join(bound)}")
        return value
    if not isinstance(value, str):
        raise ValueError(f"{widget_id}.{name} must be text")
    text = " ".join(value.split())
    if len(text) > bound or _CONTROL.search(value.replace("\n", " ").replace("\t", " ")):
        raise ValueError(f"{widget_id}.{name} must be at most {bound} plain characters")
    return text


def _widget(entry: Any) -> dict:
    if not isinstance(entry, dict):
        raise ValueError("each widget must be an object")
    extra = set(entry) - _WIDGET_KEYS
    if extra:
        raise ValueError(f"unknown widget field(s): {', '.join(sorted(map(str, extra)))}")
    widget_id = entry.get("id")
    if widget_id not in _BY_ID:
        raise ValueError(f"unknown widget id {widget_id!r}")
    size = entry.get("size", _BY_ID[widget_id]["size"])
    if size not in SIZES:
        raise ValueError(f"{widget_id}.size must be one of {', '.join(SIZES)}")
    hidden = entry.get("hidden", bool(_BY_ID[widget_id].get("hidden")))
    if not isinstance(hidden, bool):
        raise ValueError(f"{widget_id}.hidden must be true or false")
    raw_opts = entry.get("opts", {})
    if raw_opts is None:
        raw_opts = {}
    if not isinstance(raw_opts, dict):
        raise ValueError(f"{widget_id}.opts must be an object")
    allowed = _BY_ID[widget_id]["opts"]
    unknown = set(raw_opts) - set(allowed)
    if unknown:
        raise ValueError(f"unknown {widget_id} option(s): {', '.join(sorted(map(str, unknown)))}")
    opts = _default_opts(widget_id)
    for name, value in raw_opts.items():
        opts[name] = _opt_value(widget_id, name, value)
    return {"id": widget_id, "size": size, "hidden": hidden, "opts": opts}


def normalize_layout(value: Any) -> dict:
    """Browser layout -> stored form. ValueError (safe to show) outside catalogue."""
    if not isinstance(value, dict):
        raise ValueError("home_dashboard must be an object")
    extra = set(value) - _LAYOUT_KEYS
    if extra:
        raise ValueError(f"unknown field(s): {', '.join(sorted(map(str, extra)))}")
    if value.get("v", LAYOUT_VERSION) != LAYOUT_VERSION:
        raise ValueError(f"unsupported layout version (expected {LAYOUT_VERSION})")
    raw = value.get("widgets", [])
    if not isinstance(raw, list) or len(raw) > len(WIDGETS):
        raise ValueError(f"widgets must be a list of at most {len(WIDGETS)} entries")
    widgets, seen = [], set()
    for entry in raw:
        widget = _widget(entry)
        if widget["id"] in seen:
            raise ValueError(f"widget {widget['id']!r} listed twice")
        seen.add(widget["id"])
        widgets.append(widget)
    widgets += [_default_widget(i) for i in WIDGET_IDS if i not in seen]
    phone = value.get("phone")
    if phone is not None:
        if not isinstance(phone, list) or len(phone) > len(WIDGETS):
            raise ValueError(f"phone must be null or a list of at most {len(WIDGETS)} widget ids")
        if any(i not in _BY_ID for i in phone):
            raise ValueError("phone lists an unknown widget id")
        if len(set(phone)) != len(phone):
            raise ValueError("phone lists a widget twice")
        phone = list(phone) + [i for i in (w["id"] for w in widgets) if i not in phone]
    return {"v": LAYOUT_VERSION, "widgets": widgets, "phone": phone}


def stored_layout(value: Any) -> dict:
    if value is None:
        return default_layout()
    if isinstance(value, dict):
        value = dict(value)
        if isinstance(value.get("widgets"), list):
            value["widgets"] = [w for w in value["widgets"] if not isinstance(w, dict) or w.get("id") in _BY_ID]
        if isinstance(value.get("phone"), list):
            value["phone"] = [i for i in value["phone"] if i in _BY_ID]
    try:
        return normalize_layout(value)
    except ValueError:
        return default_layout()


def widget_opts(layout: dict, widget_id: str) -> dict:
    for widget in layout.get("widgets", []):
        if widget.get("id") == widget_id:
            return dict(widget.get("opts") or {})
    return _default_opts(widget_id)


# ── weather ───────────────────────────────────────────────────────────────

WMO_LABELS = {
    0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Rime fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Light showers", 81: "Showers", 82: "Heavy showers", 85: "Snow showers", 86: "Snow showers",
    95: "Thunderstorm", 96: "Thunderstorm, hail", 99: "Thunderstorm, hail",
}


def weather_label(code: Any) -> str:
    try:
        return WMO_LABELS.get(int(code), "")
    except (TypeError, ValueError):
        return ""


def _at(seq: Any, index: int) -> Any:
    return seq[index] if isinstance(seq, list) and index < len(seq) else None


def compact_forecast(data: dict) -> dict:
    """fetch_forecast answer -> widget data."""
    current = data.get("current") or {}
    cu = data.get("current_units") or {}
    daily = data.get("daily") or {}
    du = data.get("daily_units") or {}
    days = []
    for i, day in enumerate(daily.get("time") or []):
        code = _at(daily.get("weather_code"), i)
        days.append({"date": day, "max": _at(daily.get("temperature_2m_max"), i),
                     "min": _at(daily.get("temperature_2m_min"), i),
                     "precip_chance": _at(daily.get("precipitation_probability_max"), i),
                     "code": code, "label": weather_label(code)})
    return {
        "location": data.get("location") or "",
        "timezone": data.get("timezone"),
        "current": {
            "time": current.get("time"),
            "temperature": current.get("temperature_2m"),
            "humidity": current.get("relative_humidity_2m"),
            "precipitation": current.get("precipitation"),
            "wind": current.get("wind_speed_10m"),
            "code": current.get("weather_code"),
            "label": weather_label(current.get("weather_code")),
        },
        "units": {"temperature": cu.get("temperature_2m") or du.get("temperature_2m_max") or "",
                  "wind": cu.get("wind_speed_10m") or "", "precipitation": cu.get("precipitation") or "",
                  "humidity": cu.get("relative_humidity_2m") or "%"},
        "days": days,
        "provider": data.get("provider") or "Open-Meteo",
    }


class WeatherCache:
    """Owner-scoped weather cache per (owner, city, units)."""

    def __init__(self, fetch: Callable[[str, str], dict], *, clock: Callable[[], float] = time.time):
        self._fetch = fetch
        self._clock = clock
        self._lock = threading.Lock()
        self._entries: dict[tuple, tuple[float, dict]] = {}
        self._key_locks: dict[tuple, threading.Lock] = {}

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._key_locks.clear()

    def _fresh(self, key: tuple) -> dict | None:
        hit = self._entries.get(key)
        if hit is None:
            return None
        stamp, answer = hit
        ttl = HOME_WEATHER_ERROR_CACHE_SECONDS if answer.get("error") else HOME_WEATHER_CACHE_SECONDS
        return answer if self._clock() - stamp < ttl else None

    def get(self, owner: str, city: str, units: str) -> dict:
        key = (owner or "", city.casefold(), units)
        with self._lock:
            answer = self._fresh(key)
            if answer is not None:
                return {**answer, "cached": True}
            key_lock = self._key_locks.setdefault(key, threading.Lock())
        with key_lock:
            with self._lock:
                answer = self._fresh(key)
                if answer is not None:
                    return {**answer, "cached": True}
            now = self._clock()
            try:
                answer = {"weather": compact_forecast(self._fetch(city, units))}
            except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
                answer = {"error": f"Weather lookup failed: {exc}"}
            except LookupError as exc:
                answer = {"error": str(exc)}
            except Exception as exc:  # noqa: BLE001  # never 500 dashboard
                answer = {"error": f"Weather lookup failed: {exc}"}
            answer["fetched_at"] = int(now)
            with self._lock:
                self._entries[key] = (now, answer)
                if len(self._entries) > HOME_WEATHER_CACHE_MAX:
                    for old in sorted(self._entries, key=lambda k: self._entries[k][0])[
                            :len(self._entries) - HOME_WEATHER_CACHE_MAX]:
                        self._entries.pop(old, None)
                        self._key_locks.pop(old, None)
            return {**answer, "cached": False}


def _fetch_forecast(city: str, units: str) -> dict:
    from src.tools.impl.weather_tools import fetch_forecast
    return fetch_forecast(city, units=units)


WEATHER_CACHE = WeatherCache(_fetch_forecast)
