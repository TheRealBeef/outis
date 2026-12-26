---
area: visuals
title: Manim examples camera and 3D
summary: "Verified ManimCE 0.22 examples to copy, one feature each: MovingCameraScene zooming in and following a dot along a graph, ZoomedScene with a magnifier inset, and ThreeDScene with set_camera_orientation, a Surface, ambient rotation and a 2D label kept flat with add_fixed_in_frame_mobjects."
aliases: [Manim camera examples, Manim 3D examples]
---
# Manim examples camera and 3D

Verified ManimCE 0.22 examples to copy, one feature each: MovingCameraScene zooming in and following a dot along a graph, ZoomedScene with a magnifier inset, and ThreeDScene with set_camera_orientation, a Surface, ambient rotation and a 2D label kept flat with add_fixed_in_frame_mobjects.

Each example is a whole script for the python tool, rendered with ManimCE 0.22.1 through `manim_render` and checked frame by frame (a test runs them all); then `draw_custom` `{"from_workspace": "<out>.frames"}`. Docstring = alt text, `# Teaches:` = what it shows, `# Gotcha:` = the mistake it avoids. Examples adapted from the ManimCE docs (MIT). Read one section: `find_wiki` action `read`, target `Manual/Agent/Manim examples camera and 3D#<Section>`. Reference: [[Manual/Agent/Manim graphs and 3D]].

## MovingCameraScene zoom and follow

```python
from manim import *
from outis_anim import manim_render

class Follow(MovingCameraScene):
    """A sine wave on axes; the camera zooms in on an orange dot, follows it along the curve, then zooms back out."""
    # Teaches: self.camera.frame is a mobject: animate it to zoom (scale) and pan (move_to); an updater on it follows a dot.
    # Gotcha: only MovingCameraScene has camera.frame (Scene does not); save_state() first so Restore brings the full view back.
    def construct(self):
        self.camera.frame.save_state()
        ax = Axes(x_range=[0, 10], y_range=[-1.5, 1.5], x_length=12, y_length=4, tips=False)
        graph = ax.plot(np.sin, x_range=[0, 3 * PI], color=BLUE)
        dot = Dot(ax.i2gp(0, graph), color=ORANGE).scale(1.3)
        self.add(ax, graph, dot)
        self.play(self.camera.frame.animate.scale(0.4).move_to(dot))
        self.camera.frame.add_updater(lambda f: f.move_to(dot))
        self.play(MoveAlongPath(dot, graph), run_time=3, rate_func=linear)
        self.camera.frame.clear_updaters()
        self.play(Restore(self.camera.frame))
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Follow", out="follow")
```

## ZoomedScene magnifier

```python
from manim import *
from outis_anim import manim_render

class Magnifier(ZoomedScene):
    """A small labelled point among dots, and a framed inset in the corner showing it magnified while the frame slides along."""
    # Teaches: ZoomedScene gives zoomed_camera.frame (what to magnify) and zoomed_display (the inset); activate_zooming shows it.
    # Gotcha: settings go to __init__ (zoom_factor, zoomed_display_width / height); without activate_zooming nothing is magnified.
    def __init__(self, **kwargs):
        super().__init__(zoom_factor=0.25, zoomed_display_height=3, zoomed_display_width=4, **kwargs)

    def construct(self):
        dots = VGroup(*[Dot(radius=0.03).move_to([x * 0.3, np.sin(x) * 0.6, 0]) for x in range(-12, 13)])
        tag = Text("x", font_size=14, color=YELLOW).next_to(dots[12], UP, buff=0.05)
        self.add(dots, tag)
        frame = self.zoomed_camera.frame.move_to(dots[12]).set_color(YELLOW)
        self.zoomed_display.to_corner(UR, buff=0.5)
        self.zoomed_display.display_frame.set_color(YELLOW)
        self.activate_zooming(animate=True)
        self.wait(0.5)
        self.play(frame.animate.move_to(dots[16]), run_time=2)
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Magnifier", out="magnifier")
```

## ThreeDScene surface and fixed labels

```python
from manim import *
from outis_anim import manim_render

class Bell(ThreeDScene):
    """A bell-shaped surface on 3D axes, coloured by height, while the camera turns round it; the title stays flat at the top."""
    # Teaches: set_camera_orientation(phi, theta, zoom), Surface(lambda u, v: point), set_fill_by_value, begin_ambient_camera_rotation, add_fixed_in_frame_mobjects.
    # Gotcha: text added normally tilts with the camera: add_fixed_in_frame_mobjects keeps it flat; a plain Scene has no camera calls (AttributeError: subclass ThreeDScene).
    def construct(self):
        axes = ThreeDAxes(x_range=[-3, 3], y_range=[-3, 3], z_range=[0, 1.5], x_length=6, y_length=6, z_length=3)
        bell = Surface(lambda u, v: axes.c2p(u, v, np.exp(-(u ** 2 + v ** 2) / 2)),
                       u_range=[-3, 3], v_range=[-3, 3], resolution=(24, 24))
        bell.set_fill_by_value(axes=axes, colorscale=[(BLUE_E, 0), (TEAL_E, 0.5), (GOLD_E, 1)], axis=2)
        title = Text("z = exp(-(x² + y²) / 2)", font_size=40).to_edge(UP, buff=0.5)
        self.set_camera_orientation(phi=65 * DEGREES, theta=-45 * DEGREES, zoom=0.8)
        self.add_fixed_in_frame_mobjects(title)
        self.add(axes, bell)
        self.begin_ambient_camera_rotation(rate=0.4)
        self.wait(4)

if __name__ == "__main__":
    manim_render(scene="Bell", out="bell")
```

## Related

- [[Manual/Agent/Manim graphs and 3D]]: 3D objects, camera calls, errors.
- [[Manual/Agent/Manim examples updaters and graphs]]: axes, plots and moving values.
