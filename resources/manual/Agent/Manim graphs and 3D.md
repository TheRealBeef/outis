---
area: visuals
title: Manim graphs and 3D
summary: "Agent reference for ManimCE 0.22 axes, function plots, areas, number planes, the moving camera and 3D scenes, by level from a plot by name to your own functions and data; errors with their fixes; every example renders as written."
aliases: [Manim plots, Manim 3D]
---
# Manim graphs and 3D

Agent reference for ManimCE 0.22 axes, function plots, areas, number planes, the moving camera and 3D scenes, by level from a plot by name to your own functions and data; errors with their fixes; every example renders as written.

Basics, the render call and timing: [[Manual/Agent/Manim]]. Read one section: `find_wiki` action `read`, target `Manual/Agent/Manim graphs and 3D#<Section>`.

## Procedure

1. A function, an area, a vector field or a surface shown as maths is Manim; numbers from a table read as a chart are a `draw_custom` chart template ([[Manual/Agent/Recipes and templates guide]]).
2. L1: `Axes` + `axes.plot(f)` with the defaults below; put the whole plot on screen with `self.add` before animating.
3. L2: ranges, lengths, ticks, labels and marks are numbers on the same calls.
4. L3: a `ValueTracker` for a live parameter, plane transforms, camera moves, 3D orbits.
5. L4: your own functions, parametric curves, data from a file, vector fields.
6. Render with `manim_render`, then `draw_custom` `{"from_workspace": "<out>.frames"}` ([[Manual/Agent/Guides/Manim route]]).

## L1 a plot by name

```python
from outis_anim import manim_render

SRC = r'''
from manim import *

class Parabola(Scene):
    """The parabola y = x squared drawn on labelled axes."""
    def construct(self):
        ax = Axes(x_range=[-3, 3, 1], y_range=[0, 9, 3], x_length=10.5, y_length=5.5, tips=False).add_coordinates()
        names = ax.get_axis_labels(x_label="x", y_label="y")
        curve = ax.plot(lambda x: x ** 2, color=YELLOW)
        self.add(ax, names)
        self.play(Create(curve), run_time=1.5)
        self.wait(0.5)
'''
manim_render(SRC, scene="Parabola", out="parabola")
```

```json draw_custom
{"from_workspace": "parabola.frames"}
```

## L2 axes and marks

- `Axes(x_range=[-3, 3, 1], y_range=[-1, 9, 2], x_length=8, y_length=5, tips=False, axis_config={"include_numbers": True})`: `[min, max, step]`, step = tick spacing; lengths in scene units (frame 14.2 x 8; plots ~10.5 x 5.5).
- Per axis: `x_axis_config={"numbers_to_include": [-2, 0, 2]}`, `y_axis_config={"decimal_number_config": {"num_decimal_places": 1}}`; `.add_coordinates()` numbers both. Numbers use MathTex (LaTeX).
- Labels: `axes.get_axis_labels(x_label="x", y_label="f(x)")`; `axes.get_x_axis_label(MathTex("t"), edge=DOWN, direction=DOWN)`.
- Curve: `axes.plot(lambda x: x ** 2, x_range=[-3, 3], color=YELLOW)`; gaps: `discontinuities=[0], dt=0.01`; colour by height `colorscale=[BLUE, GREEN, YELLOW]` (needs `x_range`).
- Points: `axes.c2p(x, y)` (also `axes @ (x, y)`), `axes.p2c(point)`, `axes.i2gp(x, graph)` (on the graph at x).
- Marks: `axes.get_graph_label(graph, label=r"x^2", x_val=2, direction=UR)`, `axes.get_vertical_line(axes.i2gp(2, graph))`, `axes.get_lines_to_point(point)`, `axes.get_T_label(x_val=2, graph=graph, label=MathTex("a"))`, `axes.get_secant_slope_group(x=1, graph=graph, dx=0.5)`.
- Areas: `axes.get_area(graph, x_range=[0, 2], color=BLUE, opacity=0.4)`, between curves `bounded_graph=other`; Riemann sums `axes.get_riemann_rectangles(graph, x_range=[0, 2], dx=0.25)`.

## L3 moving values, planes and cameras

Things that change while the scene plays: a tracked value, the plane itself, the view.

### Area under a curve

A `ValueTracker` drives the area and a dot; `always_redraw` rebuilds only those two.

```python
from outis_anim import manim_render

SRC = r'''
from manim import *

class Area(Scene):
    """The area under y = x squared grows from 0 to 2, then the integral 8/3 is written above it."""
    def construct(self):
        axes = Axes(x_range=[-1, 3, 1], y_range=[0, 9, 3], x_length=10, y_length=5.5,
                    tips=False, axis_config={"include_numbers": True}).move_to(DOWN * 0.3)
        labels = axes.get_axis_labels(x_label="x", y_label="y")
        graph = axes.plot(lambda x: x ** 2, x_range=[-1, 3], color=YELLOW)
        label = axes.get_graph_label(graph, label=r"y = x^2", x_val=2.6, direction=LEFT)
        t = ValueTracker(0.01)
        area = always_redraw(lambda: axes.get_area(graph, x_range=[0, t.get_value()], color=BLUE, opacity=0.5))
        dot = always_redraw(lambda: Dot(axes.i2gp(t.get_value(), graph), color=YELLOW))
        self.add(axes, labels, graph, label, area, dot)
        self.play(t.animate.set_value(2), run_time=2.5)
        result = MathTex(r"\int_0^2 x^2\,dx = \tfrac{8}{3}").next_to(axes.c2p(1, 4), UP, buff=0.3)
        self.play(Write(result))
        self.wait(0.5)
'''
manim_render(SRC, scene="Area", out="area")
```

