---
area: visuals
title: Lottie and SVG animation
summary: "Agent reference for the vector animation formats: which one to pick (animated SVG or Lottie), Lottie JSON by level from Outis' own export to layers, keyframes and easing by hand and documents built in python; checks and errors; every example is validated as written."
aliases: [Lottie, bodymovin, Lottie JSON]
---
# Lottie and SVG animation

Agent reference for the vector animation formats: which one to pick (animated SVG or Lottie), Lottie JSON by level from Outis' own export to layers, keyframes and easing by hand and documents built in python; checks and errors; every example is validated as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Lottie and SVG animation#<Section>`. Animated SVG (CSS, SMIL, raw SVG in draw_custom): [[Manual/Agent/Animated SVG]].

## Procedure

1. A visual for the Gallery or chat needs no hand-written file: `draw_custom` (scene, recipe, template, cutout) saves animated SVG itself when every part is vector ([[Manual/Agent/Guides/Choosing the output format]]).
2. Pick the format only when the user wants a file: animated SVG plays in any browser (mail clients mostly not); Lottie needs a player (lottie-web, Android / iOS Lottie, Telegram stickers = `.tgs`, gzipped Lottie), is compact and scales cleanly.
3. L1: Lottie from Outis: Gallery tile menu Export Lottie on an SVG visual. Effects Lottie players cannot draw (blur, glow and other filters, blends, grain, frame effects) are left out and named in the export's note (header `X-Outis-Export-Note`); clips, pictures, raster-only effects and a z order that changes over time refuse it.
4. L2-L3: write the JSON by hand: numbers (size, frames, positions), then keyframes and easing.
5. L4: build the document with python dicts and `json.dump`.
6. Check it ([[#Checks]]); hand over the workspace file.

## Which route

| Want | Route |
|---|---|
| An animation shown in Outis | `draw_custom`, format auto |
| A Lottie of something Outis drew | Export Lottie on the Gallery tile (L1) |
| A small loader / icon for an app | Lottie by hand or from python (L2-L4) |
| A web page animation | animated SVG ([[Manual/Agent/Animated SVG]]) |

## L1 Lottie from Outis

Draw it with `draw_custom` from shapes and text; the result says `Output: vector SVG (CSS animation, sharp at any size)` (the first time in a chat it adds `Lottie export in the Gallery`), and the Gallery tile menu Export Lottie downloads the JSON:

```json draw_custom expect=Lottie
{"scene": {"width": 200, "height": 200, "duration": 2, "elements": [{"type": "circle", "id": "dot", "x": 100, "y": 100, "r": 20, "fill": "accent", "animate": {"r": [[0, 20], [1, 50], [2, 20]]}}]}}
```

## L2 Lottie structure

One JSON object (bodymovin format):

- Top level: `v` (exporter version, `"5.7.0"`), `fr` (frames per second), `ip` / `op` (first / end frame: duration = (op - ip) / fr), `w` / `h` (px), `nm`, `layers`, optional `assets` (images, precomps), `markers`.
- Layer: `ty` (4 shape, 3 null, 1 solid, 0 precomp, 2 image, 5 text), `ind` (unique number), `parent` (another layer's `ind`; transforms chain), `ip` / `op` (visible frames), `st` (start offset), `ks` (transform), `shapes` (shape layers). The first layer in the list draws on top.
- Transform `ks`: `a` anchor [x, y], `p` position [x, y] (px, y down), `s` scale [100, 100] (percent), `r` rotation (degrees, clockwise), `o` opacity (0-100). Applied: move by -anchor, scale, rotate, move to position.
- Shapes (inside `shapes`, usually grouped): `gr` group (`it` list, its last item a `tr` transform with the same fields as `ks`), `el` ellipse (`p` centre, `s` size), `rc` rectangle (`p`, `s`, `r` corner radius), `sr` star / polygon, `sh` path (`ks`: `{"c": closed, "v": vertices, "i": in-tangents, "o": out-tangents}`, tangents relative to their vertex); styles `fl` fill (`c` colour, `o` 0-100), `st` stroke (`c`, `o`, `w` width, `lc` 1 butt / 2 round / 3 square, `lj` join), `gf` / `gs` gradients; modifier `tm` trim path (`s` start, `e` end in percent, `o` offset in degrees). Fills and strokes paint the shapes before them in the group; earlier items draw on top.
- Colours are 0-1 floats `[r, g, b]`.

## L3 Lottie keyframes

- Static: `{"a": 0, "k": value}`; animated: `{"a": 1, "k": [keyframes]}` in time order.
- Keyframe: `{"t": frame, "s": [value], "o": {"x": [..], "y": [..]}, "i": {"x": [..], "y": [..]}}`; the last needs only `t` and `s`; `"h": 1` holds until the next.
- Easing = a cubic bezier from this keyframe (`o`, out handle) to the next (`i`, in handle), x 0-1 (time), y may overshoot: linear `o {x:0, y:0}`, `i {x:1, y:1}`; ease in-out `o {x:0.42, y:0}`, `i {x:0.58, y:1}`; ease out `o {x:0, y:0}`, `i {x:0.58, y:1}`; overshoot `i {x:0.3, y:1.4}`.
- Scalars (`r`, `o`, trim `e`) take one-element arrays in `x` / `y`; `s` values are arrays: `[30]` for a scalar, `[x, y]` for a point.
- Curved motion: position keyframes may carry `ti` / `to` (spatial tangents); leave them out for straight moves.

```json
{
  "v": "5.7.0", "fr": 30, "ip": 0, "op": 60, "w": 400, "h": 240, "nm": "bounce",
  "layers": [
    {
      "ty": 4, "ind": 1, "nm": "ball", "ip": 0, "op": 60, "st": 0,
      "ks": {
        "a": {"a": 0, "k": [0, 0]},
        "p": {"a": 1, "k": [
          {"t": 0, "s": [60, 60], "o": {"x": [0.42, 0.42], "y": [0, 0]}, "i": {"x": [1, 1], "y": [1, 1]}},
          {"t": 30, "s": [200, 197], "o": {"x": [0, 0], "y": [0, 0]}, "i": {"x": [0.58, 0.58], "y": [1, 1]}},
          {"t": 60, "s": [340, 60]}
        ]},
        "s": {"a": 1, "k": [
          {"t": 26, "s": [100, 100], "o": {"x": [0.3, 0.3], "y": [0, 0]}, "i": {"x": [0.7, 0.7], "y": [1, 1]}},
          {"t": 30, "s": [130, 70], "o": {"x": [0.3, 0.3], "y": [0, 0]}, "i": {"x": [0.7, 0.7], "y": [1, 1]}},
          {"t": 36, "s": [100, 100]}
        ]},
        "r": {"a": 0, "k": 0},
        "o": {"a": 0, "k": 100}
      },
      "shapes": [
        {"ty": "gr", "nm": "dot", "it": [
          {"ty": "el", "p": {"a": 0, "k": [0, 0]}, "s": {"a": 0, "k": [44, 44]}},
          {"ty": "fl", "c": {"a": 0, "k": [0.94, 0.67, 0.37]}, "o": {"a": 0, "k": 100}},
          {"ty": "tr", "p": {"a": 0, "k": [0, 0]}, "a": {"a": 0, "k": [0, 0]}, "s": {"a": 0, "k": [100, 100]},
           "r": {"a": 0, "k": 0}, "o": {"a": 0, "k": 100}}
        ]}
      ]
    },
    {
      "ty": 4, "ind": 2, "nm": "floor", "ip": 0, "op": 60, "st": 0,
      "ks": {"a": {"a": 0, "k": [0, 0]}, "p": {"a": 0, "k": [200, 222]}, "s": {"a": 0, "k": [100, 100]},
             "r": {"a": 0, "k": 0}, "o": {"a": 0, "k": 100}},
      "shapes": [
        {"ty": "gr", "it": [
          {"ty": "rc", "p": {"a": 0, "k": [0, 0]}, "s": {"a": 0, "k": [400, 20]}, "r": {"a": 0, "k": 0}},
          {"ty": "fl", "c": {"a": 0, "k": [0.16, 0.23, 0.28]}, "o": {"a": 0, "k": 100}},
          {"ty": "tr", "p": {"a": 0, "k": [0, 0]}, "a": {"a": 0, "k": [0, 0]}, "s": {"a": 0, "k": [100, 100]},
           "r": {"a": 0, "k": 0}, "o": {"a": 0, "k": 100}}
        ]}
      ]
    }
  ]
}
```

## L4 Lottie from python

Plain dicts (no package needed) and `json.dump`; small helpers keep it readable.

```python
import json

def static(v):
    return {"a": 0, "k": v}

def keys(*frames, ease=(0.42, 0.58)):
    out = []
    for n, (t, v) in enumerate(frames):
        k = {"t": t, "s": v if isinstance(v, list) else [v]}
        if n < len(frames) - 1:
            dim = len(k["s"])
            k["o"] = {"x": [ease[0]] * dim, "y": [0] * dim}
            k["i"] = {"x": [ease[1]] * dim, "y": [1] * dim}
        out.append(k)
    return {"a": 1, "k": out}

def transform(**kw):
    tr = {"a": static([0, 0]), "p": static([0, 0]), "s": static([100, 100]), "r": static(0), "o": static(100)}
    tr.update(kw)
    return tr

def group(*items, **tr):
    return {"ty": "gr", "it": [*items, {"ty": "tr", **transform(**tr)}]}

ring = group(
    {"ty": "el", "p": static([0, 0]), "s": static([120, 120])},
    {"ty": "tm", "s": keys((20, 0), (60, 100)), "e": keys((0, 0), (40, 100)), "o": static(0), "m": 1},
    {"ty": "st", "c": static([0.35, 0.77, 0.87]), "o": static(100), "w": static(10), "lc": 2, "lj": 2},
)
anim = {"v": "5.7.0", "fr": 30, "ip": 0, "op": 60, "w": 200, "h": 200, "nm": "loader",
        "layers": [{"ty": 4, "ind": 1, "nm": "ring", "ip": 0, "op": 60, "st": 0,
                    "ks": transform(p=static([100, 100]), r=keys((0, 0), (60, 360), ease=(0, 1))),
                    "shapes": [ring]}]}
with open("loader.json", "w") as fh:
    json.dump(anim, fh, separators=(",", ":"))
assert json.load(open("loader.json"))["layers"][0]["shapes"][0]["it"][-1]["ty"] == "tr"
```

A `.tgs` sticker is the same JSON gzipped (`gzip.open("loader.tgs", "wt")`).

## Checks

- Valid JSON; `op > ip`; every layer has `ty`, `ind`, `ip`, `op`, `ks`; groups end in `tr`; keyframes in time order with `o` / `i` on all but the last (or `h`); colours 0-1.
- Preview with the user's player; without one, render frames in a headless browser with lottie-web, or read the layer count and keyframe times back from the JSON.
- Size: a few kilobytes when shapes are few; hundreds of per-frame keyframes or embedded raster images defeat the point.

## When to escalate

- Stay at L1 (Export Lottie) whenever Outis can draw it; hand-written Lottie (L2-L3) only for a file Outis cannot draw; python (L4) once keyframes repeat.

## Errors and stepping down

- A player shows nothing: a group without its `tr` last, `op` below the layer's frames, colours 0-255 instead of 0-1.
- Positions are in pixels with y down; rotation is clockwise degrees; scale and opacity are percent; `ip` / `op` are frames, not seconds.
- Fill / stroke must come after the shapes they paint in the group.
- Text layers (`ty` 5) need the player to have the font: convert text to shapes for logos.
- `Lottie export needs an animation drawn only from shapes and text: clip (...) is SVG only` (also pictures, raster-only effects, `z order that changes over time ... is SVG only`): the menu item shows only on SVG visuals; remove those parts, or write the JSON by hand. Left-out glows, blur and grain are no error: the export note lists them.
- Checker messages (scripts/dev/check_agent_references.py): `missing fr`, `layers[0] missing ks`, `layers[0].shapes[0]: group must end with its tr transform`, `... keyframes not in time order`, `... keyframe at t=0 needs i / o easing`.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Animated SVG]], [[Manual/Agent/Guides/Choosing the output format]], [[Manual/Agent/Guides/Code routes]].
- [[Manual/Agent/SVG and Lottie examples]]: verified examples, one feature each, by level.
