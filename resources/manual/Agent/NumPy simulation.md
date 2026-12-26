---
area: visuals
title: NumPy simulation
summary: "Agent reference for simulations in numpy that become animations, by level: record a run for the field recipe, time steps and stability numbers, integrators, particles, springs, collisions and grids, and your own recorded or drawn frames; errors with their fixes; every example runs as written."
aliases: [numpy simulation, physics simulation]
---
# NumPy simulation

Agent reference for simulations in numpy that become animations, by level: record a run for the field recipe, time steps and stability numbers, integrators, particles, springs, collisions and grids, and your own recorded or drawn frames; errors with their fixes; every example runs as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/NumPy simulation#<Section>`.

## Procedure

1. Simple motion needs no code: jumps, bounces, settles and look-at are built into scenes and cutouts ([[Manual/Agent/IK and physics guide]]); a formula of x, y, t is the field recipe's `formula`. Simulate when the numbers are the point: many particles, fields, waves, orbits, epidemics, processes from data.
2. L1: state in arrays, a step function, `simulate`, `rec.export("name")`, then `draw_custom` `{"from_workspace": "name.field.json"}`.
3. L2: pick `dt` from the stability limits, record every k-th step, set the field's scale, units and duration.
4. L3: the right integrator and vectorised forces (particles, springs, collisions, grids).
5. L4: your own frames (`export_field`), or bodies drawn with Pillow / matplotlib into `Frames`.

## L1 record and show

```python
import numpy as np
from outis_anim import simulate

n, D, dx = 64, 1.0, 1.0
dt = 0.2 * dx ** 2 / D                    # under the 0.25 limit
T = np.zeros((n, n))
T[:, 0] = 100.0                           # left edge held hot, other edges at 0

def step(a, k):
    lap = a[:-2, 1:-1] + a[2:, 1:-1] + a[1:-1, :-2] + a[1:-1, 2:] - 4 * a[1:-1, 1:-1]
    a[1:-1, 1:-1] += D * dt / dx ** 2 * lap   # edges keep their values (fixed boundary)

rec = simulate(T, step, steps=1920, every=20)
assert len(rec) == 97 and rec.frames[-1][:, 8].mean() > 10
rec.export("heat", dt=dt, title="Heat entering a plate from its hot left edge", unit="°C",
           scale={"palette": "inferno", "range": "fixed"})   # fixed: the spread stays comparable
```

```json draw_custom
{"from_workspace": "heat.field.json"}
```

- `simulate(state, step_fn, steps, every=1, record=None)` runs `step_fn(state, k)` for k = 1..steps (return the new state, or None after changing it in place) and keeps a copy of the start, every `every`-th step and the last.
- `rec.export(name, dt=None, **options)`: with `dt` the frames are labelled `t = 0.2 s` ..., else `step k`. The call's options in `draw_custom` win over the file's.

## L2 time steps and field numbers

