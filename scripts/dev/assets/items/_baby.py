#!/usr/bin/env python3
"""A wrapped baby carried in the arms, for the roles that hold one (breast_feeding, person_feeding_baby).

``Baby(style, head, foot, R, face)``: head centre and foot end in rig px, head radius, face "chest" (in profile, turned
to the holder's chest) or "viewer". ``wrap`` draws the blanket (hood round the crown, body, fold), ``head`` the head
with its face; both into the current part. ``arm_pose`` / ``joints_in``: the two-link arm that carries it.
"""
from __future__ import annotations

import math

import _person_base as PB

NONE = {"stroke": "none"}
LINE = {"rounded": 2.3, "simple": 2.2, "professional": 1.3}


class Baby:
    def __init__(self, style, head, foot, R, face="viewer", up=None):
        self.style, self.c, self.R, self.face = style, head, R, face
        dx, dy = foot[0] - head[0], foot[1] - head[1]
        self.ln = math.hypot(dx, dy)
        self.u = (dx / self.ln, dy / self.ln)
        n = (-self.u[1], self.u[0])
        k = 1 if n[1] > 0 else -1          # v runs to the lower side
        self.n = (n[0] * k, n[1] * k)
        # the face looks away from the arm under it; ``up`` flips it
        self.look = -1 if up is None else up

    def at(self, u, v):
        """u head radii from the head centre towards the feet, v across, down positive."""
        R = self.R
        return [self.c[0] + (self.u[0] * u + self.n[0] * v) * R, self.c[1] + (self.u[1] * u + self.n[1] * v) * R]

    def _shape(self, r, pts, fill, soft=3.0, **kw):
        pts = [self.at(*p) for p in pts]
        if self.style == "simple":
            return r.poly(PB.chamfer(pts, 1.6), fill, smooth=False, **kw)
        return r.poly(PB.even(PB.chamfer(pts, soft), 2.2), fill, smooth=True, **kw)

    def wrap(self, r, slot="$wrap"):
        L = self.ln / self.R
        step = 30 if self.style == "simple" else 15

        def reach(a):
            """The hood's radius: round the head, open where a face lies against the chest."""
            if self.face != "chest":
                return 1.26
            off = abs((a - 180) - (-90 if self.look > 0 else 90) * -1)   # from the face's side
            return 0.92 if off < 50 else 1.26
        hood = [(math.cos(math.radians(a)) * reach(a), math.sin(math.radians(a)) * reach(a))
                for a in range(90, 271, step)]
        if self.face == "chest":    # the blanket starts under the chin on the face's side
            k = -1 if self.look < 0 else 1
            top, low = ((0.75, -0.86), (0.7, 1.3)) if k < 0 else ((0.75, -1.22), (0.7, 0.86))
        else:
            top, low = (0.75, -1.22), (0.7, 1.3)
        body = [top, (L * 0.55, -1.18), (L * 0.88, -0.86), (L, -0.35), (L, 0.4), (L * 0.86, 0.95),
                (L * 0.5, 1.28), low]
        self._shape(r, hood + body, slot)
        self._shape(r, [(0.95, 1.12), (L * 0.5, 0.84), (L * 0.92, 0.05), (L * 0.93, 0.4), (L * 0.82, 0.76),
                        (L * 0.48, 1.08)], slot + ".shade", soft=1.0, **NONE)

    def fold(self, r, slot="$wrap"):
        """The blanket's edge laid over the chin and shoulders."""
        L = self.ln / self.R
        self._shape(r, [(0.72, -1.12), (1.25, -0.2), (L * 0.62, 0.5), (1.5, 0.12), (1.02, 0.62), (0.9, 0.2), (0.62, -0.6)],
                    slot + ".shade", soft=1.0, **NONE)

    def head(self, r, eyes="shut"):
        st, R = self.style, self.R
        lk = self.look
        if st == "simple":
            r.poly([self.at(math.cos(math.radians(a)), math.sin(math.radians(a))) for a in range(18, 378, 36)], "$skin")
        else:
            r.circle(*self.at(0, 0), R, "$skin")
        if self.face == "chest":
            # hair over the crown and the back of the head, an ear, one eye
            arc = range(-95, 71, 33) if st == "simple" else range(-100, 76, 12)
            back = [(math.cos(math.radians(180 - a * lk)) * 0.95, math.sin(math.radians(180 - a * lk)) * 0.95) for a in arc]
            edge = [(-0.6, 0.45 * lk), (-0.4, 0.05 * lk), (-0.14, -0.5 * lk)]
            r.poly([self.at(*p) for p in back + edge], "$hair", smooth=False, **NONE)
            k = 1.2 if st == "simple" else 1.0
            r.ellipse(*self.at(0.12, -0.32 * lk), R * 0.17 * k, R * 0.2 * k, "$skin.shade", **NONE)
            if st == "rounded":
                r.ellipse(*self.at(0.42, 0.36 * lk), R * 0.2, R * 0.16, "$cheek", **NONE)
        else:
            tuft = [(-0.96, -0.4), (-1.0, 0), (-0.94, 0.42), (-0.6, 0.62), (-0.52, 0.2), (-0.34, -0.12), (-0.62, -0.5)]
            r.poly([self.at(*p) for p in tuft], "$hair", smooth=False, **NONE)
            if st == "rounded":
                for v in (-0.66, 0.66):
                    r.ellipse(*self.at(0.34, v), R * 0.18, R * 0.18, "$cheek", **NONE)
        if eyes:
            self.eyes(r, eyes)

    def eyes(self, r, kind):
        """"open" dots or "shut" arcs: one eye in profile, else two."""
        R, lw = self.R, LINE[self.style]
        for u, v in [(0.02, 0.5 * self.look)] if self.face == "chest" else [(0.02, -0.42), (0.02, 0.42)]:
            if kind == "open":
                r.circle(*self.at(u, v), R * {"rounded": 0.15, "simple": 0.19, "professional": 0.13}[self.style], "$eye", **NONE)
            else:
                r.line([self.at(u - 0.02, v - 0.2), self.at(u + 0.14, v), self.at(u - 0.02, v + 0.2)], "$eye", lw)

    def smile(self, r):
        v = 0.5 * self.look if self.face == "chest" else 0.0
        r.line([self.at(0.5, v - 0.22), self.at(0.62, v), self.at(0.5, v + 0.2)], "$eye", LINE[self.style])


