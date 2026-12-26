---
area: visuals
title: Manim examples updaters and graphs
summary: "Verified ManimCE 0.22 examples to copy, one feature each: ValueTracker with a DecimalNumber counter, dt updaters, always_redraw, TracedPath, Axes with plot and get_graph_label, area under a curve and Riemann rectangles, a dot moving along a graph, coordinate labels, and apply_function on a NumberPlane."
aliases: [Manim updater examples, Manim graph examples, Manim plot examples]
---
# Manim examples updaters and graphs

Verified ManimCE 0.22 examples to copy, one feature each: ValueTracker with a DecimalNumber counter, dt updaters, always_redraw, TracedPath, Axes with plot and get_graph_label, area under a curve and Riemann rectangles, a dot moving along a graph, coordinate labels, and apply_function on a NumberPlane.

Each example is a whole script for the python tool, rendered with ManimCE 0.22.1 through `manim_render` and checked frame by frame (a test runs them all); then `draw_custom` `{"from_workspace": "<out>.frames"}`. Docstring = alt text, `# Teaches:` = what it shows, `# Gotcha:` = the mistake it avoids. Examples adapted from the ManimCE docs (MIT). Read one section: `find_wiki` action `read`, target `Manual/Agent/Manim examples updaters and graphs#<Section>`. Reference: [[Manual/Agent/Manim graphs and 3D]].

## ValueTracker and a counter

```python
from manim import *
from outis_anim import manim_render

class Counter(Scene):
    """A bar grows to 80 per cent while the number beside it counts up from 0 to 80."""
    # Teaches: a ValueTracker holds a number you animate; updaters read it every frame (bar width, DecimalNumber value).
    # Gotcha: animate the tracker (t.animate.set_value), not the things that follow it; a plain number in a lambda is read once.
    def construct(self):
        t = ValueTracker(0)
        frame = Rectangle(width=8, height=0.8, color=WHITE).shift(0.5 * DOWN)
        bar = always_redraw(lambda: Rectangle(width=max(0.01, 8 * t.get_value() / 100), height=0.8, color=BLUE,
                                              fill_opacity=0.9, stroke_width=0).align_to(frame, LEFT).match_y(frame))
        num = DecimalNumber(0, num_decimal_places=0, unit=r"\%", font_size=72).next_to(frame, UP, buff=0.5)
        num.add_updater(lambda m: m.set_value(t.get_value()))
        self.add(frame, bar, num)
        self.play(t.animate.set_value(80), run_time=3, rate_func=smooth)
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Counter", out="counter")
```

## dt updaters and TracedPath

```python
from manim import *
from outis_anim import manim_render

class Orbit(Scene):
    """A dot circles the centre on an arm, leaving a fading yellow trail."""
    # Teaches: add_updater(lambda m, dt: ...) runs every frame with the frame time; TracedPath draws where a point has been.
    # Gotcha: updaters only run while time passes (play or wait); scale motion by dt so it does not depend on fps.
    def construct(self):
        arm = Line(ORIGIN, 2.5 * RIGHT, color=GREY_B)
        arm.add_updater(lambda m, dt: m.rotate(1.2 * dt, about_point=ORIGIN))
        dot = Dot(color=YELLOW).scale(1.5)
        dot.add_updater(lambda m: m.move_to(arm.get_end()))
        trail = TracedPath(dot.get_center, stroke_color=YELLOW, stroke_width=6, dissipating_time=1.5)
        self.add(trail, arm, dot, Dot(ORIGIN))
        self.wait(5)

if __name__ == "__main__":
    manim_render(scene="Orbit", out="orbit")
```

## always_redraw

```python
from manim import *
from outis_anim import manim_render

class Rubber(Scene):
    """A dot moves around a square path while a line from the centre and its length label follow it."""
    # Teaches: always_redraw(lambda: ...) rebuilds a mobject every frame from the current state of others.
    # Gotcha: build only small things in it (a line, a label); rebuilding a big plot every frame is slow.
    def construct(self):
        dot = Dot(2 * RIGHT, color=RED).scale(1.5)
        line = always_redraw(lambda: Line(ORIGIN, dot.get_center(), color=BLUE, stroke_width=6))
        label = always_redraw(lambda: DecimalNumber(np.linalg.norm(dot.get_center()), font_size=40)
                              .next_to(dot, UR, buff=0.1))
        self.add(Dot(ORIGIN), line, dot, label)
        for p in (2 * RIGHT + 2 * UP, 2 * LEFT + 2 * UP, 2 * LEFT, 2 * RIGHT):
            self.play(dot.animate.move_to(p), run_time=0.8)
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Rubber", out="rubber")
```

## Axes plot and graph labels

