---
area: visuals
title: Manim objects
summary: "Agent reference for ManimCE 0.22 mobjects by level: shapes, lines, text and pictures by name, placing and sizing them with numbers, paths and groups, and your own mobject classes; every example renders as written."
aliases: [Manim mobjects, Manim shapes, Manim positioning]
---
# Manim objects

Agent reference for ManimCE 0.22 mobjects by level: shapes, lines, text and pictures by name, placing and sizing them with numbers, paths and groups, and your own mobject classes; every example renders as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Manim objects#<Section>`. The render call, animations, timing and MathTex: [[Manual/Agent/Manim]].

## Procedure

1. Name the objects first (L1): `Circle()`, `Text("Hello")`, `Arrow(LEFT, RIGHT)`; defaults are sized for the 14.2 x 8 unit frame.
2. Place them relative to each other (`next_to`, `arrange`) before you reach for coordinates (L2).
3. Paths, groups and things that follow a path are L3; your own mobject class is L4.
4. Render with `manim_render` ([[Manual/Agent/Manim#L1 render a working scene]]) and look at the draft once.

## L1 objects by name

- Shapes (stroke on, fill off until `fill_opacity` is set): `Circle(radius=1)`, `Square(side_length=2)`, `Rectangle(width=4, height=2)`, `RoundedRectangle(corner_radius=0.2, width=4, height=2)`, `Triangle()`, `RegularPolygon(n=6)`, `Star(n=5)`, `Ellipse(width=3, height=1.5)`, `Polygon(p1, p2, p3)`, `Arc(radius=1, start_angle=0, angle=PI)`, `Annulus`, `Sector(radius=1, angle=PI/2)`, `AnnularSector`.
- Lines: `Line(a, b)`, `DashedLine`, `Arrow(a, b, buff=0)`, `DoubleArrow`, `Vector([1, 2])`, `CurvedArrow(a, b)`, `Elbow`, `Angle(line1, line2, radius=0.5)`, `RightAngle(line1, line2)`.
- Points: `Dot(point, radius=0.08)`, `LabeledDot("A")`, `VectorizedPoint`.
- Text: `Text("plain", font="DejaVu Sans", font_size=48, weight=BOLD)` (Pango; sandbox fonts: DejaVu Sans / Sans Mono, Liberation Sans, Noto Sans / Serif), `MarkupText("<b>bold</b> <span fgcolor='#58C4DD'>blue</span>")`, `Paragraph("line 1", "line 2", alignment="left")`, `Code(code_string=src, language="python", formatter_style="monokai")`.
- Maths: `MathTex`, `Tex` ([[Manual/Agent/Manim#MathTex and Tex]]); numbers `DecimalNumber(3.14, num_decimal_places=2)`, `Integer(7)`.
- Helpers: `SurroundingRectangle(m, color=YELLOW, buff=0.1)` (keywords only), `BackgroundRectangle(m, fill_opacity=0.8)`, `Brace(m, DOWN)` + `.get_text("width")` / `.get_tex("w")`, `Underline(m)`, `Cross(m)`.
- Pictures: `ImageMobject("photo.png").scale_to_fit_height(3)` (raster: FadeIn / move / scale only), `SVGMobject("icon.svg", height=2)` (vector: Create / Write work).
- Style: `.set_fill(BLUE, opacity=0.6)`, `.set_stroke(WHITE, width=3)`, `.set_color(RED)` (both), `.set_opacity(0.5)`; constructor keywords `color=`, `fill_opacity=`, `stroke_width=`. Colours: `BLUE`, `BLUE_E`, `TEAL`, `GOLD`, `RED_C`, `GREY_B`, `PURE_RED`, hex strings, `ManimColor("#ff8800")`, `interpolate_color(BLUE, RED, 0.3)`, `BLUE.darker()`.
- Draw order: later `add` / `play` on top; force with `m.set_z_index(5)`.

## L2 placing and sizing

All return the mobject, so they chain: `Circle().scale(0.5).to_edge(UP)`.

- Absolute: `.move_to(point_or_mobject)`, `.to_edge(UP, buff=0.8)`, `.to_corner(UL, buff=0.8)`, `.center()`.
- Relative: `.shift(2 * RIGHT)`, `.next_to(other, DOWN, buff=0.25, aligned_edge=LEFT)`, `.align_to(other, UP)` (same top line), `.match_y(other)`, `.match_width(other)`.
- Size: `.scale(2)`, `.scale(0.5, about_edge=DOWN)`, `.set(width=4)`, `.scale_to_fit_width(6)`, `.stretch(2, dim=0)`, `.rotate(PI / 6, about_point=ORIGIN)`, `.flip(UP)`.
- Read: `.get_center()`, `.get_top()`, `.get_corner(DR)`, `.get_left()`, `.width`, `.height`.
- Rows and grids: `VGroup(*items).arrange(RIGHT, buff=0.4)`, `.arrange(DOWN, aligned_edge=LEFT)`, `.arrange_in_grid(rows=2, cols=3, buff=0.5)`.

```python
from outis_anim import manim_render

SRC = r'''
from manim import *

class Layout(Scene):
    """Three boxes, Read, Think and Write, joined left to right by arrows."""
    def construct(self):
        boxes = VGroup(*[RoundedRectangle(corner_radius=0.2, width=3.2, height=1.6,
                                          fill_opacity=0.85, color=c)
                         for c in (BLUE_D, TEAL_D, GREEN_D)]).arrange(RIGHT, buff=1.2)
        labels = VGroup(*[Text(t, font_size=40).move_to(b) for t, b in zip(("Read", "Think", "Write"), boxes)])
        arrows = VGroup(*[Arrow(a.get_right(), b.get_left(), buff=0.1, stroke_width=6)
                          for a, b in zip(boxes[:-1], boxes[1:])])
        title = Text("Pipeline", font_size=56).to_edge(UP, buff=0.8)
        note = Text("left to right", font_size=36, color=GREY_B).next_to(boxes, DOWN, buff=0.6)
        self.add(title, boxes)
        self.play(LaggedStart(*[Write(t) for t in labels], lag_ratio=0.3))
        self.play(LaggedStart(*[GrowArrow(a) for a in arrows], lag_ratio=0.5), FadeIn(note))
        self.wait(0.5)
'''
manim_render(SRC, scene="Layout", out="layout")
```

```json draw_custom
{"from_workspace": "layout.frames"}
```

## L3 groups and paths

- `VGroup(a, b, c)` for vector mobjects (shapes, text, maths); `Group(img, shape)` when an `ImageMobject` is in it.
- Index and slice: `g[0]`, `g[1:]`; iterate; `g.add(m)`, `g.remove(m)`; `VGroup(*(Dot() for _ in range(10)))`.
- One call styles or moves all: `g.set_color(BLUE)`, `g.animate.shift(UP)`, `g.set_color_by_gradient(BLUE, GREEN)`.
- Text and maths are groups of glyphs / parts: `Text("abc")[0]` is "a"; `MathTex("a", "=", "b")[2]` is b.
- Any VMobject is a path: `m.point_from_proportion(0.5)` (half way along), `MoveAlongPath(dot, path)`, `ShowPassingFlash(path.copy().set_color(YELLOW), time_width=0.3)`; your own path: `VMobject().set_points_smoothly([p1, p2, p3])` or `set_points_as_corners`; `ParametricFunction(lambda t: np.array([np.cos(t), np.sin(2 * t), 0]), t_range=[0, TAU])`.

```python
from outis_anim import manim_render

SRC = r'''
from manim import *

class Route(Scene):
    """A dot travels a curved route through three stops; a trail follows it."""
    def construct(self):
        stops = [LEFT * 5 + DOWN * 2, UP * 1.5, RIGHT * 5 + DOWN * 1]
        route = VMobject(color=GREY_B).set_points_smoothly(stops)
        pins = VGroup(*[Dot(p, radius=0.12, color=GOLD) for p in stops])
        names = VGroup(*[Text(n, font_size=36).next_to(p, side, buff=0.3)   # labels off the route
                         for n, p, side in zip(("Home", "Hill", "Harbour"), pins, (DOWN, UP, DOWN))])
        dot = Dot(stops[0], radius=0.18, color=YELLOW)
        trail = TracedPath(dot.get_center, stroke_color=YELLOW, stroke_width=6)
        self.add(route, pins, names, trail, dot)
        self.play(MoveAlongPath(dot, route), run_time=3, rate_func=smooth)
        self.wait(0.3)
'''
manim_render(SRC, scene="Route", out="route")
```

## L4 your own mobject

When the same compound thing appears several times (a labelled box, a gauge, a node), make it a class: a `VGroup` subclass that builds its parts in `__init__`; it then positions, groups and animates like any mobject.

```python
from outis_anim import manim_render

SRC = r'''
from manim import *

class Gauge(VGroup):
    """A half-circle gauge with a needle at value (0..1)."""
    def __init__(self, value=0.5, label="", **kw):
        arc = Arc(radius=1.4, start_angle=PI, angle=-PI, stroke_width=14, color=GREY_D)
        fill = Arc(radius=1.4, start_angle=PI, angle=-PI * value, stroke_width=14, color=TEAL)
        needle = Line(ORIGIN, 1.2 * np.array([np.cos(PI * (1 - value)), np.sin(PI * (1 - value)), 0]),
                      stroke_width=6, color=WHITE)
        name = Text(label, font_size=32).next_to(arc, DOWN, buff=0.3)
        super().__init__(arc, fill, needle, name, **kw)

class Gauges(Scene):
    """Three gauges, CPU, Memory and Disk, side by side; each pulses in turn."""
    def construct(self):
        row = VGroup(Gauge(0.3, "CPU"), Gauge(0.75, "Memory"), Gauge(0.5, "Disk")).arrange(RIGHT, buff=1.0)
        self.add(row)
        self.play(LaggedStart(*[Indicate(g) for g in row], lag_ratio=0.5), run_time=2)
        self.wait(0.3)
'''
manim_render(SRC, scene="Gauges", out="gauges")
```

- Keep the class in the scene source (the manim child process imports only that file).
- A class whose parts change over time redraws them in an updater or with `always_redraw` ([[Manual/Agent/Manim#Updaters and ValueTracker]]).

## When to escalate

- Stay at L1 while the default size and place read well; `next_to` / `arrange` (L2) fix most layout problems before coordinates are needed.
- L3 when something must travel a route or many parts move together.
- L4 when one compound object repeats or the scene code is copying the same five lines.

## Errors and stepping down

- `TypeError: Expected all inputs for parameter mobjects to be a Mobjects`: `SurroundingRectangle(m, RED, 0.3)` took colour and buff as mobjects; write `color=RED, buff=0.3`.
- `TypeError: manim.mobject.geometry.arc.AnnularSector.__init__() got multiple values for keyword argument 'inner_radius'`: `Sector(inner_radius=..., outer_radius=...)` is gone; `Sector(radius=, angle=)`, rings with `AnnularSector`.
- `ImageMobject` cannot `Create` / `Write` / `Transform` (raster); step down to `FadeIn` and `.animate` moves.
- A shape with no fill shows only its outline: set `fill_opacity`.
- Objects outside x +-7.1, y +-4 are cut off: `.scale_to_fit_width(12)`, or `arrange` with a smaller `buff`.
- A custom class that fails to build: render its parts in a plain scene first, then fold them into the class.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Manim]]: render call, animations, timing, updaters, MathTex.
- [[Manual/Agent/Manim graphs and 3D]]: axes, plots, number planes, camera, 3D.
- [[Manual/Agent/Guides/Manim route]]: the procedure from script to Gallery, video or storyboard.
