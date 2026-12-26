---
area: visuals
title: Matplotlib animation
summary: "Agent reference for animated matplotlib plots in the sandbox by level: the outis_anim Frames route, figure size in pixels and fixed axes, updating artists and FuncAnimation writers, fields, 3D and your own data; errors with their fixes; every example runs as written."
aliases: [matplotlib.animation, FuncAnimation]
---
# Matplotlib animation

Agent reference for animated matplotlib plots in the sandbox by level: the outis_anim Frames route, figure size in pixels and fixed axes, updating artists and FuncAnimation writers, fields, 3D and your own data; errors with their fixes; every example runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/Matplotlib animation#<Section>`. Backend `Agg` in the sandbox (no windows: never `plt.show()`).

## Procedure

1. Standard charts (bar, line, pie, scatter, table, races, counters) are `draw_custom` templates with `animate`, no code ([[Manual/Agent/Recipes and templates guide]]); maths typeset on screen is Manim. Matplotlib is for scientific plots the templates do not draw: fields, phase portraits, evolving histograms, custom projections.
2. L1: build the figure once, change the artists' data per frame, hand each frame to outis_anim `Frames` (it takes the figure).
3. L2: pixel size, fixed limits and colours as numbers.
4. L3: every artist kind's update call; FuncAnimation only when the user wants a GIF / MP4 file.
5. L4: fields, 3D and data read from a workspace file; values on a grid can skip plotting (field recipe).
6. `draw_custom` `{"from_workspace": "<name>.frames"}`; retries with `replace`.

## L1 the Frames route

```python
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from outis_anim import Frames

plt.style.use("dark_background")
fig, ax = plt.subplots(figsize=(6.4, 3.6), dpi=100, layout="constrained")
x = np.linspace(0, 4 * np.pi, 400)
(line,) = ax.plot(x, np.sin(x), lw=2.5, color="#58c4dd")
(dot,) = ax.plot([], [], "o", color="#f0ac5f", ms=9)
label = ax.text(0.02, 0.92, "", transform=ax.transAxes)
ax.set_xlim(0, 4 * np.pi)
ax.set_ylim(-1.3, 1.3)
ax.set_xlabel(r"$x$")
ax.set_title(r"$y = \sin(x - \omega t)$")

fps, seconds = 20, 3
with Frames("wave", fps=fps, title="Travelling wave", alt="A sine wave moves right") as out:
    for i in range(fps * seconds):
        t = i / fps
        line.set_ydata(np.sin(x - 2 * t))
        dot.set_data([np.pi], [np.sin(np.pi - 2 * t)])
        label.set_text(f"t = {t:.2f} s")
        out.add(fig)
plt.close(fig)
```

```json draw_custom
{"from_workspace": "wave.frames"}
```

