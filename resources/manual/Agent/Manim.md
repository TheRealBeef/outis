---
size_goal_exceeded: "the one Manim reference by level, with the render call, its timing (holds) and its error texts; the examples must stay whole to run as written"
area: visuals
title: Manim
summary: "Agent reference for ManimCE 0.22 in the sandbox by level: render a working scene, frame units and sizes, animations, timing, updaters and MathTex, your own code and data; errors with their fixes; every example renders as written."
aliases: [ManimCE, Manim reference]
---
# Manim

Agent reference for ManimCE 0.22 in the sandbox by level: render a working scene, frame units and sizes, animations, timing, updaters and MathTex, your own code and data; errors with their fixes; every example renders as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Manim#<Section>`. Shapes, text, placing and groups: [[Manual/Agent/Manim objects]]. Axes, plots, camera and 3D: [[Manual/Agent/Manim graphs and 3D]]. From script to Gallery, video or storyboard: [[Manual/Agent/Guides/Manim route]].

## Procedure

1. Maths on screen (equation steps, LaTeX, morphs, function plots, geometry, 3D) is Manim's; drawings and characters are not ([[Manual/Agent/Guides/Code routes]]).
2. L1: start from a working scene (`draw_custom` `about=manim`, or the examples here) and change only its text and names.
3. Write one `.py` with the scene class and `manim_render(...)` under `if __name__ == "__main__":`; run it with the python tool (one call, draft quality).
4. Fix only what is wrong, one level at a time: numbers (L2), animations / timing / updaters (L3), your own classes and data (L4).
5. `draw_custom` `{"from_workspace": "<out>.frames"}`; later tries add `"replace": "<id>"`; the kept version renders once with `quality="final"`, then the same call with `replace` swaps it in.

## L1 render a working scene

Scene classes plus `manim_render` under the `__main__` guard (manim imports the file again); run with the python tool. It keeps the scene as `<out>.py`, writes `<out>.frames/` (RGBA PNG + `frames.json`) and `<out>.mp4` (`<out>.mov` with alpha when `transparent=True`), and prints the next step.

```python
from manim import *
from outis_anim import manim_render

class Hello(Scene):
    """The word Hello, underlined in blue."""
    def construct(self):
        title = Text("Hello", font_size=96)
        self.add(title)   # on screen from frame 0
        self.play(Create(Underline(title, color=BLUE)), run_time=1.5)
        self.wait(0.5)

if __name__ == "__main__":
    info = manim_render(scene="Hello", out="hello")
    assert info["count"] > 0 and info["video"].endswith(".mp4")
```

```json draw_custom
{"from_workspace": "hello.frames"}
```