```python
from manim import *
from outis_anim import manim_render

class SinCos(Scene):
    """Sine and cosine on labelled axes from minus 2 pi to 2 pi, each curve named beside it."""
    # Teaches: Axes(x_range, y_range, lengths), ax.plot(f), ax.get_graph_label(graph, tex, x_val, direction), add_coordinates for tick numbers.
    # Gotcha: a plain string in the add_coordinates dict is Tex text mode (r"\pi" fails with Missing $ inserted): pass MathTex; a plot is not clipped to y_range.
    def construct(self):
        ax = Axes(x_range=[-2 * PI, 2 * PI, PI / 2], y_range=[-1.5, 1.5, 0.5], x_length=11, y_length=5, tips=False)
        ax.add_coordinates({v: MathTex(t) for v, t in ((-2 * PI, r"-2\pi"), (-PI, r"-\pi"), (PI, r"\pi"), (2 * PI, r"2\pi"))},
                           [-1, 1])   # own tick labels: a dict of value -> mobject
        sin = ax.plot(np.sin, color=BLUE)
        cos = ax.plot(np.cos, color=RED)
        labels = VGroup(ax.get_graph_label(sin, r"\sin x", x_val=-PI / 2, direction=DOWN),
                        ax.get_graph_label(cos, r"\cos x", x_val=-2 * PI, direction=UP))
        self.add(ax)
        self.play(Create(sin), Create(cos), run_time=2)
        self.play(FadeIn(labels))
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="SinCos", out="sin_cos")
```

## Area and Riemann rectangles

```python
from manim import *
from outis_anim import manim_render

class Integral(Scene):
    """Rectangles under a parabola get thinner until they become the shaded area under the curve."""
    # Teaches: ax.get_riemann_rectangles(graph, x_range, dx) and ax.get_area(graph, x_range); Transform between them.
    # Gotcha: get_area takes x_range as a list [a, b]; fill comes from color + opacity, not fill_opacity.
    def construct(self):
        ax = Axes(x_range=[0, 4, 1], y_range=[0, 6, 2], x_length=9, y_length=5.5, tips=False).add_coordinates()
        f = ax.plot(lambda x: 0.3 * x ** 2 + 1, x_range=[0, 4], color=YELLOW)
        rects = ax.get_riemann_rectangles(f, x_range=[0.5, 3.5], dx=0.5, color=[BLUE, GREEN], fill_opacity=0.7)
        self.add(ax, f, rects)
        for dx in (0.25, 0.1):
            self.play(Transform(rects, ax.get_riemann_rectangles(f, x_range=[0.5, 3.5], dx=dx, color=[BLUE, GREEN],
                                                                 fill_opacity=0.7)))
        self.play(ReplacementTransform(rects, ax.get_area(f, [0.5, 3.5], color=BLUE, opacity=0.6)))
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Integral", out="integral")
```

## A dot along a graph

```python
from manim import *
from outis_anim import manim_render

class Slide(Scene):
    """A dot slides down a parabola to its lowest point, with a dashed drop line to the x axis and its x value at the top."""
    # Teaches: ValueTracker x + ax.c2p(x, f(x)) (axes coordinates to screen point); ax.get_vertical_line for the drop line.
    # Gotcha: Dot(point) takes screen coordinates: always go through ax.c2p, never pass (x, f(x)) straight.
    def construct(self):
        ax = Axes(x_range=[0, 10, 1], y_range=[0, 50, 10], x_length=10, y_length=5.5, tips=False).add_coordinates()
        f = lambda x: 2 * (x - 5) ** 2
        graph = ax.plot(f, x_range=[0, 10], color=MAROON)
        x = ValueTracker(0.5)
        dot = always_redraw(lambda: Dot(ax.c2p(x.get_value(), f(x.get_value())), color=YELLOW).scale(1.4))
        drop = always_redraw(lambda: ax.get_vertical_line(ax.c2p(x.get_value(), f(x.get_value())), line_func=DashedLine))
        value = always_redraw(lambda: MathTex(f"x = {x.get_value():.1f}", font_size=56).to_edge(UP, buff=0.5))
        self.add(ax, graph, drop, dot, value)
        self.play(x.animate.set_value(5), run_time=3)
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Slide", out="slide")
```

## NumberPlane and apply_function

```python
from manim import *
from outis_anim import manim_render

class Warp(Scene):
    """A coordinate grid with an arrow to (2, 1) bends into curves as a non-linear map is applied to it."""
    # Teaches: NumberPlane as a grid, plane.c2p for points on it, plane.animate.apply_function(p -> new p).
    # Gotcha: call prepare_for_nonlinear_transform() first, or straight grid lines stay straight (too few points to bend).
    def construct(self):
        plane = NumberPlane(background_line_style={"stroke_opacity": 0.6})
        arrow = Arrow(plane.c2p(0, 0), plane.c2p(2, 1), buff=0, color=YELLOW)
        label = MathTex("(2, 1)").next_to(arrow.get_end(), UR, buff=0.1)
        self.add(plane, arrow, label)
        plane.prepare_for_nonlinear_transform()
        self.play(plane.animate.apply_function(lambda p: p + np.array([np.sin(p[1]), np.sin(p[0]), 0])), run_time=3)
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Warp", out="warp")
```

## Related

- [[Manual/Agent/Manim graphs and 3D]]: axes options, number planes, vector fields, data plots.
- [[Manual/Agent/Manim examples maths and geometry]]: MathTex parts, braces and geometry.