### Number plane and transforms

- `NumberPlane()` fills the frame (`x_range` / `y_range` to limit, `background_line_style={"stroke_opacity": 0.4}`); `ComplexPlane().add_coordinates()`; polar: `PolarPlane` + `plot_polar_graph(lambda th: 1 + np.cos(th))`.
- Make the plane wider than the frame before a shear or rotation (`x_range=[-12, 12, 1]`), or its corners go empty.
- A matrix: `ApplyMatrix([[1, 1], [0, 1]], plane)`; a bend: `plane.prepare_for_nonlinear_transform()` then `plane.animate.apply_function(lambda p: [...])`.

```python
from outis_anim import manim_render

SRC = r'''
from manim import *

class Shear(Scene):
    """A grid and a vector sheared by the matrix [[1, 1], [0, 1]]."""
    def construct(self):
        plane = NumberPlane(x_range=[-12, 12, 1], y_range=[-4, 4, 1],
                            background_line_style={"stroke_opacity": 0.5})
        arrow = Vector([1, 1], color=YELLOW)
        caption = MathTex(r"\begin{pmatrix}1&1\\0&1\end{pmatrix}").scale(1.2).to_corner(UL, buff=0.8)
        caption.add_background_rectangle()
        self.add(plane, arrow, caption)
        self.play(ApplyMatrix([[1, 1], [0, 1]], plane), ApplyMatrix([[1, 1], [0, 1]], arrow), run_time=2)
        self.wait(0.5)
'''
manim_render(SRC, scene="Shear", out="shear")
```

### Moving camera

- Base class `MovingCameraScene`; the view is `self.camera.frame` (a rectangle you move and scale).
- Zoom: `self.play(self.camera.frame.animate.scale(0.5).move_to(target))`; follow: `self.camera.frame.add_updater(lambda f: f.move_to(dot))`; back: `self.camera.frame.save_state()` first, then `Restore(self.camera.frame)`.
- A smaller frame shows bigger content; strokes keep their pixel width.

```python
from outis_anim import manim_render

SRC = r'''
from manim import *

class Zoom(MovingCameraScene):
    """The camera zooms in on the blue dot, it pulses, and the camera pulls back."""
    def construct(self):
        self.camera.frame.save_state()
        dots = VGroup(*[Dot(radius=0.3, color=c) for c in (RED, GOLD, BLUE)]).arrange(RIGHT, buff=2.5)
        tag = Text("this one", font_size=36).next_to(dots[2], UP, buff=0.25)
        self.add(dots, tag)
        self.play(self.camera.frame.animate.scale(0.5).move_to(dots[2]), run_time=1.5)
        self.play(Indicate(dots[2]))
        self.play(Restore(self.camera.frame), run_time=1.2)
        self.wait(0.3)
'''
manim_render(SRC, scene="Zoom", out="zoom")
```

### 3D scenes

- Base class `ThreeDScene`; view: `self.set_camera_orientation(phi=70 * DEGREES, theta=-45 * DEGREES, zoom=0.9)` (phi = tilt from straight down, theta = turn round z).
- Camera moves: `self.move_camera(phi=..., theta=..., zoom=..., frame_center=..., run_time=2)`; orbit: `self.begin_ambient_camera_rotation(rate=0.3)` (radians per second), `self.stop_ambient_camera_rotation()`.
- Flat labels facing the viewer: `self.add_fixed_in_frame_mobjects(title)` (then `.to_corner`), or `add_fixed_orientation_mobjects(label)`.
- Objects: `ThreeDAxes(x_range=..., y_range=..., z_range=...)`, `Sphere(radius=1, resolution=(24, 24))`, `Cube(side_length=2, fill_opacity=0.8)`, `Prism(dimensions=[1, 2, 3])`, `Cylinder`, `Cone`, `Torus`, `Arrow3D(start, end)`, `Line3D`, `Dot3D`, `Dodecahedron()`.
- Surfaces: `Surface(lambda u, v: axes.c2p(u, v, f(u, v)), u_range=[-2, 2], v_range=[-2, 2], resolution=(24, 24))`; colour by height `surface.set_fill_by_value(axes=axes, colorscale=[(BLUE_E, -1), (TEAL_E, 0), (GOLD_E, 1)], axis=2)` (three or more dark stops: the 3D light lightens every colour, so light stops wash out); `surface.set_style(fill_opacity=0.8, stroke_width=0.5)`.
- Render time grows with resolution x frames: 16-32 per side while drafting.