- Same with the source as text: `manim_render(SRC, scene="Hello", out="hello")`, `SRC` = the scene without the `__main__` block, as a raw string (the examples below).
- `manim_render(script=None, scene=None, quality=None, fps=None, transparent=False, out=None, frames=True, video=True, title="", alt="", loop=True, timeout=None)`: `script` = source text or a `.py` path (None = this file); `scene` = class name (needed when there are several); `quality` `draft` (640x360, 8 fps) | `final` (1920x1080, 60 fps), default the user's Visuals setting; `fps` (above 0, at most 60) overrides; `transparent` = alpha; `out` = base name (default the scene name); `frames` / `video` switch the outputs; `title` / `alt` go into `frames.json` (no `alt` = the class docstring); `loop` = Gallery playback loops; `timeout` = seconds for manim and ffmpeg each (then `cut off at timeout=N s`).
- Returns `{frames, video, fps, count, duration, width, height, quality}`: `count` = distinct frames, `duration` = seconds. A still `self.wait()` is one frame held for the wait (`frames.json` `durations_ms`; the video repeats it); nothing moving at all = a still. Leading blank frames (a scene that starts by drawing from nothing) are replaced by the first drawn frame.
- Look at a draft once: `contact_sheet("hello.frames")` from outis_anim makes one sheet for `inspect_media` ([[Manual/Agent/outis_anim helpers#Checking frames]]).

## L2 numbers

- Frame 14.22 x 8 units (16:9), origin at the centre, y up; edges `config.frame_width / 2` = 7.11, `config.frame_height / 2` = 4.
- Directions `UP DOWN LEFT RIGHT`, `UL UR DL DR`, `ORIGIN`, `IN OUT` (z); multiply: `2 * LEFT + UP`. Angles in radians: `PI`, `TAU`, `30 * DEGREES`.
- Background black; `self.camera.background_color = "#101820"` in `construct`, or `transparent=True` in the call.
- Readable at 1080p: `Text` font_size 32+ (titles 48-60), `MathTex` scale 1+ (1.5-2 for the main equation); labels `next_to` what they name; `buff >= 0.8` at edges; fill about 3/4 of the width. `draw_custom` notes an empty frame 0 or tiny letters.
- Frame 0 is the poster and `Write` / `Create` start from nothing: `self.add(...)` the subject first, then animate.
- Times: `run_time` per `play` (default 1 s), `self.wait(s)`; scene length = play run times + waits. Draft at 8 fps while trying. draw_custom keeps 60 fps at 30 and takes 3000 frames (a hold counts once): over ~100 s use the `.mp4`.

## L3 animations, timing and updaters

The motion itself: which animation, its easing and order, and things that follow a value.

### Animations

`self.play(a, b, run_time=2)` plays them together; `self.add(m)` / `self.remove(m)` show or hide at once.

- In: `Create`, `Write` (text / maths), `DrawBorderThenFill`, `FadeIn(m, shift=UP, scale=0.8)`, `GrowFromCenter`, `GrowFromEdge(m, DOWN)`, `GrowArrow`, `SpinInFromNothing`, `AddTextLetterByLetter`. Out: `FadeOut(m, shift=DOWN)`, `Uncreate`, `Unwrite`, `ShrinkToCenter`.
- Change: `Transform(a, b)`, `ReplacementTransform(a, b)`, `TransformFromCopy(a, b)`, `FadeTransform(a, b)`, `TransformMatchingTex(eq1, eq2)`, `TransformMatchingShapes(t1, t2)`, `MoveToTarget(m)` (after `m.generate_target()` and edits to `m.target`), `Restore(m)` (after `m.save_state()`), `FadeToColor(m, RED)`.
- Move: `m.animate.shift(RIGHT).scale(0.5)` (one interpolation of the whole chain), `Rotate(m, angle=PI, about_point=ORIGIN)`, `MoveAlongPath(dot, path)`, `Rotating(m, angle=TAU, run_time=4)`.
- Attention: `Indicate(m)`, `Circumscribe(m, fade_out=True)`, `Flash(point)`, `Wiggle(m)`, `ApplyWave(m)`, `FocusOn(point)`, `ShowPassingFlash(path.copy().set_color(YELLOW), time_width=0.3)`. Numbers: `ChangeDecimalToValue(number, 42)`.

### Timing

- `rate_func` per animation (default `smooth`): `linear`, `smooth`, `rush_into`, `rush_from`, `slow_into`, `double_smooth`, `there_and_back`, `there_and_back_with_pause`, `wiggle`, `lingering`, `exponential_decay`, `running_start`; easings only through the module: `rate_functions.ease_<in|out|in_out>_<sine|quad|cubic|quart|quint|expo|circ|back|elastic|bounce>`.
- `m.animate(run_time=2, rate_func=linear)` times one animation inside a `play`.
- Staggered: `LaggedStart(*anims, lag_ratio=0.2)`, `AnimationGroup(*anims, lag_ratio=0)`, `Succession(*anims)` (one after another), `LaggedStartMap(FadeIn, group, lag_ratio=0.1)`.

```python
from outis_anim import manim_render

SRC = r'''
from manim import *

class Timing(Scene):
    """Four dots race with different rate functions, then flash in turn."""
    def construct(self):
        names = ("linear", "smooth", "ease_out_back", "there_and_back")
        funcs = (linear, smooth, rate_functions.ease_out_back, there_and_back)
        labels = VGroup(*[Text(n, font_size=36) for n in names]).arrange(DOWN, buff=0.7, aligned_edge=LEFT)
        labels.to_edge(LEFT, buff=0.8)
        dots = VGroup(*[Dot(radius=0.15, color=c).next_to(labels, RIGHT, buff=0.6).match_y(t)
                        for c, t in zip((RED, GOLD, GREEN, BLUE), labels)])
        tracks = VGroup(*[Line(d.get_center(), d.get_center() + 7 * RIGHT, color=GREY_D) for d in dots])
        self.add(tracks, labels, dots)
        self.play(*[d.animate(rate_func=f).shift(7 * RIGHT) for d, f in zip(dots, funcs)], run_time=2)
        self.play(Succession(*[Indicate(d) for d in dots]), run_time=2)
        self.wait(0.3)
'''
manim_render(SRC, scene="Timing", out="timing")
```

### Updaters and ValueTracker

- `m.add_updater(lambda mob, dt: mob.rotate(dt))` runs every frame (with `dt`) or `lambda mob: mob.next_to(other, UP)` (without); `m.clear_updaters()` stops them; `m.always.next_to(other, UP)` is the short form.
- `always_redraw(lambda: Line(a.get_center(), b.get_center()))` rebuilds a mobject each frame (keep it to the moving part).
- `ValueTracker(0)`: animate with `tracker.animate.set_value(5)`, read with `tracker.get_value()`; everything that reads it follows.
- An animation on `m` pauses `m`'s own updaters while it plays; updaters on other mobjects keep running.
- `TracedPath(dot.get_center, stroke_color=YELLOW, dissipating_time=0.5)` draws a trail (one point per frame: angular in an 8 fps draft, smooth at final).

```python
from outis_anim import manim_render

SRC = r'''
from manim import *

class Tracker(Scene):
    """A point goes once round a circle; the angle counts up beside it."""
    def construct(self):
        t = ValueTracker(0)
        circle = Circle(radius=2.8, color=GREY_B).shift(LEFT * 1.5)
        dot = always_redraw(lambda: Dot(circle.point_at_angle(t.get_value()), radius=0.12, color=YELLOW))
        spoke = always_redraw(lambda: Line(circle.get_center(), dot.get_center(), color=YELLOW))
        angle = MathTex(r"\theta =").scale(1.2).next_to(circle, RIGHT, buff=0.8)
        readout = DecimalNumber(0, num_decimal_places=2).scale(1.2).next_to(angle, RIGHT)
        readout.add_updater(lambda m: m.set_value(t.get_value()))
        trail = TracedPath(dot.get_center, stroke_color=BLUE, stroke_width=4)
        self.add(circle, trail, spoke, dot, angle, readout)
        self.play(t.animate.set_value(TAU), run_time=3, rate_func=linear)
        self.wait(0.3)
'''
manim_render(SRC, scene="Tracker", out="tracker")
```

## MathTex and Tex

- `MathTex(r"e^{i\pi} + 1 = 0")` is maths mode (`align*`: `&` aligns, `\\` breaks); `Tex(r"Area $= \pi r^2$")` is text with inline maths. Always raw strings.
- Parts: `MathTex("a^2", "+", "b^2", "=", "c^2")` -> `eq[0]` .. `eq[4]`; `{{ }}` splits one string: `MathTex(r"{{a}}^2 + {{b}}^2 = {{c}}^2")`.
- Colour: `tex_to_color_map={"x": YELLOW}`, `eq.set_color_by_tex("y", BLUE)` (part isolated: `substrings_to_isolate=["y"]`).
- Morphs: split both into the same parts, then `TransformMatchingTex(eq1, eq2)` (`key_map={"+": "-"}` pairs different strings); a term crossing the `=` lifts over it (below).
- Packages: amsmath, amssymb by default; more: `tpl = TexTemplate(); tpl.add_to_preamble(r"\usepackage{mathrsfs}")`, `MathTex(r"\mathscr{L}", tex_template=tpl)`. Sandbox packages: [[Manual/Agent/LaTeX#Packages in the sandbox]]. `Typst` / `MathTypst` are not installed.

```python
from outis_anim import manim_render

SRC = r'''
from manim import *

class Algebra(Scene):
    """2x + 3 = 11 solved step by step: the 3 crosses the equals sign, 11 - 3 becomes 8, then x = 4."""
    def construct(self):
        e1 = MathTex("2", "x", "+", "3", "=", "11").scale(2)
        e2 = MathTex("2", "x", "=", "11", "-", "3").scale(2)
        e3 = MathTex("2", "x", "=", "8").scale(2)
        e4 = MathTex("x", "=", "4").scale(2)
        for e in (e1, e2, e3, e4):
            e.set_color_by_tex("x", YELLOW)
        self.add(e1)
        self.wait(0.5)
        up = 0.9 * UP   # +3 lifts over the =, lands as -3
        self.play(e1[2:4].animate.shift(up), run_time=0.3)
        self.play(ReplacementTransform(e1[:2], e2[:2]), ReplacementTransform(e1[4:], e2[2:4]),
                  ReplacementTransform(e1[2:4], e2[4:].shift(up)))
        self.play(e2[4:].animate.shift(-up), run_time=0.3)
        self.wait(0.3)
        self.play(ReplacementTransform(e2[:3], e3[:3]), ReplacementTransform(e2[3:], e3[3]))
        self.wait(0.3)
        self.play(FadeOut(e3[0], shift=UP), ReplacementTransform(e3[1:], e4))
        self.play(Circumscribe(e4, fade_out=True))
        self.wait(0.3)
'''
manim_render(SRC, scene="Algebra", out="algebra")
```

## L4 your own code and data

Your own rate function, your own mobject class ([[Manual/Agent/Manim objects#L4 your own mobject]]) and values read from a workspace file; the scene runs with the scene file's folder as its working folder.

```python
import csv
from outis_anim import manim_render

with open("growth.csv", "w", newline="") as fh:   # stands in for the user's file
    csv.writer(fh).writerows([["year", "value"], [2020, 3], [2021, 5], [2022, 4], [2023, 7], [2024, 9]])

SRC = r'''
from manim import *
import csv

def soft_out(t):          # own rate function: f(0) = 0, f(1) = 1
    return 1 - (1 - t) ** 3

class Growth(Scene):
    """Yearly values from growth.csv drawn as a rising line, the last point marked."""
    def construct(self):
        with open("growth.csv") as fh:
            rows = [(int(r["year"]), float(r["value"])) for r in csv.DictReader(fh)]
        xs, ys = [r[0] for r in rows], [r[1] for r in rows]
        ax = Axes(x_range=[xs[0], xs[-1], 1], y_range=[0, 10, 2], x_length=10.5, y_length=5.5, tips=False,
                  x_axis_config={"include_numbers": True, "decimal_number_config": {"group_with_commas": False,
                                                                                  "num_decimal_places": 0}},
                  y_axis_config={"include_numbers": True})
        line = ax.plot_line_graph(x_values=xs, y_values=ys, line_color=TEAL, add_vertex_dots=True)
        last = Text(f"{ys[-1]:g}", font_size=40, color=TEAL).next_to(ax.c2p(xs[-1], ys[-1]), UL, buff=0.2)
        self.add(ax)
        self.play(Create(line), run_time=2, rate_func=soft_out)
        self.play(FadeIn(last, shift=UP * 0.3))
        self.wait(0.3)
'''
manim_render(SRC, scene="Growth", out="growth", transparent=True)
```

- `transparent=True` writes `growth.mov` (ProRes 4444, alpha) for an `edit_video` video clip drawn over other tracks.
- Several scenes in one file: render each with its own `scene=` and `out=`.
- Lay the scene out with the user before the final render: seed a storyboard from the script; panels follow its `play` calls ([[Manual/Agent/Guides/Code routes#Storyboard from a script]]).

```json manage_storyboard
{"action": "seed", "from": "growth.py", "scene": "Growth"}
```

## When to escalate

- L1 -> L2 when sizes, places or durations are wrong; never rewrite a working scene to change a number.
- L2 -> L3 when the motion itself is wrong (order, easing, something must follow a value).
- L3 -> L4 when the data lives in a file, an object repeats, or the user wants a layer for a video.
- Stay in Manim for maths; when the request is characters acting or a card, step out of code ([[Manual/Agent/Guides/Code routes]]).

## Errors and stepping down

A failed render names the exception, your scene file's lines in its traceback (`scene.py line 5, in construct: ...`) and LaTeX's own error; fix that line, run again.

- `manim_render: ManimCE is not installed in this Python. It ships in the sandbox image ...`: no sandbox; use `draw_custom` templates, recipes or a scene.
- `manim_render: name the scene (A, B)`: several Scene classes; pass `scene=`.
- `manim wrote no frames (does A.construct play or wait anything?)`: no `play` / `wait`; end with `self.wait(0.5)`.
- `quality must be one of draft, final`; `fps must be above 0 and at most 60`; `manim_render: frames and video are both off`; `manim_render: no such script 'x.py'`.
- `manim exited 1: ... NameError: name 'Circel' is not defined`: a typo on the line shown.
- `ModuleNotFoundError: No module named 'manimlib'`: ManimGL code. ManimCE: `from manim import *`, `Create` not `ShowCreation`, `Text` / `MathTex` not `TextMobject`, `m.animate.shift(UP)` not `self.play(m.shift, UP)`.
- `ValueError: latex error converting to dvi ...` + `LaTeX: Undefined control sequence.` (or `File ... not found`): a missing package or bad LaTeX; raw string, braces, `TexTemplate` package. Step down to `Text` when the maths is plain.
- `m.animate.rotate(PI)` collapses through the centre: use `Rotate(m, PI)`.
- `Transform(a, b)` leaves `a` on screen looking like `b` (keep animating `a`); `ReplacementTransform(a, b)` swaps in `b`.
- `.animate` chains are one interpolation; for steps use several `play` calls or `Succession`. Methods without `.animate` change at once.
- `MathTex` does not wrap: `\\` or `Tex` / `Paragraph`. Updater lambdas in a loop: `lambda m, i=i: ...`.
- Too slow or too big: draft quality, fewer `always_redraw`, `fps=30`; draw_custom takes 3000 frames, longer goes to `edit_video` as the `.mp4`.
- Never call `self.render()` or set `config` yourself.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/Guides/Manim route]]: script to Gallery, video and storyboard, with calls.
- [[Manual/Agent/Manim objects]], [[Manual/Agent/Manim graphs and 3D]], [[Manual/Agent/LaTeX]].
- Verified examples to copy, one feature each: [[Manual/Agent/Manim examples basics]] (and the five pages it links).
- [[Manual/Agent/outis_anim helpers]]: contact sheets, frames and what `draw_custom` does with them.
- [[Manual/Agent/Guides/Code routes]]: Manim or another route.
