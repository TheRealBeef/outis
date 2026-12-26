---
name: animation-svg-lottie
description: Animated SVG or Lottie files, written by Outis or by hand (CSS, SMIL, JSON)
version: 1.0.0
category: animation
tags: [svg, animated_svg, lottie, css, keyframes, smil, web, loader, icon, file, export, tgs]
status: published
confidence: 1.0
source: builtin
owner: ""
requires_toolsets: [draw_custom, inspect_media]
created: "2026-12-02T00:00:00Z"
---

## When to Use

An animated SVG or Lottie file, a web asset (loader, icon), or raw SVG the scene tools cannot express.

## Procedure

1. A scene, chart, card, title or cutout "as an animated SVG": no hand-writing. That route's call with `format=svg` and `save_copy="<name>.svg"` (Gallery card + file in the chat folder); if raster, the `Output:` line names the part to drop. -> [[Manual/Agent/Animated SVG#L1 Outis writes it]]
2. Your own drawing per frame: `draw_custom svg="<svg ...>"` or `frames=[...]` with `fps` (rasterised: SMIL / CSS do not play there). -> [[Manual/Agent/Animated SVG#L2 raw SVG and frames in draw_custom]]
3. A web asset only hand-written CSS keyframes or SMIL can say: write the file, then `draw_custom from_workspace=<file>.svg` shows it in chat as itself (animation plays). -> [[Manual/Agent/Animated SVG#L3 CSS keyframes by hand]]
4. Look at it: `inspect_media path=<file>.svg at=[0.5, 1.2]` draws the file itself at those times; one still: `inspect_media path=<file>.svg output_path=<x>.png timestamp=1`.
5. Lottie: an SVG visual of shapes and text exports from its Gallery item menu (Export Lottie). By hand: `ip` / `op` in frames, each layer `ty`, `ind`, `ip`, `op`, `ks`; groups end in `tr`; colours 0-1. References `draw_custom about=animated_svg`, `about=lottie`; examples `about=svg_examples`. -> [[Manual/Agent/SVG and Lottie examples]], [[Manual/Agent/Lottie and SVG animation#L3 Lottie keyframes]]

## Pitfalls

- Refused: `<script>`, `on...`, `<foreignObject>`, outside `href` / `url()`, `@import`, external fonts.
- `viewBox` plus `width` / `height`, or it does not scale. A CSS `transform` replaces the element's transform attribute: animate an inner group; set `transform-box: fill-box`.
- rsvg-convert / cairosvg draw only the static state.
- Raw `svg`: at most 512 KB, 60 frames, 1920 px wide; keeps failing: step down to a `scene`.
- draw_custom has no `lottie` or `gif` format: Lottie is an export, animated raster is WebP.
- Lottie export drops blur, glow, grain and blends (noted), refuses clips and pictures; text layers need the player's font.
- `replace` keeps the item's file format: a different format is a new item (no `replace`).

## Verification

- inspect_media frames at chosen times show the motion; the file scales by its `viewBox`. Lottie: valid JSON, `op` > `ip`, keyframes in time order, shown in the user's player if they have one.