def joints_in(r, view, side="l"):
    """An arm's pivots as ``view`` draws them."""
    by = {p["id"]: p for p in r.data["parts"]}
    pose = (r.data["views"].get(view) or {}) if view != "side" else {}
    out = []
    for pid in (f"arm_upper_{side}", f"arm_lower_{side}", f"hand_{side}"):
        j, pr = by[pid]["joint"], pose.get(pid) or {}
        out.append([pr.get("joint_x", j[0]), pr.get("joint_y", j[1])])
    return out


def arm_pose(js, target, bend, palm=4.0):
    """(upper, lower) degrees that bring the palm to ``target`` (as near as it reaches); ``bend`` +1 / -1 = which way
    the elbow folds."""
    s, e, h = js
    p = [h[0], h[1] + palm]
    a, b = math.dist(s, e), math.dist(e, p)
    dx, dy = target[0] - s[0], target[1] - s[1]
    dist = min(max(math.hypot(dx, dy), abs(a - b) + 0.01), a + b - 0.01)
    inner = math.acos((a * a + dist * dist - b * b) / (2 * a * dist))
    outer = math.pi - math.acos((a * a + b * b - dist * dist) / (2 * a * b))
    up = math.atan2(dy, dx) - bend * inner
    low = up + bend * outer
    u = math.degrees(up - math.atan2(e[1] - s[1], e[0] - s[0]))
    w = math.degrees(low - math.atan2(p[1] - e[1], p[0] - e[0])) - u
    return (u + 180) % 360 - 180, (w + 180) % 360 - 180


def forward(r, dx) -> None:
    """rounded, side view: the far arm starts further forward, so its hand shows past the big head and the baby."""
    for p in r.data["parts"]:
        if p["id"] not in ("arm_upper_l", "arm_lower_l", "hand_l"):
            continue
        p["joint"] = [p["joint"][0] + dx, p["joint"][1]]
        for sh in p["shapes"]:
            for k in ("a", "b"):
                if k in sh:
                    sh[k] = [sh[k][0] + dx, sh[k][1]]
            if "cx" in sh:
                sh["cx"] += dx
