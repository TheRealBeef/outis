"""visual-tool actions for cutout rigs and motion clips (save / list / show / delete / restore) and
``split_image`` (a cut-out picture -> part boxes for a rig). Storage: src/gallery/visual_library.py kinds
``rig`` / ``motion`` (vault Templates/Rigs, Templates/Motions)."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from src.tools.utils import invalid_args, tool_err


def _ok(text: str, **extra) -> Dict[str, Any]:
    return {"output": text, "exit_code": 0, **extra}


def _obj(v: Any, what: str):
    if isinstance(v, str) and v.strip().startswith(("{", "[")):
        try:
            return json.loads(v)
        except ValueError as exc:
            raise ValueError(f"{what} is not valid JSON ({exc.msg} at char {exc.pos}).")
    return v


def handle(action: str, args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    from src.gallery import visual_library as VL
    from src.gallery.visuals import motions as MO
    from src.gallery.visuals import rigs as RG
    kind = "rig" if action.endswith(("_rig", "_rigs")) else "motion"
    name = str(args.get("name") or "").strip()
    try:
        if action == "split_image":
            return _split(args, owner)
        if action in ("list_rigs", "list_motions"):
            rows = VL.list_items(owner, kind)
            if kind == "rig":
                from src.gallery.visuals import assets as AS
                st = AS.default_on()
                built = (f"Library assets (rig name = item id, drawn in the default art style {st}; "
                         f"\"<style>/<item>\" or style picks another of {', '.join(AS.STYLES)}): "
                         + ", ".join(AS.item_ids(st)) + ". show_rig name=<item> prints one.")
                mine = [RG.describe_rig(RG.validate_rig(r)[0]) for r in rows]
            else:
                built = "Built-in motions: " + "; ".join(MO.describe_clip(MO.builtin(n)) for n in MO.names())
                from src.gallery.visuals import verbs as VB
                built += ("\n" + VB.describe()) if VB.describe() else ""
                mine = [MO.describe_clip(MO.validate_clip(r)[0]) for r in rows]
            head = f"Your saved {kind}s: " + ("; ".join(mine) if mine else "none yet") + "."
            return _ok(head + "\n" + built)
        if action in ("save_rig", "save_motion"):
            data = _obj(args.get(kind), kind)
            if data in (None, "") and args.get("from_workspace"):
                data = _read_workspace(args["from_workspace"], owner, session_id)
            if not isinstance(data, dict):
                ex = ('{"name": "Grey fox", "base": "fox", "colours": {"fur": "#8a8f99"}}' if kind == "rig" else
                      '{"name": "Tail swish", "kind": "cycle", "length": 0.8, "channels": {"tail_1": {"rotate": '
                      '"15*sin(tau*p)"}}, "follow": [{"chain": ["tail_1", "tail_2", "tail_3"], "delay": 0.1}]}')
                return invalid_args(f"{kind}: the {kind} as an object, e.g. {kind}={ex} (template=help about={kind})")
            data = dict(data)
            if name and not data.get("name"):
                data["name"] = name
            saved = VL.save(owner, kind, data, author="agent", session_id=session_id)
            if kind == "rig":
                clean = RG.validate_rig(saved)[0]
                line = RG.describe_rig(clean)
                use = f'"characters": [{{"id": "a", "rig": "{saved["name"]}"}}]'
            else:
                clean = MO.validate_clip(saved)[0]
                line = MO.describe_clip(clean) + ("\nNote: " + "; ".join(clean["notes"]) if clean.get("notes") else "")
                use = f'"beats": [{{"who": "a", "do": "{saved["name"]}"}}]'
            return _ok(f"Saved {kind} {saved['name']!r} (wiki page {saved['path']}, versions kept). Any cutout call "
                       f"can now use it by name at L1: {use}.\n{line}")
        if not name:
            return invalid_args(f"{action}: name is required.")
        if action in ("show_rig", "show_motion"):
            item = VL.get(owner, kind, name)
            if item is None:
                if kind == "rig":
                    from src.gallery.visuals import assets as AS
                    pack = AS.load(name)
                    if pack is not None:
                        ref = f"{pack['asset']['style']}/{pack['asset'].get('id') or name}"
                        note = AS.find_note(name)
                        return _ok((f"Note: {note}.\n" if note else "") + f"Library asset {ref} (use it as \"rig\": \"{ref}\", or copy it: save "
                                   f"{{\"base\": \"{ref}\", ...}}):\n"
                                   + json.dumps(pack, ensure_ascii=False, separators=(",", ":")))
                if kind == "motion" and MO.builtin(name) is not None:
                    return _ok(f"Built-in motion {name}:\n" + json.dumps(MO.raw_of(MO.builtin(name)),
                                                                         ensure_ascii=False, separators=(",", ":")))
                return tool_err(VL.unknown(kind, name, owner), trust="own")
            item = {k: v for k, v in item.items() if k != "page_id"}
            return _ok(json.dumps(item, ensure_ascii=False, separators=(",", ":")))
        if action in ("delete_rig", "delete_motion"):
            gone = VL.delete(owner, kind, name)
            return _ok(f"Moved {kind} {gone['name']!r} to the Trash (restore with find_visual action=restore kind={kind} "
                       f"name=\"{gone['name']}\" or from the Trash window).")
        if action in ("restore_rig", "restore_motion"):
            back = VL.restore(owner, kind, name)
            return _ok(f"Restored {kind} {back['name']!r} from the Trash.")
    except VL.LibraryError as exc:
        if exc.status == 400:
            return invalid_args(str(exc))
        return tool_err(str(exc), trust="own")
    except ValueError as exc:
        return invalid_args(str(exc))
    return invalid_args(f"unknown action {action!r}")


def _read_workspace(source: Any, owner: Optional[str], session_id: Optional[str]) -> Any:
    from src.gallery import visual_import as VI
    if not isinstance(source, str) or not source.strip().endswith(".json"):
        raise ValueError("from_workspace: a .json file in the workspace (outis_anim Rig(...).save() / "
                         "Motion(...).save()).")
    path = VI.resolve(source, owner, session_id)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.loads(fh.read(400_000))
    except (OSError, ValueError) as exc:
        raise ValueError(f"from_workspace: could not read {source} as JSON ({exc}).")


def _split(args: Dict[str, Any], owner: Optional[str]) -> Dict[str, Any]:
    """Pieces of a cut-out picture (transparent background, e.g. after edit_image action=rembg; or a plain
    background) -> boxes in source px for rig parts (image {ref, crop})."""
    ref = str(args.get("image_id") or args.get("image") or "").strip()
    if not ref:
        return invalid_args("split_image: image_id (a Gallery image or wiki path; a transparent background works "
                            "best: run edit_image action=rembg first).")
    from src.gallery.visual_sources import _image_file
    path = _image_file(ref, owner)
    if path is None:
        return tool_err(f"image {ref!r} not found (a Gallery image id or wiki image path of yours).", trust="own")
    from src.gallery import image_worker
    from src.gallery.visual_sources import load_picture
    mode = str(args.get("segment") or "auto").strip().lower()
    try:
        rgba, src_size = load_picture(path)
    except image_worker.ImageFailed as exc:
        return tool_err(f"image {ref!r} could not be read ({exc}).", trust="own")
    pieces, size, how = split_pieces(rgba)
    if mode == "sam" or (mode == "auto" and len(pieces) <= 1):
        seg = _sam_point_segment()
        if seg is None:
            if mode == "sam":
                how += "; the mask model (SAM) is not installed on this server"
        else:
            try:
                got = sam_pieces(rgba, seg)
            except Exception as exc:  # noqa: BLE001
                got = ([], size, "")
                how += f"; mask model failed ({str(exc)[:80]})"
            if len(got[0]) > len(pieces):
                pieces, size, how = got
    if tuple(size) != tuple(src_size) and size[0] and size[1]:
        kx, ky = src_size[0] / size[0], src_size[1] / size[1]
        for p in pieces:
            p["box"] = [int(p["box"][0] * kx), int(p["box"][1] * ky), int(p["box"][2] * kx), int(p["box"][3] * ky)]
            p["centre"] = [int(p["centre"][0] * kx), int(p["centre"][1] * ky)]
        size = list(src_size)
    if not pieces:
        return _ok(f"No separate pieces found in {ref} ({how}). Give crops by hand: image {{ref, crop [x, y, w, "
                   "h]}} per part.")
    lines = [f"{len(pieces)} pieces in {ref} ({size[0]}x{size[1]} px, {how}), largest first. Use each as a rig "
             f"part: {{\"id\": ..., \"joint\": [x, y], \"image\": {{\"ref\": \"{ref}\", \"crop\": [x, y, w, h], "
             "\"at\": [x, y], \"w\": w, \"h\": h}} (rig coords: put the ground at y = 0, e.g. at = crop x, y "
             "minus the feet's bottom centre); joints sit where pieces overlap or touch."]
    for i, p in enumerate(pieces):
        lines.append(f"- p{i + 1}: crop {p['box']}, centre {p['centre']}, area {p['share']}% "
                     + (f"(touches {', '.join('p' + str(k + 1) for k in p['touches'])})" if p["touches"] else ""))
    return _ok("\n".join(lines), pieces=pieces)


def _sam_point_segment():
    """The Gallery mask model (setting image_mask_model) as ``segment(img_rgb, x, y) -> bool mask`` when torch +
    transformers are installed, else None."""
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
        from src.gallery.routes.gallery import sam_mask
    except Exception:  # noqa: BLE001
        return None

    def segment(img, x, y):
        import numpy as np
        m = sam_mask(img, points=[{"x": x, "y": y, "label": 1}])
        return None if m is None else np.asarray(m) > 127
    return segment


def sam_pieces(img, segment, limit: int = 24):
    """(pieces, size, how) like ``split_pieces`` from the mask model: point prompts spread over the figure
    (farthest-point picks, VISUAL_SPLIT_SAM_PROMPTS), one mask each; near-duplicates (IoU > 0.6), the whole
    figure (> 70 %) and specks (< 1 %) dropped; each pixel then goes to the smallest mask holding it, so parts do
    not overlap; neighbours = masks that touch."""
    import numpy as np
    from src import constants as K
    W, H = img.size
    k = min(1.0, 160.0 / max(W, H))
    sw, sh = max(1, int(W * k)), max(1, int(H * k))
    a = np.asarray(img.resize((sw, sh)))
    if a[:, :, 3].min() < 200:
        fig = a[:, :, 3] > 40
    else:
        rgb = a[:, :, :3].astype(int)
        bg = np.median(np.array([rgb[0, 0], rgb[0, -1], rgb[-1, 0], rgb[-1, -1]]), axis=0)
        fig = np.abs(rgb - bg).sum(axis=2) > 60
    ys, xs = np.nonzero(fig)
    if len(xs) < 8:
        return [], [W, H], "mask model (SAM): no figure found"
    pts = [(float(xs.mean()), float(ys.mean()))]
    cand = np.stack([xs, ys], axis=1).astype(float)
    d = np.hypot(cand[:, 0] - pts[0][0], cand[:, 1] - pts[0][1])
    while len(pts) < K.VISUAL_SPLIT_SAM_PROMPTS:
        i = int(d.argmax())
        if d[i] < 3:
            break
        pts.append((float(cand[i, 0]), float(cand[i, 1])))
        d = np.minimum(d, np.hypot(cand[:, 0] - cand[i, 0], cand[:, 1] - cand[i, 1]))
    rgb_img = img.convert("RGB")
    area = float(fig.sum())
    masks: List[Any] = []
    for x, y in pts:
        m = segment(rgb_img, x / k, y / k)
        if m is None:
            continue
        from PIL import Image
        m = np.asarray(Image.fromarray(np.asarray(m, dtype=np.uint8) * 255).resize((sw, sh))) > 127
        m &= fig
        n = float(m.sum())
        if n < area * 0.01 or n > area * 0.7:
            continue
        if any((m & q).sum() / max(1.0, (m | q).sum()) > 0.6 for q in masks):
            continue
        masks.append(m)
    if not masks:
        return [], [W, H], "mask model (SAM): no parts"
    owner = np.zeros((sh, sw), dtype=np.int32)  # smallest mask wins each pixel
    for i in sorted(range(len(masks)), key=lambda i: -masks[i].sum()):
        owner[masks[i]] = i + 1
    out = []
    for i in range(len(masks)):
        yy, xx = np.nonzero(owner == i + 1)
        if len(xx) < max(4, area * 0.005):
            continue
        x0, x1, y0, y1 = xx.min(), xx.max() + 1, yy.min(), yy.max() + 1
        out.append({"lab": i + 1, "box": [int(x0 / k), int(y0 / k), int((x1 - x0) / k), int((y1 - y0) / k)],
                    "centre": [int(xx.mean() / k), int(yy.mean() / k)], "share": round(100 * len(xx) / owner.size, 1),
                    "n": len(xx)})
    out.sort(key=lambda p: -p["n"])
    out = out[:limit]
    grown = {}
    for p in out:
        m = owner == p["lab"]
        g = m.copy()
        g[1:, :] |= m[:-1, :]
        g[:-1, :] |= m[1:, :]
        g[:, 1:] |= m[:, :-1]
        g[:, :-1] |= m[:, 1:]
        grown[p["lab"]] = g
    for p in out:
        p["touches"] = [j for j, q in enumerate(out) if q is not p and bool((grown[p["lab"]] & (owner == q["lab"])).any())]
    for p in out:
        p.pop("lab", None)
        p.pop("n", None)
    return out, [W, H], "mask model (SAM) parts"


def split_pieces(img, limit: int = 24):
    """(pieces [{box, centre, share, touches}], source size, how found). Connected regions of the alpha mask, or
    of pixels unlike the corner colour when the picture is opaque."""
    import numpy as np
    W, H = img.size
    k = min(1.0, 320.0 / max(W, H))
    small = img.resize((max(1, int(W * k)), max(1, int(H * k))))
    a = np.asarray(small)
    alpha = a[:, :, 3]
    if alpha.min() < 200:
        mask, how = alpha > 40, "transparent background"
    else:
        rgb = a[:, :, :3].astype(int)
        corners = np.array([rgb[0, 0], rgb[0, -1], rgb[-1, 0], rgb[-1, -1]])
        bg = np.median(corners, axis=0)
        mask, how = np.abs(rgb - bg).sum(axis=2) > 60, "background colour from the corners"
    labels = _label(mask)
    n = int(labels.max())
    total = mask.size
    out = []
    for lab in range(1, n + 1):
        ys, xs = np.nonzero(labels == lab)
        if len(xs) < max(6, total * 0.002):
            continue
        x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        out.append({"lab": lab, "box": [int(x0 / k), int(y0 / k), int((x1 - x0) / k), int((y1 - y0) / k)],
                    "centre": [int(xs.mean() / k), int(ys.mean() / k)], "share": round(100 * len(xs) / total, 1),
                    "n": len(xs)})
    out.sort(key=lambda p: -p["n"])
    out = out[:limit]
    for p in out:
        bx, by, bw, bh = p["box"]
        p["touches"] = [j for j, q in enumerate(out) if q is not p and not (
            q["box"][0] > bx + bw + 2 / k or q["box"][0] + q["box"][2] < bx - 2 / k or
            q["box"][1] > by + bh + 2 / k or q["box"][1] + q["box"][3] < by - 2 / k)]
    for p in out:
        p.pop("lab", None)
        p.pop("n", None)
    return out, [W, H], how


def _label(mask) -> Any:
    """4-connected component labels (numpy, two-pass union-find)."""
    import numpy as np
    h, w = mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    parent: List[int] = [0]

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    nxt = 1
    for y in range(h):
        row, up = mask[y], labels[y - 1] if y else None
        for x in range(w):
            if not row[x]:
                continue
            left = labels[y, x - 1] if x else 0
            top = up[x] if up is not None else 0
            if left and top:
                a, b = find(left), find(top)
                labels[y, x] = min(a, b)
                if a != b:
                    parent[max(a, b)] = min(a, b)
            elif left or top:
                labels[y, x] = left or top
            else:
                parent.append(nxt)
                labels[y, x] = nxt
                nxt += 1
    roots = np.array([find(i) for i in range(nxt)], dtype=np.int32)
    flat = roots[labels]
    uniq = {v: i for i, v in enumerate(sorted(set(flat.ravel().tolist()) - {0}), start=1)}
    remap = np.zeros(nxt, dtype=np.int32)
    for i in range(nxt):
        remap[i] = uniq.get(int(roots[i]), 0)
    return remap[labels]