- One row per body: `pos` (n, 2), `vel` (n, 2), `mass` (n,); update all rows at once.
- Fixed `dt`; frames = every k-th step. Animation time and simulation time are separate: 1 s on screen can show 1 ms or a year.
- `dt` from the fastest thing: a spring (stiffness k, mass m) well under `2 * sqrt(m / k)`; 2-D explicit diffusion `dt <= dx**2 / (4 * D)`; 2-D waves `c * dt / dx <= 1 / sqrt(2)`.
- Seeded randomness: `rng = np.random.default_rng(7)`; draft and final then match.
- Units in labels (`t = 0.40 s`): `export(..., dt=...)` or `export_field(..., time_unit="ms")`.
- Field options (in `export` / `export_field` or the `draw_custom` call): `title`, `unit`, `scale` (palette name, stops `[colours]` or `{palette | stops, range, min, max, centre, percentile, reverse}`), `range` `auto` | `fixed` | `frame` | `log` | `symmetric` | `percentile`, `min`, `max`, `interpolate` `value` (default) | `colour` | `step` (on / off states), `show` `cells` | `bars` | `both` (1-D), `legend`, `frame_label` / `frame_labels`, `hold` (s the last frame stays, inside `duration`), `grid` `auto` | `lines` | `none`, `width`, `height` (default 800x450), `duration` (s, the whole length: frames spread over it less the hold), `fps`, `loop`, `background`, `font` `mono` | `sans`, `alt`, `colour`. Palettes: [[Manual/Agent/outis_anim helpers#L3 easing and colour]].

```python
import numpy as np
from outis_anim import simulate

rng = np.random.default_rng(5)
life = (rng.random((48, 48)) < 0.3).astype(np.uint8)

def step(a, k):
    nb = sum(np.roll(np.roll(a, i, 0), j, 1) for i in (-1, 0, 1) for j in (-1, 0, 1) if (i, j) != (0, 0))
    return ((nb == 3) | ((a == 1) & (nb == 2))).astype(np.uint8)

rec = simulate(life, step, steps=120, every=1)
rec.export("life", title="Game of Life", frame_labels=[f"generation {s}" for s in rec.steps], scale="greys",
           interpolate="step", duration=8)      # on / off cells: no blended in-between frames
```

```json draw_custom
{"from_workspace": "life.field.json", "grid": "lines"}
```

## L3 integrators and forces

- Explicit Euler (`x += v * dt; v += a * dt`) gains energy: orbits spiral out, springs blow up.
- Semi-implicit Euler (velocity first, then position with the new velocity): same cost, stable for springs and gravity; the default.
- Velocity Verlet: `x += v * dt + 0.5 * a * dt**2; a_new = f(x); v += 0.5 * (a + a_new) * dt`: better energy for orbits.
- RK4 for smooth non-conservative systems (drag, rates, SIR); `scipy.integrate.solve_ivp(f, (t0, t1), y0, t_eval=times, rtol=1e-8)` gives the answer at frame times (scipy is in the sandbox).

```python
import numpy as np

def accel(p):
    r = np.linalg.norm(p)
    return -p / r ** 3                    # GM = 1

def run(stepper, steps=20000, dt=0.001):
    p, v = np.array([1.0, 0.0]), np.array([0.0, 1.0])   # circular orbit
    for _ in range(steps):
        p, v = stepper(p, v, dt)
    return 0.5 * v @ v - 1 / np.linalg.norm(p)          # energy, starts at -0.5

def euler(p, v, dt):
    return p + v * dt, v + accel(p) * dt

def semi_implicit(p, v, dt):
    v = v + accel(p) * dt
    return p + v * dt, v

def verlet(p, v, dt):
    a = accel(p)
    p = p + v * dt + 0.5 * a * dt * dt
    return p, v + 0.5 * (a + accel(p)) * dt

drift = {f.__name__: abs(run(f) + 0.5) for f in (euler, semi_implicit, verlet)}
print(drift)
assert drift["verlet"] < drift["euler"] and drift["semi_implicit"] < drift["euler"]
```

- Gravity and floor: `vel[:, 1] -= g * dt; pos += vel * dt`; bounce: `hit = pos[:, 1] < r; pos[hit, 1] = r; vel[hit, 1] *= -restitution`; walls: `np.clip` and flip the velocity with a mask.
- Pairs: `d = pos[:, None, :] - pos[None, :, :]`, `dist = np.linalg.norm(d, axis=-1)`, `np.fill_diagonal(dist, np.inf)` (fine to ~2000 bodies; more: `scipy.spatial.cKDTree(pos).query_pairs(2 * r)`).
- Drag: `vel *= np.exp(-c * dt)` (exact at any `dt`).
- Springs (cloth, ropes): edges `(i, j, rest)`, force `k * (|d| - rest) * d / |d|`, summed with `np.add.at(force, i, f)` and `np.add.at(force, j, -f)`.
- Emitters: append rows with `np.vstack`, drop dead ones with a mask; keep a max count.
- Grids: neighbours by slicing (fixed edges) or `np.roll` (wraps); Laplacian `a[:-2, 1:-1] + a[2:, 1:-1] + a[1:-1, :-2] + a[1:-1, 2:] - 4 * a[1:-1, 1:-1]`; waves keep `u` and `u_prev`: `u_next = 2 * u - u_prev + (c * dt / dx) ** 2 * L`, damped by 0.999; automata update the whole grid from the old one; `scipy.ndimage.convolve(a, kernel, mode="wrap")` for any stencil.

## L4 recording for draw_custom

- `export_field(name, frames, times=None, frame_labels=None, time_unit="s", **options)`: frames you collected (1-D rows or 2-D grids, lists or numpy); `times` = simulation time per frame -> labels; `frame_labels` replace them. Writes `<name>.field.json` and prints the next call.
- `Record`: `rec.frames` (copies), `rec.steps` (step index of each), `rec.values` (plain lists), `rec.state` (the last state), `len(rec)`; `record=lambda s: s[::2, ::2]` keeps a smaller copy.
- Limits: 241 recorded frames (raise `every`), 65536 cells per 2-D frame (256 x 256), 400 per 1-D row. Grids up to 4096 cells (64 x 64) draw as sharp vector cells (cells x frames <= 400,000); bigger ones draw one picture per frame.
- Bodies, trails and custom drawing: draw with Pillow or matplotlib into `Frames` ([[Manual/Agent/Pillow#L4 frames for draw_custom]], [[Manual/Agent/Matplotlib animation#L1 the Frames route]]).

```python
import numpy as np
from PIL import Image, ImageDraw
from outis_anim import Frames

rng = np.random.default_rng(3)
n, W, H, S = 60, 480, 270, 2
pos = np.c_[rng.uniform(20, W - 20, n), rng.uniform(120, H - 10, n)]   # y up, floor at y = 0
vel = np.c_[rng.normal(0, 60, n), rng.uniform(0, 80, n)]
r, g, e, dt = 6.0, 600.0, 0.75, 1 / 240
colour = [tuple(int(c) for c in rng.integers(90, 255, 3)) for _ in range(n)]

def step():
    vel[:, 1] -= g * dt
    pos[:] += vel * dt
    low = pos[:, 1] < r
    pos[low, 1] = r
    vel[low, 1] *= -e
    side = (pos[:, 0] < r) | (pos[:, 0] > W - r)
    pos[:, 0] = np.clip(pos[:, 0], r, W - r)
    vel[side, 0] *= -1

with Frames("balls", fps=24, alt="Sixty balls fall and bounce on the floor") as out:
    for frame in range(72):
        for _ in range(10):                 # 240 steps per second, 24 frames per second
            step()
        im = Image.new("RGBA", (W * S, H * S), "#101820")
        d = ImageDraw.Draw(im)
        for (x, y), c in zip(pos, colour):
            sy = H - y                      # flip y for drawing
            d.ellipse(((x - r) * S, (sy - r) * S, (x + r) * S, (sy + r) * S), fill=c)
        out.add(im.resize((W, H), Image.Resampling.LANCZOS))
```

## When to escalate

- L1 -> L2 when the run is right but blows up, crawls or the colours say nothing (fix `dt`, `every`, the scale).
- L2 -> L3 when energy drifts or bodies interact.
- L3 -> L4 when the picture is not a grid of values (bodies, trails, custom drawing) or the frames come from elsewhere.

## Errors and stepping down

- NaN or values flying off: `dt` too big or explicit Euler; check `np.isfinite(state).all()` every few hundred steps and stop with a message.
- `outis_anim: 601 records; the field takes 241 frames - raise every to about 2` (printed): raise `every`.
- `250 frames; the field takes at most 241 (record fewer)`; `70000 cells per frame; the field takes at most 65536 (256 x 256 grid): downsample, e.g. a[::2, ::2]`; `98 times for 97 frames`; `steps must be >= 0`.
- In-place updates that read already-updated cells smear results: compute the new array from the old one. `force[idx] += f` with repeated indices adds once: `np.add.at`.
- Screen y points down, physics y up: flip once when drawing. Keep float64 state; (n, n) pair arrays grow as n squared.
- `draw_custom`: `from_workspace: heat.field.json not found ...` = run the script in this chat's folder first.
- Too heavy to simulate: step down to the field recipe's `formula` (`about=field`).

## Related

- [[Manual/Agent/Animation guide]]: the hub (routes, levels, idea to video).
- [[Manual/Agent/outis_anim helpers]], [[Manual/Agent/Guides/Code routes]], [[Manual/Agent/Recipes and templates guide]], [[Manual/Agent/Matplotlib animation]], [[Manual/Agent/Pillow]].
- [[Manual/Agent/Code frames examples matplotlib and NumPy]], [[Manual/Agent/Code frames examples Pillow and helpers]]: verified examples, one feature each, by level.
