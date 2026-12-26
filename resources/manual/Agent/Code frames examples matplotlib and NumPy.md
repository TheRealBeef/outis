---
area: visuals
title: Code frames examples matplotlib and NumPy
summary: "Verified code-frame examples to copy, one feature each, by level: an animated matplotlib plot (updated artists, fixed limits, a dark look, FuncAnimation to a file), a heat map over time, a simulation recorded as a field, bouncing bodies with gravity and an orbit with a stable integrator, each run with the python tool and shown with draw_custom from_workspace."
aliases: [Matplotlib examples, NumPy examples, Simulation examples, Code frames examples]
---
# Code frames examples matplotlib and NumPy

Verified code-frame examples to copy, one feature each, by level: an animated matplotlib plot (updated artists, fixed limits, a dark look, FuncAnimation to a file), a heat map over time, a simulation recorded as a field, bouncing bodies with gravity and an orbit with a stable integrator, each run with the python tool and shown with draw_custom from_workspace.

Each section is one request raised a level at a time ([[Manual/Agent/Animation guide#The level ladder]]); every script ran as written in a chat folder, every call after it too, and the frames were looked at; a test runs them all. `**L1** Shows:` says what the step adds, `Gotcha:` the mistake it avoids. Run the `python` block with the python tool, then the `draw_custom` call. Read one section: `find_wiki` action `read`, target `Manual/Agent/Code frames examples matplotlib and NumPy#<Section>`. Pillow and the outis_anim helpers: [[Manual/Agent/Code frames examples Pillow and helpers]]. References: [[Manual/Agent/Matplotlib animation]], [[Manual/Agent/NumPy simulation]].

## A plot that moves

Request: "Animate a travelling wave."

**L1** Shows: one figure, one line; each frame changes the line's data and hands the figure to `Frames`.
Gotcha: `plt.show()` does nothing here; frames reach Outis only through `out.add` (or a saved file).

```python
import numpy as np
import matplotlib.pyplot as plt
from outis_anim import Frames

x = np.linspace(0, 4 * np.pi, 400)
fig, ax = plt.subplots(figsize=(6.4, 3.6), dpi=100)
line, = ax.plot(x, np.sin(x))
with Frames("wave", fps=12, alt="A sine wave travels to the right") as out:
    for i in range(24):
        line.set_ydata(np.sin(x - i * np.pi / 12))
        out.add(fig)
plt.close(fig)
```

```json draw_custom
{"from_workspace": "wave.frames"}
```

**L2** Shows: the numbers that keep a plot still while its data moves: fixed limits, the size in pixels (figsize x dpi), a dark look, a font size that reads at that size, `layout="constrained"` once.
Gotcha: autoscaled axes jump every frame; never `tight_layout()` or `bbox_inches="tight"` per frame.

```python
import numpy as np
import matplotlib.pyplot as plt
from outis_anim import Frames

plt.style.use("dark_background")
plt.rcParams.update({"font.size": 20})
x = np.linspace(0, 4 * np.pi, 400)
fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=60, layout="constrained")
line, = ax.plot(x, np.sin(x), lw=3, color="#58c4dd")
ax.set_xlim(0, 4 * np.pi)
ax.set_ylim(-1.3, 1.3)
ax.set_xlabel("x (m)")
ax.set_ylabel("height (m)")
with Frames("wave2", fps=24, alt="A blue sine wave travels right on a dark plot with fixed axes") as out:
    for i in range(48):
        line.set_ydata(np.sin(x - i * np.pi / 24))
        out.add(fig)
plt.close(fig)
```

```json draw_custom
{"from_workspace": "wave2.frames", "title": "Travelling wave"}
```

**L3** Shows: more artists updated in place: a dot riding the crest (`set_offsets`), a label fixed to the axes (`transAxes`) whose text counts time.
Gotcha: a label in data coordinates moves with the data; `transform=ax.transAxes` pins it to the plot.

```python
import numpy as np
import matplotlib.pyplot as plt
from outis_anim import Frames

plt.style.use("dark_background")
plt.rcParams.update({"font.size": 20})
x = np.linspace(0, 4 * np.pi, 400)
fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=60, layout="constrained")
line, = ax.plot(x, np.sin(x), lw=3, color="#58c4dd")
dot = ax.scatter([np.pi / 2], [1], s=200, color="#f0ac5f", zorder=3)
label = ax.text(0.02, 0.92, "", transform=ax.transAxes, fontsize=22)
ax.set_xlim(0, 4 * np.pi)
ax.set_ylim(-1.3, 1.3)
with Frames("wave3", fps=24, alt="A wave travels right; an orange dot rides its first crest; a clock counts up") as out:
    for i in range(48):
        shift = i * np.pi / 24
        line.set_ydata(np.sin(x - shift))
        dot.set_offsets([[np.pi / 2 + shift, 1]])
        label.set_text(f"t = {i / 24:.2f} s")
        out.add(fig)
plt.close(fig)
```

```json draw_custom
{"from_workspace": "wave3.frames", "title": "Riding the crest"}
```

**L4** Shows: `FuncAnimation` saved as a GIF by matplotlib's own writer; the file goes in as it is.
Gotcha: pass `frames` as an int (a generator saves only `save_count` frames); a GIF has 256 colours, so prefer `Frames` for smooth gradients.

```python
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation

x = np.linspace(0, 4 * np.pi, 300)
fig, ax = plt.subplots(figsize=(6.4, 3.6), dpi=80, layout="constrained")
line, = ax.plot(x, np.sin(x), lw=2)
ax.set_ylim(-1.2, 1.2)

def update(i):
    line.set_ydata(np.sin(x - i * np.pi / 12) * np.exp(-i / 40))
    return (line,)

FuncAnimation(fig, update, frames=36, interval=1000 / 12).save("damped.gif", writer="pillow", fps=12)
plt.close(fig)
```

```json draw_custom
{"from_workspace": "damped.gif", "alt": "A sine wave travels right and slowly dies away"}
```

## A heat map over time

Request: "Show heat spreading from a hot spot."

**L1** Shows: `imshow` once, then `set_data` per frame with fixed `vmin` / `vmax` and a colour bar with its unit.
Gotcha: without `vmin` / `vmax` every frame rescales its colours, so the spot never seems to cool.

```python
import numpy as np
import matplotlib.pyplot as plt
from outis_anim import Frames

n = 64
u = np.zeros((n, n))
u[28:36, 28:36] = 100.0
fig, ax = plt.subplots(figsize=(6.4, 5.4), dpi=80, layout="constrained")
im = ax.imshow(u, cmap="inferno", vmin=0, vmax=100)
fig.colorbar(im, ax=ax, label="T (deg C)")
ax.set_axis_off()
with Frames("heat", fps=12, alt="A hot square in the middle spreads out and cools") as out:
    for i in range(36):
        for _ in range(6):   # 2-D diffusion, D dt / dx^2 = 0.2 (stable below 0.25)
            lap = u[:-2, 1:-1] + u[2:, 1:-1] + u[1:-1, :-2] + u[1:-1, 2:] - 4 * u[1:-1, 1:-1]
            u[1:-1, 1:-1] += 0.2 * lap
        im.set_data(u)
        out.add(fig)
plt.close(fig)
```

```json draw_custom
{"from_workspace": "heat.frames", "title": "Heat spreading"}
```

**L2** Shows: the same values as the field recipe instead of a plot: Outis colours, labels and plays them (vector cells, no plotting code).
Gotcha: a field takes at most 241 frames and 256 x 256 cells; downsample or raise `every`.

```python
import numpy as np
from outis_anim import simulate

n = 48
u = np.zeros((n, n))
u[20:28, 20:28] = 100.0

def step(u, k):
    lap = u[:-2, 1:-1] + u[2:, 1:-1] + u[1:-1, :-2] + u[1:-1, 2:] - 4 * u[1:-1, 1:-1]
    u[1:-1, 1:-1] += 0.2 * lap

rec = simulate(u, step, steps=240, every=8)
rec.export("heat2", dt=0.05, title="Heat spreading", unit="deg C", scale="inferno", range="fixed")
```

```json draw_custom
{"from_workspace": "heat2.field.json"}
```

## A simulation recorded as a field

Request: "A wave on a string, plucked in the middle."

**L1** Shows: `simulate` keeps every `every`-th state of a row of values; `export` writes `<name>.field.json` for the field recipe; `range="symmetric"` keeps zero in the middle for values that swing both ways.
Gotcha: left to `auto`, a wave's range follows each frame and a small ripple fills the plot; draw_custom never runs code, so run the script first.

```python
import numpy as np
from outis_anim import simulate

n = 120
x = np.linspace(0, 1, n)
u = np.exp(-((x - 0.5) / 0.05) ** 2)
state = np.stack([u, u.copy()])   # now, before

def step(s, k):
    u, prev = s
    nxt = u.copy()
    nxt[1:-1] = 2 * u[1:-1] - prev[1:-1] + 0.5 * (u[2:] - 2 * u[1:-1] + u[:-2])   # c dt / dx = 0.71
    return np.stack([nxt, u])

rec = simulate(state, step, steps=300, every=5, record=lambda s: s[0])
rec.export("string", dt=0.01, title="Plucked string", unit="m", range="symmetric")
```

```json draw_custom
{"from_workspace": "string.field.json"}
```

**L2** Shows: options on the call instead of the file: a diverging palette (up and down read as two colours) and a slower play (`duration` 12 s for the whole run).
Gotcha: the call's options win over the file's; `fps` changes smoothness, not speed: `duration` sets how long the run plays.

```json draw_custom
{"from_workspace": "string.field.json", "scale": "coolwarm", "duration": 12}
```

## Bouncing bodies

Request: "Balls dropped on a floor, bouncing lower each time."

**L1** Shows: many bodies as rows of a NumPy array, gravity, a floor with restitution, each frame drawn with Pillow.
Gotcha: screen y points down and physics y up: flip once when drawing.

```python
import numpy as np
from PIL import ImageDraw
from outis_anim import Frames, new_canvas

rng = np.random.default_rng(7)
pos = np.c_[rng.uniform(60, 580, 8), rng.uniform(200, 340, 8)]   # metres = px here, y up
vel = np.zeros_like(pos)
r, g, dt = 14.0, 900.0, 1 / 60
with Frames("bounce", fps=30, alt="Eight balls drop onto a floor and bounce lower each time") as out:
    for i in range(90):
        for _ in range(2):   # two steps per frame
            vel[:, 1] -= g * dt   # semi-implicit Euler: velocity first
            pos += vel * dt
            hit = pos[:, 1] < r
            pos[hit, 1] = r
            vel[hit, 1] *= -0.7
        im = new_canvas(640, 360, "#101820")
        d = ImageDraw.Draw(im)
        d.rectangle((0, 350, 640, 360), fill="#4c566a")
        for x, y in pos:
            d.ellipse((x - r, 350 - y - r, x + r, 350 - y + r), fill="#ebcb8b")
        out.add(im)
```

```json draw_custom
{"from_workspace": "bounce.frames", "title": "Bouncing balls"}
```

**L3** Shows: an orbit with velocity Verlet (energy stays put) and a fading trail.
Gotcha: explicit Euler (position with the old velocity) gains energy: the orbit spirals out.

```python
import numpy as np
from PIL import ImageDraw
from outis_anim import Frames, new_canvas

GM, dt = 4 * np.pi ** 2, 0.002   # years, AU
p = np.array([1.0, 0.0])
v = np.array([0.0, 2 * np.pi * 1.1])   # a bit fast: an ellipse

def acc(p):
    return -GM * p / np.linalg.norm(p) ** 3

a = acc(p)
trail = []
with Frames("orbit", fps=24, alt="A planet circles the sun on an ellipse, leaving a fading trail") as out:
    for i in range(96):
        for _ in range(10):
            p = p + v * dt + 0.5 * a * dt ** 2
            a_new = acc(p)
            v = v + 0.5 * (a + a_new) * dt
            a = a_new
        sx, sy = 320 + 110 * p[0], 180 - 110 * p[1]
        trail = (trail + [(sx, sy)])[-40:]
        im = new_canvas(640, 360, "#0b1020")
        d = ImageDraw.Draw(im)
        d.ellipse((310, 170, 330, 190), fill="#ffd166")
        for k, (tx, ty) in enumerate(trail):
            c = int(60 + 150 * k / len(trail))
            d.ellipse((tx - 2, ty - 2, tx + 2, ty + 2), fill=(c, c, 255))
        d.ellipse((sx - 8, sy - 8, sx + 8, sy + 8), fill="#58c4dd")
        out.add(im)
```

```json draw_custom
{"from_workspace": "orbit.frames", "title": "Orbit"}
```

## Related

- [[Manual/Agent/Code frames examples Pillow and helpers]]: Frames timing, previews, colour, sprites and Pillow.
- [[Manual/Agent/Matplotlib animation]], [[Manual/Agent/NumPy simulation]], [[Manual/Agent/Guides/Code routes]].
