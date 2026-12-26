"""clean-clipart inner lines for living professional assets, builder side.

Superseded: the renderer does this itself (render ``inner_edges: colour``, set for people and animals by the
professional style sheet; ``rig_render.colour_edges``). The pilot builders still call this, which bakes the
same lines and ``inner_lines`` 0 into their packs; new builders need nothing.

The professional sheet's ``inner_lines`` gives EVERY outlined shape a thin edge, so overlapping parts of one
outline group (haunch on hips, leg segments, tail_1 / tail_2, an arm root on the torso) read as jointed
panels. Until the renderer learns the rule, a builder calls ``clean_inner_lines(raw)``:

- ``render.inner_lines`` 0 on the asset: seams inside an outline group vanish; the group silhouettes stay.
- a thin line (style inner share x outline width; colour = the auto outline tone of the darker of the two fills,
  as the silhouette's, so a cream muzzle on orange fur gets a dark orange-brown edge, not grey) round each
  outlined shape whose colour slot differs from the one it lies on (the part's first shape; for a part's first shape, its parent's when both share
  an outline group): muzzle, inner ear, belly / bib patch, sock, hand on sleeve. Same slot (``$fur`` on
  ``$fur.shade``) or the same colour (black cat: belly = fur) = a seam: no line. Shapes drawn ``stroke: "none"``
  (gloss, eyes, nose, stripes) stay borderless, except fills in ``features`` (the builder's feature slots, e.g.
  belly / inner): those always get the edge, so every item edges its muzzle / inner ear the same way.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


def _slot(fill: Any) -> Optional[str]:
    """Base colour slot of a fill ("$fur.shade" -> "fur"; a hex stays itself)."""
    if not isinstance(fill, str):
        return None
    return fill[1:].split(".")[0] if fill.startswith("$") else fill.lower()


def _outlined(sh: Dict[str, Any], features: tuple = ()) -> bool:
    return (sh.get("shape") != "line" and (sh.get("stroke") != "none" or _slot(sh.get("fill")) in features)
            and sh.get("fill") not in (None, "none") and sh.get("opacity") is None)


def _base_fill(shapes: List[Dict[str, Any]]) -> Optional[str]:
    """Fill of a drawing's first filled shape (what later shapes lie on)."""
    return next((s.get("fill") for s in shapes if s.get("shape") != "line"), None)


def clean_inner_lines(raw: Dict[str, Any], features: tuple = ()) -> Dict[str, Any]:
    """Drop inner lines on seams, keep them on colour edges (see module doc). Mutates and returns ``raw``."""
    from src.gallery.visuals import rig_render as RR
    from src.gallery.visuals import rigs as R
    from src.gallery.visuals.asset_styles import render_defaults
    meta = raw.get("asset") or {}
    share = float(render_defaults(meta.get("style"), meta.get("kind")).get("inner_lines") or 0.0)
    if share <= 0:
        return raw
    rig, _errs = R.validate_rig(raw)
    if rig is None:
        return raw
    _c, ow = RR.outline_of(rig, RR.options(rig), None, RR.asset_size(rig))
    width = round(ow * share, 3)
    raw.setdefault("render", {})["inner_lines"] = 0
    if width <= 0:
        return raw
    groups = RR.silhouette_groups(rig)
    by_id = {p["id"]: p for p in raw["parts"]}
    opts = RR.options(rig)

    def edge_colour(a: Any, b: Any) -> str:
        """Auto outline tone of the darker fill (the silhouette's rule)."""
        cols = [c for c in (RR.resolve(rig, f, None, opts) for f in (a, b)) if RR._hex(c)]
        if not cols:
            return "$line"
        if len(cols) == 2 and cols[0].lower() == cols[1].lower():
            return ""
        if opts.get("outline_colour") not in (None, RR.AUTO_OUTLINE):
            return str(opts["outline_colour"])
        dark = min(cols, key=lambda c: sum(RR.hex_rgb(c)))
        return RR.auto_outline(dark, "$line")

    def drawing_of(part: Dict[str, Any], swap: Optional[str]) -> List[Dict[str, Any]]:
        if swap and swap in (part.get("swaps") or {}):
            return part["swaps"][swap].get("shapes") or []
        return part.get("shapes") or []

    for p in raw["parts"]:
        parent = by_id.get(p.get("parent"))
        shared = parent is not None and groups.get(p["id"]) == groups.get(parent["id"])
        for swap in [None] + list(p.get("swaps") or {}):
            shapes = drawing_of(p, swap)
            gfill = _base_fill(drawing_of(parent, swap)) if shared else None
            out: List[Dict[str, Any]] = []
            for k, sh in enumerate(shapes):
                out.append(sh)
                if not _outlined(sh, features):
                    continue
                under = gfill if k == 0 else _base_fill(shapes)
                if under is None or _slot(sh.get("fill")) == _slot(under):
                    continue
                colour = edge_colour(sh.get("fill"), under)
                if not colour:
                    continue
                for pts, closed in R.shape_points(sh):
                    if closed and len(pts) >= 3:
                        out.append({"shape": "line", "points": [[round(x, 2), round(y, 2)] for x, y in
                                                                  list(pts) + [pts[0]]],
                                    "stroke": colour, "width": width, "smooth": False})
            shapes[:] = out
    return raw
