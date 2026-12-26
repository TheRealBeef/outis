---
area: visuals
title: SVG and Lottie examples
summary: "Verified animated SVG and Lottie examples to copy, one feature each, by level: Outis writing the SVG file, SVG frames in draw_custom, CSS keyframes by hand (staggered dots, a line drawing itself, a shape turning about its own centre), SMIL motion along a path, SVG generated in python, and Lottie from a scene, by hand and from python, each checked as written."
aliases: [Animated SVG examples, Lottie examples, CSS keyframes examples, SMIL examples]
---
# SVG and Lottie examples

Verified animated SVG and Lottie examples to copy, one feature each, by level: Outis writing the SVG file, SVG frames in draw_custom, CSS keyframes by hand (staggered dots, a line drawing itself, a shape turning about its own centre), SMIL motion along a path, SVG generated in python, and Lottie from a scene, by hand and from python, each checked as written.

Each section is one request raised a level at a time ([[Manual/Agent/Animation guide#The level ladder]]); every call and file ran as written and its frames were looked at (`inspect_media` draws a file at the times asked); a test runs them all. `**L1** Shows:` says what the step adds, `Gotcha:` the mistake it avoids. An `svg` or `json` block headed with a file name is a file you write into the chat folder (write_file, or the python tool). Read one section: `find_wiki` action `read`, target `Manual/Agent/SVG and Lottie examples#<Section>`. References: [[Manual/Agent/Animated SVG]], [[Manual/Agent/Lottie and SVG animation]].

## Outis writes the SVG

Request: "An animated SVG of a pulsing badge I can put on our site."

**L1** Shows: a scene of shapes and text comes out as animated SVG by itself; `save_copy` also puts the file in the chat folder.
Gotcha: no hand-written file for something a scene can draw; `format: "svg"` insists, `save_copy` names the copy.

```json draw_custom
{"scene": {"width": 400, "height": 400, "duration": 2, "background": "none", "elements": [{"type": "circle", "id": "ring", "x": 200, "y": 200, "anchor": "centre", "r": 150, "fill": "none", "stroke": "#58c4dd", "stroke_width": 12, "animate": {"scale": [[0, 1], [1, 1.08], [2, 1]], "opacity": [[0, 1], [1, 0.6], [2, 1]]}}, {"type": "text", "text": "NEW", "x": 200, "y": 200, "anchor": "centre", "size": 96, "colour": "#58c4dd"}]}, "format": "svg", "save_copy": "badge.svg"}
```

**L2** Shows: your own drawing as SVG frames: `frames` = one `<svg>` per frame joined into an animated WebP (CSS and SMIL do not play there).
Gotcha: at most 60 frames of 512 KB; more than that, or keyed motion, is a scene's job.

```json draw_custom
{"frames": ["<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 200 200'><circle cx='100' cy='100' r='60' fill='none' stroke='#58c4dd' stroke-width='10'/></svg>", "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 200 200'><circle cx='100' cy='100' r='70' fill='none' stroke='#58c4dd' stroke-width='8'/></svg>", "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 200 200'><circle cx='100' cy='100' r='80' fill='none' stroke='#58c4dd' stroke-width='6'/></svg>"], "fps": 4, "width": 400, "background": "#101820", "alt": "A blue ring widens in three steps"}
```

## Staggered dots in CSS

Request: "A three-dot typing indicator as an SVG file."

**L3** Shows: CSS keyframes in a `<style>` inside the `<svg>`: each dot scales and fades, the second and third start later (`animation-delay`).
Gotcha: an SVG shape scales about the drawing's origin unless `transform-box: fill-box; transform-origin: center;`.

```svg file=typing.svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 40" width="240" height="80">
  <style>
    .dot { fill: #58c4dd; transform-box: fill-box; transform-origin: center;
           animation: bob 1.2s ease-in-out infinite both; }
    .d2 { animation-delay: 0.2s; }
    .d3 { animation-delay: 0.4s; }
    @keyframes bob { 0%, 100% { transform: scale(0.6); opacity: 0.4; } 50% { transform: scale(1); opacity: 1; } }
    @media (prefers-reduced-motion: reduce) { .dot { animation: none; } }
  </style>
  <rect width="120" height="40" rx="20" fill="#2e3440"/>
  <circle class="dot" cx="30" cy="20" r="9"/>
  <circle class="dot d2" cx="60" cy="20" r="9"/>
  <circle class="dot d3" cx="90" cy="20" r="9"/>
</svg>
```

```json draw_custom
{"from_workspace": "typing.svg", "alt": "Three blue dots pulse one after another in a grey pill"}
```

```json inspect_media
{"path": "typing.svg", "at": [0.0, 0.3, 0.6, 0.9]}
```

## A line that draws itself

Request: "A signature-style underline that draws itself once."

**L3** Shows: `pathLength="1"` makes the dash maths one unit long; the offset animates from 1 to 0 and `forwards` keeps the end.
Gotcha: dasharray `1 2` (not `1 1`), or a round cap leaves a dot at the start before the line draws.

```svg file=underline.svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 120" width="400" height="120">
  <style>
    .ink { fill: none; stroke: #f0ac5f; stroke-width: 8; stroke-linecap: round;
           stroke-dasharray: 1 2; stroke-dashoffset: 1; animation: draw 1.6s ease-out 0.2s forwards; }
    @keyframes draw { to { stroke-dashoffset: 0; } }
  </style>
  <rect width="400" height="120" fill="#101820"/>
  <path class="ink" pathLength="1" d="M30 80 C 110 30, 170 110, 230 70 S 340 40, 370 70"/>
</svg>
```

```json draw_custom
{"from_workspace": "underline.svg", "alt": "An orange underline draws itself from left to right"}
```

```json inspect_media
{"path": "underline.svg", "at": [0.1, 0.8, 1.7]}
```

## A shape turning about its own centre

Request: "A gear icon that spins."

**L3** Shows: a CSS `rotate` on a group with `transform-box: fill-box`, so it turns about its own centre; `linear infinite` for a steady spin.
Gotcha: a CSS transform replaces the element's `transform` attribute: put the position on an outer `<g>` and animate an inner one.

```svg file=gear.svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="200" height="200">
  <style>
    .spin { transform-box: fill-box; transform-origin: center; animation: turn 3s linear infinite; }
    @keyframes turn { to { transform: rotate(360deg); } }
  </style>
  <rect width="200" height="200" fill="#101820"/>
  <g transform="translate(100 100)">
    <g class="spin">
      <circle r="46" fill="#83c167"/>
      <rect x="-10" y="-66" width="20" height="132" rx="4" fill="#83c167"/>
      <rect x="-66" y="-10" width="132" height="20" rx="4" fill="#83c167"/>
      <rect x="-10" y="-66" width="20" height="132" rx="4" fill="#83c167" transform="rotate(45)"/>
      <rect x="-10" y="-66" width="20" height="132" rx="4" fill="#83c167" transform="rotate(-45)"/>
      <circle r="18" fill="#101820"/>
    </g>
  </g>
</svg>
```

```json draw_custom
{"from_workspace": "gear.svg", "alt": "A green gear turns steadily"}
```

```json inspect_media
{"path": "gear.svg", "at": [0.0, 0.2]}
```

## Motion along a path with SMIL

Request: "A ball that arcs across, easing in and out."

**L3** Shows: `<animateMotion>` moves the ball along the same path drawn under it; `calcMode="spline"` eases it.
Gotcha: raw `svg` in draw_custom refuses SMIL: write the file and pass it with `from_workspace`.

```svg file=arc.svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 120" width="400" height="240">
  <rect width="200" height="120" fill="#101820"/>
  <path d="M20 100 Q 100 0 180 100" fill="none" stroke="#2a3a48" stroke-width="2"/>
  <circle r="8" fill="#f0ac5f">
    <animateMotion dur="2.5s" repeatCount="indefinite" calcMode="spline" keyTimes="0;1"
                   keySplines="0.42 0 0.58 1" path="M20 100 Q 100 0 180 100"/>
  </circle>
</svg>
```

```json draw_custom
{"from_workspace": "arc.svg", "alt": "An orange ball arcs from left to right along a curve"}
```

```json inspect_media
{"path": "arc.svg", "at": [0.0, 1.25, 2.4]}
```

## SVG generated in python

Request: "A loading spinner of twelve bars."

**L4** Shows: repeated shapes written by a loop: each bar rotated about the centre, its delay staggered so the fade runs round.
Gotcha: round numbers in the output (`:.1f`) or the file bloats; negative delays start each bar mid-cycle.

```python
bars = []
for i in range(12):
    bars.append(f'<rect x="96" y="20" width="8" height="28" rx="4" fill="#58c4dd" '
                f'transform="rotate({i * 30} 100 100)" style="animation-delay:{-1.2 + i * 0.1:.1f}s"/>')
svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="200" height="200">'
       '<style>rect { animation: fade 1.2s linear infinite; } '
       '@keyframes fade { from { opacity: 1; } to { opacity: 0.15; } }</style>'
       '<circle cx="100" cy="100" r="100" fill="#101820"/>' + "".join(bars) + "</svg>")
with open("spinner.svg", "w") as fh:
    fh.write(svg)
```

```json draw_custom
{"from_workspace": "spinner.svg", "alt": "Twelve bars fade in turn round a circle, a loading spinner"}
```

```json inspect_media
{"path": "spinner.svg", "at": [0.0, 0.6]}
```

## Lottie

Request: "A Lottie file of a bouncing ball for the app."

**L1** Shows: a scene of shapes only; its Gallery tile menu has Export Lottie (the user downloads the JSON there).
Gotcha: pictures, clips and raster-only effects keep a visual SVG only; glows and blur are left out of the export and named.

```json draw_custom
{"scene": {"width": 400, "height": 240, "duration": 2, "background": "#101820", "elements": [{"type": "rect", "x": 0, "y": 222, "w": 400, "h": 18, "fill": "#2a3a48"}, {"type": "circle", "id": "ball", "x": 60, "y": 60, "anchor": "centre", "r": 22, "fill": "#f0ac5f", "animate": {"x": [[0, 60], [2, 340]], "y": [[0, 60], [1, 200, "in"], [2, 60, "out"]]}}]}, "alt": "An orange ball bounces once across a dark floor"}
```

**L3** Shows: the same bounce written by hand: a shape layer with position and squash keyframes and bezier easing (`o` out of a key, `i` into the next).
Gotcha: `ip` / `op` and key `t` are frames, not seconds; colours are 0-1; every group ends with its `tr`.

```json file=bounce.json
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
    }
  ]
}
```

**L4** Shows: the same document from python with small helpers: a loader ring whose trim path grows and chases round.
Gotcha: keyframe values are lists (`[30]` for a scalar); give `o` / `i` on every key but the last.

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

ring = {"ty": "gr", "it": [
    {"ty": "el", "p": static([0, 0]), "s": static([120, 120])},
    {"ty": "tm", "s": keys((20, 0), (60, 100)), "e": keys((0, 0), (40, 100)), "o": static(0), "m": 1},
    {"ty": "st", "c": static([0.35, 0.77, 0.87]), "o": static(100), "w": static(10), "lc": 2, "lj": 2},
    {"ty": "tr", **transform()}]}
anim = {"v": "5.7.0", "fr": 30, "ip": 0, "op": 60, "w": 200, "h": 200, "nm": "loader",
        "layers": [{"ty": 4, "ind": 1, "nm": "ring", "ip": 0, "op": 60, "st": 0,
                    "ks": transform(p=static([100, 100]), r=keys((0, 0), (60, 360), ease=(0, 1))),
                    "shapes": [ring]}]}
with open("loader.json", "w") as fh:
    json.dump(anim, fh, separators=(",", ":"))
```

## Related

- [[Manual/Agent/Animated SVG]], [[Manual/Agent/Lottie and SVG animation]], [[Manual/Agent/Guides/Choosing the output format]].
- [[Manual/Agent/Code frames examples Pillow and helpers]]: raster frames from code.
