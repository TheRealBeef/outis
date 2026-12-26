---
area: visuals
title: Manim examples basics
summary: "Verified ManimCE 0.22 examples to copy, one feature each: add versus play, placing with next_to / to_edge / arrange / align_to / shift / move_to, draw order and z_index, stroke versus fill and opacity, copies, VGroup versus Group, text fonts and when MathTex needs LaTeX."
aliases: [Manim basics examples, Manim layout examples]
---
# Manim examples basics

Verified ManimCE 0.22 examples to copy, one feature each: add versus play, placing with next_to / to_edge / arrange / align_to / shift / move_to, draw order and z_index, stroke versus fill and opacity, copies, VGroup versus Group, text fonts and when MathTex needs LaTeX.

Each example is a whole script for the python tool: run it as is, then `draw_custom` `{"from_workspace": "<out>.frames"}`. Every one was rendered with ManimCE 0.22.1 through `manim_render` and its frames checked; a test runs them all. The docstring is the alt text, `# Teaches:` says what it shows, `# Gotcha:` the mistake it avoids. Examples adapted from the ManimCE docs (MIT). Read one section: `find_wiki` action `read`, target `Manual/Agent/Manim examples basics#<Section>`. More examples: [[Manual/Agent/Manim examples animations and timing]], [[Manual/Agent/Manim examples updaters and graphs]], [[Manual/Agent/Manim examples maths and geometry]], [[Manual/Agent/Manim examples tables charts and code]], [[Manual/Agent/Manim examples camera and 3D]]. The reference: [[Manual/Agent/Manim]].

## Add versus play

```python
from manim import *
from outis_anim import manim_render

class AddVersusPlay(Scene):
    """A title is on screen from the start; a circle is then drawn and a square fades in beside it."""
    # Teaches: self.add shows a mobject at once (no time passes); self.play animates it in over run_time.
    # Gotcha: a scene that only adds and never plays or waits writes no frames; add the subject first so frame 0 is not empty.
    def construct(self):
        title = Text("add, then play", font_size=48).to_edge(UP, buff=0.8)
        self.add(title)
        circle = Circle(radius=1.2, color=BLUE).shift(2 * LEFT)
        square = Square(side_length=2.2, color=GREEN, fill_opacity=0.6).shift(2 * RIGHT)
        self.play(Create(circle))
        self.play(FadeIn(square, shift=UP))
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="AddVersusPlay", out="add_versus_play")
```

## Placing mobjects

```python
from manim import *
from outis_anim import manim_render

class Placing(Scene):
    """A row of three boxes under a title, a label under the middle box, a dot level with the boxes' tops and a star in the corner."""
    # Teaches: to_edge / to_corner for the frame, arrange for rows, next_to for neighbours, align_to for a shared edge, shift / move_to for points.
    # Gotcha: every call returns the mobject, so chain them; next_to places beside the other's bounding box, not its centre.
    def construct(self):
        title = Text("Placing", font_size=56).to_edge(UP, buff=0.8)
        boxes = VGroup(*[Square(side_length=s, color=c) for s, c in ((1.2, BLUE), (2.0, TEAL), (1.6, GREEN))])
        boxes.arrange(RIGHT, buff=0.6, aligned_edge=DOWN).move_to(0.3 * DOWN)
        label = Text("next_to(box, DOWN)", font_size=32).next_to(boxes[1], DOWN, buff=0.3)
        dot = Dot(color=YELLOW).shift(5 * RIGHT).align_to(boxes[1], UP)
        star = Star(color=GOLD, fill_opacity=1).scale(0.4).to_corner(DL, buff=0.8)
        self.add(title, boxes)
        self.play(FadeIn(label), GrowFromCenter(dot), SpinInFromNothing(star))
        self.play(star.animate.shift(3 * RIGHT))
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Placing", out="placing")
```

## Draw order and z_index

```python
from manim import *
from outis_anim import manim_render

class DrawOrder(Scene):
    """Three overlapping discs; the blue one, added first, rises to the front."""
    # Teaches: later add / play draws on top; set_z_index overrides the add order.
    # Gotcha: z_index works between mobjects in the scene, not inside one VGroup's own parts; set it on the mobject you see.
    def construct(self):
        a = Circle(radius=1.4, color=BLUE, fill_opacity=1).shift(1.2 * LEFT)
        b = Circle(radius=1.4, color=GREEN, fill_opacity=1)
        c = Circle(radius=1.4, color=RED, fill_opacity=1).shift(1.2 * RIGHT)
        self.add(a, b, c)   # c on top
        self.wait(0.5)
        self.play(a.animate.set_z_index(1))   # a jumps to the front
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="DrawOrder", out="draw_order")
```

