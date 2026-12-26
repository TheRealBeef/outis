#!/usr/bin/env python3
"""Keep every standard joint of the kind template + body plan (assets.standard_joints) on a builder rig, so
every clip finds the same skeleton. A part the drawing hardly shows gets an empty drawing at the joint it
stands for:

- neck: at the head's joint, between the head and its parent (head turns stay as drawn; a neck channel now turns
  the head too);
- ear_l / ear_r: at the other ear's joint, behind (far) or in front (near) of it.

Other missing standard joints are left for the asset check to name. Builders call fill(data) through
``_faces.add`` (and outis_cow.py). Idempotent.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.gallery.visuals import assets as AS  # noqa: E402


def _empty(pid: str, parent: str, joint, z: float) -> dict:
    return {"id": pid, "std": pid, "parent": parent, "joint": [float(joint[0]), float(joint[1])], "z": z,
            "shapes": [], "swaps": {}}


def fill(data: dict) -> list:
    """Add the missing standard joints the recipes above know; returns the ids added."""
    parts = data["parts"]
    by = {(p.get("std") or p["id"]): p for p in parts}
    want = AS.standard_joints(dict(data))
    added = []
    head = by.get("head")
    if "neck" in want and "neck" not in by and head is not None and head.get("parent"):
        neck = _empty("neck", head["parent"], head["joint"], (head.get("z") or 0) - 1)
        parts.insert(parts.index(head), neck)
        head["parent"] = "neck"
        added.append("neck")
    for side, other, dz in (("ear_l", "ear_r", -5), ("ear_r", "ear_l", 5)):
        o = by.get(other)
        if side in want and side not in by and o is not None:
            parts.insert(parts.index(o) + (0 if dz < 0 else 1),
                         _empty(side, o.get("parent") or "head", o["joint"], (o.get("z") or 0) + dz))
            added.append(side)
    return added
