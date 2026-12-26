---
area: visuals
title: Manim examples animations and timing
summary: "Verified ManimCE 0.22 examples to copy, one feature each: which animation brings a mobject in, Transform versus ReplacementTransform versus become, .animate chains and why a turn needs Rotate, run_time and rate_func, LaggedStart / AnimationGroup / Succession, and wait as a hold."
aliases: [Manim animation examples, Manim timing examples]
---
# Manim examples animations and timing

Verified ManimCE 0.22 examples to copy, one feature each: which animation brings a mobject in, Transform versus ReplacementTransform versus become, .animate chains and why a turn needs Rotate, run_time and rate_func, LaggedStart / AnimationGroup / Succession, and wait as a hold.

Each example is a whole script for the python tool, rendered with ManimCE 0.22.1 through `manim_render` and checked frame by frame (a test runs them all); then `draw_custom` `{"from_workspace": "<out>.frames"}`. Docstring = alt text, `# Teaches:` = what it shows, `# Gotcha:` = the mistake it avoids. Examples adapted from the ManimCE docs (MIT). Read one section: `find_wiki` action `read`, target `Manual/Agent/Manim examples animations and timing#<Section>`. Basics first: [[Manual/Agent/Manim examples basics]].

## Bringing mobjects in

```python
from manim import *
from outis_anim import manim_render

class Entrances(Scene):
    """A circle is drawn, a word is written, a square fades up and a star grows from its centre."""
    # Teaches: Create draws outlines, Write writes text and maths, FadeIn(shift=) slides in, GrowFromCenter scales up.
    # Gotcha: Write on a filled shape or Create on Text both work but look wrong; ImageMobject takes only FadeIn.
    def construct(self):
        title = Text("Four entrances", font_size=48).to_edge(UP, buff=0.8)
        self.add(title)
        c = Circle(radius=1, color=BLUE).shift(4.5 * LEFT)
        w = Text("Write", font_size=56).shift(1.5 * LEFT)
        s = Square(side_length=2, color=GREEN, fill_opacity=0.7).shift(1.5 * RIGHT)
        st = Star(color=GOLD, fill_opacity=1).shift(4.5 * RIGHT)
        self.play(Create(c), run_time=0.8)
        self.play(Write(w), run_time=0.8)
        self.play(FadeIn(s, shift=UP), run_time=0.8)
        self.play(GrowFromCenter(st), run_time=0.8)
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Entrances", out="entrances")
```

## Transform ReplacementTransform and become

```python
from manim import *
from outis_anim import manim_render

class Morphs(Scene):
    """Left: a square morphs into a circle and keeps moving; right: a square is replaced by a triangle, which moves; below: a dot jumps into a star."""
    # Teaches: Transform(a, b) reshapes a into b and a stays the one on screen; ReplacementTransform(a, b) swaps b in; a.become(b) changes a at once.
    # Gotcha: after Transform(a, b), animating b does nothing visible (b was never added); keep using a, or use ReplacementTransform and then b.
    def construct(self):
        a = Square(color=BLUE, fill_opacity=0.6).shift(3 * LEFT + UP)
        b = Circle(color=BLUE, fill_opacity=0.6).shift(3 * LEFT + UP)
        c = Square(color=GREEN, fill_opacity=0.6).shift(3 * RIGHT + UP)
        d = Triangle(color=GREEN, fill_opacity=0.6).scale(1.2).shift(3 * RIGHT + UP)
        dot = Dot(2 * DOWN, color=YELLOW).scale(2)
        self.add(a, c, dot)
        self.play(Transform(a, b), ReplacementTransform(c, d))
        self.play(a.animate.shift(DOWN), d.animate.shift(DOWN))   # a (now round) and d move
        dot.become(Star(color=YELLOW, fill_opacity=1).scale(0.6).move_to(dot))
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Morphs", out="morphs")
```

## Animate chains and Rotate