A long run: `Frames("wave", fps=20, count=60, preview=True)` and a loop over `out.indices()` draws 6 frames into `wave.preview.png` for one look ([[Manual/Agent/outis_anim helpers#Checking frames]]).

## L2 size, limits and colours

- Pixels = `figsize` (inches) x `dpi`: `plt.figure(figsize=(12.8, 7.2), dpi=100)` is 1280 x 720; draft at `dpi=50` with the same layout (draw_custom scales frames to 1280 px on the longest side).
- Fill the canvas: `layout="constrained"` or `fig.subplots_adjust(left=0.08, right=0.97, bottom=0.1, top=0.92)`; never `bbox_inches="tight"` for frames.
- Fixed axes: `ax.set_xlim(...)`, `ax.set_ylim(...)` once; fixed colours: `vmin` / `vmax` on images and meshes. Autoscale makes them jump.
- Dark look: `plt.style.use("dark_background")`, or `fig.patch.set_facecolor("#101820")`, `ax.set_facecolor("#101820")`; transparent frames: `fig.patch.set_alpha(0)`, `ax.patch.set_alpha(0)`.
- Fonts: DejaVu Sans by default; `plt.rcParams.update({"font.size": 14, "axes.titlesize": 18})`; maths `r"$\sin(\omega t)$"` (mathtext, no LaTeX); `"text.usetex": True` uses the sandbox TeX and is slow.
- Colour maps: `viridis`, `magma`, `inferno`, `plasma`, `cividis`, `turbo`, `coolwarm`, `RdBu`; `plt.get_cmap("viridis")(0.3)` -> RGBA.

## L3 updating artists and writers

Build once; each frame changes data on the artists (far faster than clearing and redrawing).

- Line `line.set_data(x, y)` / `set_ydata(y)`; scatter `sc.set_offsets(np.c_[x, y])`, `sc.set_array(v)` (colours), `sc.set_sizes(s)`.
- Image `im.set_data(a)`; mesh `qm.set_array(Z.ravel())`; arrows `q.set_UVC(U, V)`; text `label.set_text(...)`; bars `b.set_height(v)` per bar.
- No set_data: fill_between and contours: `.remove()` the old one and draw again.
- Labels that stay put: `transform=ax.transAxes`; data coordinates move with the axes.

FuncAnimation when the user wants a file (a GIF / MP4 download) or brought FuncAnimation code:

- `ani = FuncAnimation(fig, update, frames=N, interval=1000 / fps, blit=False)`; `update(i)` changes artists.
- `ani.save("out.mp4", writer="ffmpeg", fps=30, dpi=100)` (ffmpeg is in the sandbox), `ani.save("out.gif", writer="pillow", fps=20)`; `savefig_kwargs={"facecolor": "#101820"}`; `progress_callback=lambda i, n: ...`.
- Writer loop: `w = FFMpegWriter(fps=30, codec="libx264", extra_args=["-pix_fmt", "yuv420p"])`, `with w.saving(fig, "out.mp4", dpi=100): ... w.grab_frame()`; `matplotlib.animation.writers.is_available("ffmpeg")`.
- `ArtistAnimation(fig, [[artist, ...], ...], interval=50)` plays pre-made artists.
- The `.mp4` goes to `edit_video` as a `video` clip, the `.gif` to `draw_custom` `from_workspace`.

```python
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, FFMpegWriter

rng = np.random.default_rng(1)
data = rng.normal(size=4000)
fig, ax = plt.subplots(figsize=(4.8, 3.2), dpi=100, layout="constrained")
bins = np.linspace(-4, 4, 41)
counts, _ = np.histogram(data[:10], bins)
bars = ax.bar(bins[:-1], counts, width=np.diff(bins), align="edge", color="#83c167")
ax.set_xlim(-4, 4)
ax.set_ylim(0, 450)
title = ax.set_title("")

def update(i):
    n = 10 + i * 100
    counts, _ = np.histogram(data[:n], bins)
    for b, c in zip(bars, counts):
        b.set_height(c)
    title.set_text(f"n = {n}")

ani = FuncAnimation(fig, update, frames=40, interval=50)
ani.save("hist.gif", writer="pillow", fps=20)
w = FFMpegWriter(fps=20, codec="libx264", extra_args=["-pix_fmt", "yuv420p"])
with w.saving(fig, "hist.mp4", dpi=100):
    for i in range(40):
        update(i)
        w.grab_frame()
plt.close(fig)
```

```json draw_custom
{"from_workspace": "hist.gif", "alt": "A histogram of 4000 normal samples filling in"}
```

## L4 fields, 3D and your data

- Heat map over time: `imshow` once with fixed `vmin` / `vmax`, `im.set_data(a)` per frame, `fig.colorbar(im, ax=ax, label="T (K)")`.
- 3D: `fig.add_subplot(projection="3d")`; `ax.plot_surface(X, Y, Z, cmap="viridis")` (remove + redraw per frame), turn the view with `ax.view_init(elev=30, azim=i)`. Smooth 3D maths looks better in Manim ([[Manual/Agent/Manim graphs and 3D#3D scenes]]).
- Data from the user: `np.loadtxt("data.csv", delimiter=",", skiprows=1)` or `pandas.read_csv` (both in the sandbox), then the Frames route.
- A 2-D grid of values over time can skip plotting: outis_anim `export_field` -> the field recipe ([[Manual/Agent/NumPy simulation#L4 recording for draw_custom]]).

```python
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from outis_anim import Frames

n = np.linspace(-3, 3, 60)
X, Y = np.meshgrid(n, n)
fig = plt.figure(figsize=(4.8, 4.8), dpi=80)
ax = fig.add_subplot(projection="3d")
surf = None
with Frames("ripple3d", fps=12, alt="A ripple surface turning") as out:
    for i in range(24):
        if surf is not None:
            surf.remove()
        Z = np.sin(np.hypot(X, Y) * 2 - i * 0.4) / (1 + np.hypot(X, Y))
        surf = ax.plot_surface(X, Y, Z, cmap="viridis", vmin=-0.6, vmax=0.6, linewidth=0)
        ax.set_zlim(-0.8, 0.8)
        ax.view_init(elev=30, azim=-60 + i * 3)
        out.add(fig)
plt.close(fig)
```

## When to escalate

- L1 -> L2 when the plot is the right one but jumps, is cut off or the wrong size.
- L2 -> L3 for another artist kind, or when the user asks for the GIF / MP4 file itself.
- L3 -> L4 for fields, 3D or the user's data; step back to a template when the plot is a plain chart.

## Errors and stepping down

- Nothing appears: `plt.show()` / `plt.pause()` do nothing on the `Agg` backend; frames reach Outis only through `Frames` (or a saved file).
- Memory grows: one figure for all frames, `plt.close(fig)` at the end.
- Axes or colours jump: fixed limits and `vmin` / `vmax`; frames change size: `layout="constrained"` once, no `tight_layout()` per frame (`Frames` resizes stragglers to the first size and blurs them).
- FuncAnimation with a generator saves only `save_count` frames (default 100): pass an int.
- `blit=True` does not speed up saving; an artist not returned stays frozen.
- `RuntimeError: Requested MovieWriter (ffmpeg) not available`: no ffmpeg here; use the Frames route.
- draw_custom: `from_workspace: wave.frames not found ...` = the script did not run in this chat's folder; over 3000 frames = fewer frames or a lower `fps`.

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/outis_anim helpers]], [[Manual/Agent/Guides/Code routes]], [[Manual/Agent/NumPy simulation]], [[Manual/Agent/Manim graphs and 3D]].
- [[Manual/Agent/Code frames examples matplotlib and NumPy]], [[Manual/Agent/Code frames examples Pillow and helpers]]: verified examples, one feature each, by level.
