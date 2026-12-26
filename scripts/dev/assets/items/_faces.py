#!/usr/bin/env python3
"""The face contract's drawings on a pack character / creature, from its OWN drawn face.

Per view (the drawn view and every view the rig has): the eye part's open drawing -> closed (kept when drawn) /
half / happy / wide / angry / sad (the same shapes under a lid or scaled: each style's eye kit stays its own);
a brow part (plain drawing empty, so the rest look is unchanged) with raised / frown / sad; the mouth part
(an existing mouth part, a mouth line moved out of the head drawing, else one under the nose) with smile / grin /
frown / open / o + visemes e / u / mbp (the rest map); a bird's beak (its jaw) opens. Idempotent.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.gallery.visuals import face_rig as FR  # noqa: E402

MOUTH_STROKES = ("$mouth", "$line", "$fur.shade", "$eye")


def _key(name: str, view: str) -> str:
    return f"{name}@{view}" if view else name


def _shapes(part, name):
    if not name:
        return part.get("shapes") or []
    return ((part.get("swaps") or {}).get(name) or {}).get("shapes") or []


def _set(part, name, shapes):
    if not name:
        part["shapes"] = shapes
    else:
        part.setdefault("swaps", {})[name] = {"shapes": shapes}


def _views(data):
    """[(view, the drawing name each part shows in it: part id -> name)]; "" = the drawn view."""
    out = [("", {})]
    for v, ps in (data.get("views") or {}).items():
        out.append((v, {pid: (pr or {}).get("swap") or "" for pid, pr in ps.items()}))
    return out


def _bbox(shapes):
    return FR._bbox(shapes) if shapes else None


def _curved(pts):
    if len(pts) < 3:
        return False
    (ax, ay), (bx, by) = pts[0], pts[-1]
    L = max(1e-6, ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5)
    dev = max(abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / L for x, y in pts[1:-1])
    return dev / L > 0.15


def _standard():
    """items/_standard.py, loaded by path (this file may be imported without items/ on sys.path)."""
    import importlib.util
    name = "_outis_items_standard"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                         "_standard.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sys.modules[name] = mod
    return sys.modules[name]


def add(rig, style: str = ""):
    """The face drawings on a builder Rig (or its raw data). Returns what it was given."""
    data = rig.data if hasattr(rig, "data") else rig
    _standard().fill(data)
    parts = {p["id"]: p for p in data["parts"]}
    eye = next((p for p in data["parts"] if (p.get("std") or p["id"]) == "eye_r"), None)
    head = next((p for p in data["parts"] if (p.get("std") or p["id"]) == "head"), None)
    if eye is None or head is None:
        return rig
    tpl = data.get("kind") or ""
    person = tpl == "biped"
    human = person and ((data.get("asset") or {}).get("group") or "people_body") == "people_body"
    cols = data.get("colours") or {}
    brow_ink = "$hair" if "hair" in cols else "$line"
    tongue = "$tongue" if "tongue" in cols else ""
    mouth = next((p for p in data["parts"] if (p.get("std") or p["id"]) == "mouth"), None)
    jaw = next((p for p in data["parts"] if (p.get("std") or p["id"]) == "jaw"), None)
    beak = jaw if tpl == "bird" and jaw is not None and _shapes(jaw, "") else None
    new_mouth = mouth is None and beak is None
    if new_mouth:
        mouth = {"id": "mouth", "std": "mouth", "parent": head["id"], "joint": list(eye["joint"]),
                 "z": eye.get("z", 9) + 1, "shapes": [], "swaps": {}}
    brow = parts.get("brow_r") or {"id": "brow_r", "std": "brow_r", "parent": head["id"], "joint": list(eye["joint"]),
                                   "z": eye.get("z", 9) + 1, "shapes": [], "swaps": {}}
    mins = FR.mouth_min(data)
    every = [sh for p in data["parts"] for sh in _shapes(p, "")]
    bb = _bbox(every) if every else (0, 0, 1, 1)
    size = max(bb[2] - bb[0], bb[3] - bb[1], 1.0)

    def head_h(name):
        hb = _bbox(_shapes(head, name)) or _bbox(_shapes(head, ""))
        return max(1.0, hb[3] - hb[1]) if hb else size

    def light(col):
        """A mouth ink too light to read (resolved through the rig's colours)."""
        import colorsys
        from src.gallery.visuals import rigs as R
        if not col:
            return False
        try:
            rig_ok, _e = R.validate_rig({**data, "parts": [{"id": "x", "joint": [0, 0], "shapes": [
                {"shape": "line", "points": [[0, 0], [1, 0]], "stroke": col, "width": 1}]}]})
            got = R.drawing_elements(rig_ok, rig_ok["parts"][0]["drawing"])[0].get("stroke") or ""
        except Exception:  # noqa: BLE001
            return False
        if not (isinstance(got, str) and len(got) == 7 and got.startswith("#")):
            return False
        return colorsys.rgb_to_hls(*[int(got[i:i + 2], 16) / 255 for i in (1, 3, 5)])[1] > mins["ink_lightness"]
    for view, shows in _views(data):
        en = shows.get(eye["id"], "") if view else ""
        open_ = _shapes(eye, en)
        if not open_:
            continue
        closed = _shapes(eye, _key("closed", view)) or None
        clw = None
        ink = ""
        if closed:
            ink = closed[0].get("stroke") or ""
            clw = closed[0].get("width")
        for name, shapes in FR.eye_drawings(open_, ink=ink, width=clw or 0.0, closed=closed).items():
            _set(eye, _key(name, view), shapes)
        ry = max(e["ry"] for e in FR.eye_clusters(open_))
        for name, shapes in FR.brow_drawings(open_, ink=brow_ink, width=(clw or ry * 0.45) * 1.15,
                                             lift=0.4 if person else 0.3).items():
            _set(brow, _key(name, view), shapes)
        if view:
            _set(brow, view, [])
            data["views"][view].setdefault(brow["id"], {"swap": view})
        if beak is not None:
            bn = shows.get(beak["id"], "") if view else ""
            if not view or bn:
                vb = (data.get("views") or {}).get(view, {}).get(beak["id"]) or {} if view else {}
                pivot = (vb.get("joint_x", beak["joint"][0]), vb.get("joint_y", beak["joint"][1]))
                for name, shapes in FR.beak_drawings(_shapes(beak, bn), tuple(pivot)).items():
                    _set(beak, _key(name, view), shapes)
            continue
        hn = shows.get(head["id"], "") if view else ""
        mn = (shows.get(mouth["id"], "") if view else "") if not new_mouth else (view or "")
        neutral = _shapes(mouth, mn) if not new_mouth else []
        if not neutral:
            hs = _shapes(head, hn)
            cands = [sh for sh in hs if sh.get("shape") == "line" and sh.get("stroke") in MOUTH_STROKES
                     and min(q[1] for q in sh["points"]) > FR.eye_clusters(open_)[0]["cy"]]
            if cands:
                neutral = [cands[-1]]
                _set(head, hn, [sh for sh in hs if sh is not cands[-1]])
        e0 = FR.eye_clusters(open_)
        erx = max(e["rx"] for e in e0)
        if neutral:
            pts = [q for sh in neutral for q in sh.get("points") or []]
            xs, ys = [q[0] for q in pts], [q[1] for q in pts]
            ink = neutral[0].get("stroke") or "$line"
            lw = neutral[0].get("width") or 1.5
            prof = 1 if (not human and not view and not _curved(pts)) else 0
            if prof:
                cx, cy, hw = max(xs), ys[xs.index(max(xs))], (max(xs) - min(xs)) / 2
            else:
                cx, cy, hw = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(1.0, (max(xs) - min(xs)) / 2)
        else:
            nose = [sh for sh in _shapes(head, hn) if sh.get("fill") == "$nose"]
            nb = _bbox(nose) if nose else None
            ink = "$line"
            lw = max(1.2, (clw or erx) * 0.8)
            if nb:
                nx0, ny0, nx1, ny1 = nb
                if view:
                    cx, cy, hw, prof = (nx0 + nx1) / 2, ny1 + erx * 1.1, erx * 1.5, 0
                else:
                    cx, cy, hw, prof = (nx0 + nx1) / 2 - (nx1 - nx0) * 0.2, ny1 + erx * 0.6, erx * 1.8, 1
            else:
                hb = _bbox(_shapes(head, hn))
                cx, cy = e0[0]["cx"], e0[0]["cy"] + (hb[3] - e0[0]["cy"]) * 0.55
                hw, prof = erx * 1.4, 0
        base = head_h(hn) if person else size
        k_w, k_l = ("width_head", "line_head") if person else ("width", "line")
        hw = max(hw, mins[k_w] * base * 0.56)
        lw = max(lw, mins[k_l] * base * 1.05)
        if light(ink):
            ink = "$line"
        neutral = [({**sh, "stroke": ink if light(sh.get("stroke")) else sh.get("stroke"),
                     "width": max(float(sh.get("width") or 0), lw)} if sh.get("shape") == "line" else sh)
                   for sh in neutral]
        ms = FR.mouth_drawings(cx, cy, hw, ink=ink, width=lw, inside="$line", profile=prof, tongue=tongue,
                               round_max=head_h(hn) * 0.12 if prof else 0.0)
        if not neutral:
            neutral = ms["neutral"]
        ms.pop("neutral")
        _set(mouth, mn, neutral)
        for name, shapes in ms.items():
            _set(mouth, _key(name, view), shapes)
        if view:
            vm = data["views"][view].setdefault(mouth["id"], {"swap": view})
            vm["joint_x"], vm["joint_y"] = round(cx, 2), round(cy, 2)
        if not view and new_mouth:
            mouth["joint"] = [round(cx, 2), round(cy, 2)]
    if new_mouth and mouth["id"] not in parts and (mouth.get("shapes") or mouth.get("swaps")):
        data["parts"].insert(data["parts"].index(eye) + 1, mouth)
    if brow["id"] not in parts and brow.get("swaps"):
        data["parts"].insert(data["parts"].index(eye) + 1, brow)
    return rig


def main() -> int:
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import rigs as R
    for st in ("rounded", "simple", "professional"):
        for item in ("person", "fox", "dog", "cat", "rabbit", "bird"):
            raw = AS.load(f"{st}/{item}")
            if raw is None:
                print(st, item, "missing")
                continue
            rig, errs = R.validate_rig(raw)
            print(st, item, errs[:2] or FR.contract_issues(rig) or "face contract ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
