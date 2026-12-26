"""Graph map saved views (pref ``graph_views``): {graph: [{name, view}]}."""
from __future__ import annotations

import json
from typing import Any

from src.constants import GRAPH_VIEW_GRAPHS, GRAPH_VIEW_MAX_BYTES, GRAPH_VIEW_NAME_MAX_CHARS, GRAPH_VIEWS_MAX

VIEW_KEYS = {
    "link": (int, float), "repel": (int, float), "center": (int, float), "labels": (int, float),
    "nodeSize": (int, float), "linkWidth": (int, float), "arrows": (bool,), "tagNodes": (bool,),
    "query": (str,), "hidden": (list,), "groups": (list,),
}


def _view(raw: Any) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("a view must be an object")
    out = {}
    for key, value in raw.items():
        kinds = VIEW_KEYS.get(key)
        if kinds is None:
            raise ValueError(f"unknown view setting: {key}")
        if isinstance(value, bool) and bool not in kinds or not isinstance(value, kinds):
            raise ValueError(f"{key} has the wrong type")
        out[key] = value
    for g in out.get("groups", []):
        if not isinstance(g, dict) or not isinstance(g.get("query"), str) or not isinstance(g.get("color"), str):
            raise ValueError("groups are {query, color} pairs")
        if not g["color"].startswith("--"):
            raise ValueError("group colours are theme tokens")
    if len(json.dumps(out)) > GRAPH_VIEW_MAX_BYTES:
        raise ValueError("view is too large")
    return out


def normalize_views(value: Any):
    """Checked store; None clears. ValueError names the problem."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("graph_views must be an object")
    out = {}
    for graph, views in value.items():
        if graph not in GRAPH_VIEW_GRAPHS:
            raise ValueError(f"unknown graph: {graph}")
        if not isinstance(views, list) or len(views) > GRAPH_VIEWS_MAX:
            raise ValueError(f"at most {GRAPH_VIEWS_MAX} views per graph")
        seen, rows = set(), []
        for v in views:
            name = " ".join(str((v or {}).get("name") or "").split())[:GRAPH_VIEW_NAME_MAX_CHARS] if isinstance(v, dict) else ""
            if not name:
                raise ValueError("a view needs a name")
            if name.lower() in seen:
                raise ValueError(f"two views are called {name}")
            seen.add(name.lower())
            rows.append({"name": name, "view": _view(v.get("view"))})
        out[graph] = rows
    return out