```python
from outis_anim import manim_render

SRC = r'''
from manim import *

class Wave3D(ThreeDScene):
    """The surface z = sin x cos y, coloured by height, while the camera circles it."""
    def construct(self):
        axes = ThreeDAxes(x_range=[-3, 3, 1], y_range=[-3, 3, 1], z_range=[-1, 1, 1],
                          x_length=7, y_length=7, z_length=2.5)
        surface = Surface(lambda u, v: axes.c2p(u, v, np.sin(u) * np.cos(v)),
                          u_range=[-3, 3], v_range=[-3, 3], resolution=(24, 24))
        surface.set_style(fill_opacity=0.85, stroke_width=0.3)
        surface.set_fill_by_value(axes=axes, colorscale=[(BLUE_E, -1), (TEAL_E, 0), (GOLD_E, 1)], axis=2)
        title = MathTex(r"z = \sin x \cos y").scale(1.2).to_corner(UL, buff=0.8)
        self.set_camera_orientation(phi=65 * DEGREES, theta=-50 * DEGREES, zoom=0.85)
        self.add_fixed_in_frame_mobjects(title)
        self.add(axes, surface)
        self.begin_ambient_camera_rotation(rate=0.4)
        self.wait(2)
        self.stop_ambient_camera_rotation()
'''
manim_render(SRC, scene="Wave3D", out="wave3d")
```

## L4 your own functions and data

- Parametric: `axes.plot_parametric_curve(lambda t: [np.cos(t), np.sin(t), 0], t_range=[0, TAU])`; in 3D `ParametricFunction(lambda t: np.array([np.cos(t), np.sin(t), t / 4]), t_range=[0, 4 * TAU])`; implicit: `axes.plot_implicit_curve(lambda x, y: x ** 2 + y ** 2 - 4)`.
- Data: `axes.plot_line_graph(x_values=[...], y_values=[...], line_color=..., add_vertex_dots=True)` (values read from a file: [[Manual/Agent/Manim#L4 your own code and data]]); `BarChart(values=[3, 5, 2], bar_names=["a", "b", "c"], y_range=[0, 6, 1])` and `chart.animate.change_bar_values([...])`. A plain data chart is cheaper as a `draw_custom` chart.
- Fields: `ArrowVectorField(lambda p: np.array([-p[1], p[0], 0]) * 0.5, x_range=[-5, 5, 1], y_range=[-3, 3, 1])`; `StreamLines(func)` then `self.add(stream); stream.start_animation(warm_up=False, flow_speed=1.5)`.
- A point riding a curve: a ValueTracker for x and `always_redraw(lambda: Dot(axes.i2gp(t.get_value(), graph)))`.

```python
from outis_anim import manim_render

SRC = r'''
from manim import *

class Swirl(Scene):
    """A rotating vector field; a dot follows the flow round the centre."""
    def construct(self):
        field = ArrowVectorField(lambda p: np.array([-p[1], p[0], 0]) * 0.4, x_range=[-6, 6, 1], y_range=[-3, 3, 1])
        dot = Dot(RIGHT * 2.5, radius=0.15, color=YELLOW)
        dot.add_updater(lambda d, dt: d.shift(np.array([-d.get_y(), d.get_x(), 0]) * 0.4 * dt))
        self.add(field, dot)
        self.wait(2)
'''
manim_render(SRC, scene="Swirl", out="swirl")
```

## When to escalate

- L1 -> L2 when the plot is cut off, crowded or its numbers are wrong.
- L2 -> L3 when a value must change on screen (a tracker), the plane transforms or the view moves.
- L3 -> L4 when the function or the data is the user's own; a table of numbers with no maths is a chart template, not Manim.

## Errors and stepping down

- Spikes or NaN errors near poles and `log(0)`: narrow `x_range`, or `discontinuities` + `use_smoothing=False`.
- Labels leave the frame: a 12 x 6 axes nearly fills it; use x_length ~10.5, y_length ~5.5.
- The curve runs off the axes and out of the frame: `axes.plot` is not clipped to `y_range`; give `plot` an `x_range` where the function stays inside `y_range`, or widen `y_range`.
- `include_numbers` and `get_axis_labels` need LaTeX; on a LaTeX error pass `Text` objects to `get_x_axis_label` or drop the numbers.
- Slow renders: `always_redraw` on a big surface; animate a ValueTracker and rebuild only small parts, lower `resolution`.
- Text tilts with the 3D camera: `add_fixed_in_frame_mobjects`.
- Ambient rotation keeps going through later `play` calls until `stop_ambient_camera_rotation()`.
- `AttributeError` on `self.camera.frame` in a `ThreeDScene`: it moves with `move_camera(frame_center=..., zoom=...)`; `camera.frame` is `MovingCameraScene` only.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Manim]], [[Manual/Agent/Manim objects]], [[Manual/Agent/Guides/Manim route]].
- [[Manual/Agent/Matplotlib animation]]: scientific plots that need no maths typesetting.
- [[Manual/Agent/Recipes and templates guide]]: charts from data without code.
