"""Shared start for the plain room extras (indoor_tree, snake_plant, glazed_door, office_window, strip_light, globe_lamp)."""
from __future__ import annotations

from outis_anim import Rig
from _fixture import LINE_W


def by(style, rounded, simple, professional):
    return {"rounded": rounded, "simple": simple, "professional": professional}[style]


def start(meta, style, colours, text):
    r = Rig(meta["name"].capitalize(), "object", line={"colour": "$line", "width": LINE_W[style]}, colours=colours[style])
    r.asset(style=style, **{"group": "objects", "subgroup": "household", "kind": "object", "template": "object_rigid",
                            "drawn": "front", "tier": 2, **meta})
    r.data["description"] = f"{style.capitalize()} {text}"
    r.view("front", {})
    r.part("body", [0.0, 0.0], std="body", z=0)
    return r
