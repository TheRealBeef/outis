---
area: visuals
title: Manim examples maths and geometry
summary: "Verified ManimCE 0.22 examples to copy, one feature each: colouring parts of MathTex, isolating parts so TransformMatchingTex moves them, Brace and BraceLabel, angles with Angle and RightAngle, Line, DashedLine, Arrow and Polygon, and BooleanOps (Union, Intersection, Difference, Exclusion)."
aliases: [Manim MathTex examples, Manim geometry examples]
---
# Manim examples maths and geometry

Verified ManimCE 0.22 examples to copy, one feature each: colouring parts of MathTex, isolating parts so TransformMatchingTex moves them, Brace and BraceLabel, angles with Angle and RightAngle, Line, DashedLine, Arrow and Polygon, and BooleanOps (Union, Intersection, Difference, Exclusion).

Each example is a whole script for the python tool, rendered with ManimCE 0.22.1 through `manim_render` and checked frame by frame (a test runs them all); then `draw_custom` `{"from_workspace": "<out>.frames"}`. Docstring = alt text, `# Teaches:` = what it shows, `# Gotcha:` = the mistake it avoids. Examples adapted from the ManimCE docs (MIT). Read one section: `find_wiki` action `read`, target `Manual/Agent/Manim examples maths and geometry#<Section>`. MathTex rules: [[Manual/Agent/Manim#MathTex and Tex]].

## Colouring MathTex parts

```python
from manim import *
from outis_anim import manim_render

class Colours(Scene):
    """The equation E = mc squared with E in yellow, m in blue and c in red; each coloured part pulses in turn."""
    # Teaches: substrings_to_isolate splits the formula at those strings, then set_color_by_tex colours each part.
    # Gotcha: set_color_by_tex colours the whole part that contains the string; without isolating, "c" colours everything in its part.
    def construct(self):
        eq = MathTex("E = m c^2", substrings_to_isolate=["E", "m", "c"], font_size=120)
        eq.set_color_by_tex("E", YELLOW).set_color_by_tex("m", BLUE).set_color_by_tex("c", RED)
        self.add(eq)
        self.play(LaggedStart(*[Indicate(eq.get_part_by_tex(t)) for t in ("E", "m", "c")], lag_ratio=0.5))
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Colours", out="colours")
```

## TransformMatchingTex with isolated parts

```python
from manim import *
from outis_anim import manim_render

class Rearrange(Scene):
    """a squared plus b squared equals c squared is rearranged to a squared equals c squared minus b squared; each term travels to its new place."""
    # Teaches: pass the formula as separate strings (or isolate them); TransformMatchingTex moves parts with the same tex string.
    # Gotcha: a part whose string changes ("+" -> "-") cross-fades; name it with key_map={"+": "-"} so it travels too.
    def construct(self):
        a = MathTex("a^2", "+", "b^2", "=", "c^2", font_size=96)
        b = MathTex("a^2", "=", "c^2", "-", "b^2", font_size=96)
        self.add(a)
        self.wait(0.5)
        self.play(TransformMatchingTex(a, b, key_map={"+": "-"}), run_time=2)
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Rearrange", out="rearrange")
```

## Brace and BraceLabel

```python
from manim import *
from outis_anim import manim_render

class Braces(Scene):
    """A sloping orange line with a brace under it labelled horizontal distance and a brace along it labelled length."""
    # Teaches: Brace(m, direction) + get_text / get_tex; BraceLabel(m, tex, direction) does both; any direction vector works.
    # Gotcha: Brace hugs the bounding box, so for a sloping line give the perpendicular direction, else it braces the box edge.
    def construct(self):
        line = Line([-3, -1, 0], [3, 1, 0], color=ORANGE, stroke_width=6)
        under = Brace(line, DOWN)
        under_text = under.get_text("horizontal distance")
        normal = line.copy().rotate(PI / 2).get_unit_vector()
        along = BraceLabel(line, r"\sqrt{x^2 + y^2}", brace_direction=normal)
        self.add(line)
        self.play(GrowFromCenter(under), FadeIn(under_text))
        self.play(FadeIn(along))
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Braces", out="braces")
```

## Angles lines and polygons

```python
from manim import *
from outis_anim import manim_render

class Triangle345(Scene):
    """A right triangle with the right angle marked, an arc and theta at one corner, a dashed line from the right angle to the middle of the hypotenuse, and an arrow naming the hypotenuse."""
    # Teaches: Polygon(points), Line, DashedLine, Arrow, Angle(line1, line2) with a label, RightAngle(line1, line2).
    # Gotcha: Angle measures from line1 to line2 counter-clockwise; quadrant=(-1, 1) or other_angle=True picks the other side.
    def construct(self):
        A, B, C = np.array([-3, -1.5, 0]), np.array([3, -1.5, 0]), np.array([3, 1.5, 0])
        tri = Polygon(A, B, C, color=BLUE, fill_opacity=0.2)
        base, side, hyp = Line(A, B), Line(B, C), Line(A, C)
        right = RightAngle(Line(B, A), Line(B, C), length=0.4, color=YELLOW)
        theta = Angle(base, hyp, radius=1.0, color=GREEN)
        theta_label = MathTex(r"\theta").move_to(Angle(base, hyp, radius=1.4).point_from_proportion(0.5))
        median = DashedLine(B, hyp.get_center(), color=GREY_B)
        arrow = Arrow([-1, 2.5, 0], hyp.point_from_proportion(0.5), buff=0.1, color=RED)
        note = Text("hypotenuse", font_size=32).next_to(arrow.get_start(), UP)
        self.add(tri)
        self.play(Create(right), Create(theta), Write(theta_label), Create(median))
        self.play(GrowArrow(arrow), FadeIn(note))
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Triangle345", out="triangle_345")
```

## BooleanOps

```python
from manim import *
from outis_anim import manim_render

class Booleans(Scene):
    """Two overlapping ellipses, then their union, intersection, difference and exclusion side by side with names."""
    # Teaches: Union / Intersection / Difference / Exclusion of VMobjects make new shapes (style keywords like any shape).
    # Gotcha: the inputs stay where they are; the result is a new mobject, so add or animate it and place it yourself.
    def construct(self):
        e1 = Ellipse(width=3, height=4, color=BLUE, fill_opacity=0.4).shift(0.8 * LEFT + UP)
        e2 = e1.copy().set_color(RED).shift(1.6 * RIGHT)
        self.add(e1, e2)
        self.wait(0.5)
        ops = [Union(e1, e2, color=ORANGE, fill_opacity=0.7), Intersection(e1, e2, color=GREEN, fill_opacity=0.7),
               Difference(e1, e2, color=PINK, fill_opacity=0.7), Exclusion(e1, e2, color=YELLOW, fill_opacity=0.7)]
        names = ("Union", "Intersection", "Difference", "Exclusion")
        row = VGroup(*[o.scale(0.4) for o in ops]).arrange(RIGHT, buff=2.0).to_edge(DOWN, buff=1.2)
        labels = VGroup(*[Text(n, font_size=28).next_to(r, DOWN, buff=0.25) for n, r in zip(names, row)])
        self.play(LaggedStart(*[FadeIn(r, shift=DOWN) for r in row], lag_ratio=0.3),
                  e1.animate.scale(0.6).to_edge(UP, buff=0.5).shift(0.5 * LEFT),
                  e2.animate.scale(0.6).to_edge(UP, buff=0.5).shift(0.5 * RIGHT), run_time=2)
        self.play(FadeIn(labels))
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Booleans", out="booleans")
```

## Related

- [[Manual/Agent/Manim#MathTex and Tex]]: raw strings, packages, matching parts.
- [[Manual/Agent/Manim objects]]: every shape and line by name.
- [[Manual/Agent/Manim examples tables charts and code]]: tables, code, charts and networks.