```python
from manim import *
from outis_anim import manim_render

class TurnRight(Scene):
    """Two arrows turn half a circle: the left one shrinks through the middle, the right one turns round properly."""
    # Teaches: .animate interpolates start and end points in a straight line; Rotate turns through every angle in between.
    # Gotcha: m.animate.rotate(PI) collapses through the centre; use Rotate(m, PI) (or about_point=) for a turn.
    def construct(self):
        left = Arrow(LEFT, RIGHT, color=RED, buff=0).scale(1.5).shift(3 * LEFT)
        right = Arrow(LEFT, RIGHT, color=GREEN, buff=0).scale(1.5).shift(3 * RIGHT)
        names = VGroup(Text(".animate.rotate(PI)", font_size=32).next_to(left, DOWN, buff=1.5),
                       Text("Rotate(m, PI)", font_size=32).next_to(right, DOWN, buff=1.5))
        self.add(left, right, names)
        self.play(left.animate.rotate(PI), Rotate(right, PI), run_time=2)
        self.play(right.animate.shift(UP).set_color(TEAL))   # a chain: one interpolation of move + colour
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="TurnRight", out="turn_right")
```

## run_time and rate_func

```python
from manim import *
from outis_anim import manim_render

class Easing(Scene):
    """Three dots race the same distance in the same time: steady, eased in and out, and there and back."""
    # Teaches: run_time sets seconds per play; rate_func shapes the motion (linear, smooth (default), there_and_back, rush_into, rush_from).
    # Gotcha: rate_func goes on play (or on one animation), not on the mobject; there_and_back ends where it started.
    def construct(self):
        funcs = (("linear", linear), ("smooth", smooth), ("there_and_back", there_and_back))
        dots = VGroup(*[Dot(color=c).scale(1.5) for c in (BLUE, GREEN, YELLOW)]).arrange(DOWN, buff=1.2).shift(2.5 * LEFT)
        names = VGroup(*[Text(n, font_size=32).next_to(d, LEFT) for (n, _f), d in zip(funcs, dots)])
        self.add(dots, names)
        self.play(*[d.animate(rate_func=f).shift(7.5 * RIGHT) for d, (_n, f) in zip(dots, funcs)], run_time=3)
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Easing", out="easing")
```

## LaggedStart AnimationGroup and Succession

```python
from manim import *
from outis_anim import manim_render

class Staggered(Scene):
    """A row of five squares rises one after another, then they turn blue all together, then the first and last fade in sequence."""
    # Teaches: LaggedStart(*anims, lag_ratio) staggers starts; AnimationGroup runs together; Succession runs one after another inside one play.
    # Gotcha: pass the animations unpacked (*list); lag_ratio=1 is fully one by one, 0 all at once.
    def construct(self):
        row = VGroup(*[Square(side_length=1, color=WHITE, fill_opacity=0.5) for _ in range(5)]).arrange(RIGHT, buff=0.4)
        self.add(row)
        self.play(LaggedStart(*[s.animate.shift(UP) for s in row], lag_ratio=0.3), run_time=2)
        self.play(AnimationGroup(*[s.animate.set_fill(BLUE, 0.9) for s in row]))
        self.play(Succession(FadeOut(row[0]), FadeOut(row[-1])), run_time=1.5)
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Staggered", out="staggered")
```

## wait as a hold

```python
from manim import *
from outis_anim import manim_render

class Holds(Scene):
    """An equation holds for two seconds, then its answer is boxed and held again."""
    # Teaches: self.wait(s) holds the picture for s seconds; a still hold is one frame shown longer (frames.json durations_ms), the video repeats it.
    # Gotcha: without a wait after the last play the clip ends on that frame with no pause (a loop jumps straight back); scene length = play run times + waits.
    def construct(self):
        eq = MathTex("3", "+", "4", "=", "7", font_size=96)
        self.add(eq)   # on screen from frame 0 (the poster)
        self.wait(2)
        box = SurroundingRectangle(eq[4], color=YELLOW, buff=0.15)
        self.play(Create(box))
        self.wait(1)

if __name__ == "__main__":
    manim_render(scene="Holds", out="holds")
```

## Related

- [[Manual/Agent/Manim#L3 animations, timing and updaters]]: every animation class by purpose.
- [[Manual/Agent/Manim examples updaters and graphs]]: motion driven by values and updaters.