## Stroke fill and opacity

```python
from manim import *
from outis_anim import manim_render

class StrokeAndFill(Scene):
    """Four squares: outline only, filled, half see-through, and faded as a whole."""
    # Teaches: shapes start as an outline (stroke) with no fill; set_fill(colour, opacity) fills; set_opacity changes both.
    # Gotcha: Square(color=RED) colours only the stroke until fill_opacity > 0; Text and MathTex are fills, so set_stroke on them makes them bold, not outlined.
    def construct(self):
        sq = [Square(side_length=2, color=RED) for _ in range(4)]
        sq[1].set_fill(RED, opacity=1)
        sq[2].set_fill(RED, opacity=0.4).set_stroke(WHITE, width=6)
        sq[3].set_fill(RED, opacity=1)
        row = VGroup(*sq).arrange(RIGHT, buff=0.6)
        names = VGroup(*[Text(t, font_size=28).next_to(s, DOWN) for t, s in zip(("stroke", "fill", "fill 0.4", "opacity"), sq)])
        self.add(row, names)
        self.play(sq[3].animate.set_opacity(0.25))
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="StrokeAndFill", out="stroke_and_fill")
```

## Copies

```python
from manim import *
from outis_anim import manim_render

class Copies(Scene):
    """A blue square stays on the left while its copy moves right and turns orange."""
    # Teaches: .copy() makes a new mobject; plain assignment (b = a) is the same object under two names.
    # Gotcha: b = a; b.shift(RIGHT) moves a too, and adding it twice shows it once.
    def construct(self):
        a = Square(side_length=2, color=BLUE, fill_opacity=0.8).shift(3 * LEFT)
        b = a.copy()
        self.add(a, b)
        self.play(b.animate.shift(6 * RIGHT).set_fill(ORANGE))
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Copies", out="copies")
```

## VGroup versus Group

```python
from manim import *
from outis_anim import manim_render

class Groups(Scene):
    """A grey gradient picture with a framed caption under it, moved up together."""
    # Teaches: VGroup holds vector mobjects (shapes, Text, MathTex); Group holds anything, including ImageMobject.
    # Gotcha: VGroup(image, ...) raises TypeError; an ImageMobject cannot Create or Write, only FadeIn / move / scale.
    def construct(self):
        pixels = np.uint8([[i * 255 // 63 for i in range(64)] for _ in range(32)])
        picture = ImageMobject(pixels).scale_to_fit_width(5)
        caption = VGroup(Text("a gradient", font_size=36), Square(0.5, color=YELLOW)).arrange(RIGHT)
        caption.next_to(picture, DOWN)
        both = Group(picture, caption).move_to(0.5 * DOWN)
        self.add(both)
        self.play(both.animate.shift(UP).scale(0.8))
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Groups", out="groups")
```

## Text fonts and LaTeX

```python
from manim import *
from outis_anim import manim_render

class Fonts(Scene):
    """Plain text in the sandbox fonts, a bold and coloured markup line, and one equation set by LaTeX."""
    # Teaches: Text (Pango) for words, MarkupText for mixed styles, MathTex only for maths.
    # Gotcha: a font that is not installed falls back silently; the sandbox has DejaVu Sans / Mono, Liberation Sans, Noto Sans / Serif. MathTex runs LaTeX (slower, LaTeX errors); plain words never need it.
    def construct(self):
        lines = VGroup(
            Text("DejaVu Sans", font="DejaVu Sans", font_size=40),
            Text("Noto Serif", font="Noto Serif", font_size=40),
            Text("DejaVu Sans Mono", font="DejaVu Sans Mono", font_size=40),
            MarkupText('<b>bold</b> and <span fgcolor="#58C4DD">blue</span>', font_size=40),
            MathTex(r"e^{i\pi} + 1 = 0", font_size=56),
        ).arrange(DOWN, buff=0.4)
        self.add(lines[:3])
        self.play(Write(lines[3]), Write(lines[4]))
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Fonts", out="fonts")
```

## Related

- [[Manual/Agent/Manim]]: the render call, timing, MathTex rules, errors.
- [[Manual/Agent/Manim objects]]: every mobject by name and the placing calls.
- [[Manual/Agent/Guides/Manim route]]: script to Gallery, video and storyboard.
