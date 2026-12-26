#!/usr/bin/env python3
"""Build the bundled sound-effects set in resources/sfx (CC0 1.0).

Every sound is synthesised here from noise and simple tones with a fixed seed, so the set is our own work and
is dedicated to the public domain (resources/sfx/LICENSE.txt). Writes <name>.wav (22.05 kHz mono 16-bit) and
SOUNDS.json (name, label, tags, seconds, sha256). Run: python scripts/dev/sfx_bundle.py
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import sys
import wave

import numpy as np

SR = 22050
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "resources", "sfx")
RNG = np.random.default_rng(20261129)


def t_of(sec: float):
    return np.arange(int(SR * sec)) / SR


def env(n: int, attack: float = 0.005, decay: float = 0.2, curve: float = 4.0):
    t = np.arange(n) / SR
    a = np.clip(t / max(attack, 1e-4), 0, 1)
    d = np.exp(-curve * np.clip(t - attack, 0, None) / max(decay, 1e-4))
    return a * d


def noise(sec: float):
    return RNG.standard_normal(int(SR * sec))


def band(x, lo: float, hi: float):
    """FFT band-pass (soft edges)."""
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X = np.fft.rfft(x)
    m = 1 / (1 + (lo / np.maximum(f, 1)) ** 4) * 1 / (1 + (f / max(hi, 1)) ** 4)
    return np.fft.irfft(X * m, len(x))


def sweep_noise(sec: float, f0: float, f1: float, width: float = 0.6):
    """Noise whose band centre glides f0 -> f1 (block overlap-add)."""
    n = int(SR * sec)
    out = np.zeros(n + 1024)
    win = np.hanning(1024)
    src = RNG.standard_normal(n + 1024)
    for s in range(0, n, 256):
        u = s / max(1, n)
        fc = f0 * (f1 / f0) ** u
        seg = band(src[s:s + 1024], fc * (1 - width / 2), fc * (1 + width))
        out[s:s + 1024] += seg * win
    return out[:n]


def tone(sec: float, f0: float, f1: float | None = None, shape: str = "sine"):
    t = t_of(sec)
    f = f0 if f1 is None else f0 * (f1 / f0) ** (t / sec)
    ph = 2 * np.pi * np.cumsum(np.full_like(t, 1.0) * f) / SR
    if shape == "saw":
        return 2 * ((ph / (2 * np.pi)) % 1) - 1
    if shape == "square":
        return np.sign(np.sin(ph))
    if shape == "tri":
        return 2 * np.abs(2 * ((ph / (2 * np.pi)) % 1) - 1) - 1
    return np.sin(ph)


def norm(x, peak: float = 0.89, rms: float = 0.16):
    """Peak at most ``peak``; sustained sounds held to about ``rms`` so tones are not louder than hits."""
    x = x - np.mean(x)
    m = np.max(np.abs(x)) or 1.0
    loud = float(np.sqrt(np.mean(x ** 2))) or 1.0
    fade = min(len(x), int(0.004 * SR))
    x = x * min(peak / m, rms / loud)
    x[-fade:] *= np.linspace(1, 0, fade)
    return x


def pad(x, sec: float = 0.02):
    return np.concatenate([x, np.zeros(int(SR * sec))])


def s_whoosh():
    n = sweep_noise(0.7, 300, 2400) * np.sin(np.linspace(0, np.pi, int(SR * 0.7))) ** 2
    return n


def s_swish():
    n = sweep_noise(0.28, 800, 4500, 0.8)
    return n * np.sin(np.linspace(0, np.pi, len(n))) ** 1.5


def s_pop():
    s = tone(0.09, 900, 260) * env(int(SR * 0.09), 0.001, 0.03)
    return s + band(noise(0.09), 1500, 6000) * env(int(SR * 0.09), 0.0005, 0.006) * 0.4


def s_click():
    return band(noise(0.03), 2000, 9000) * env(int(SR * 0.03), 0.0003, 0.004)


def s_tick():
    n = int(SR * 0.04)
    return tone(0.04, 3200) * env(n, 0.0003, 0.006) + band(noise(0.04), 2000, 9000) * env(n, 0.0003, 0.003) * 0.3


def s_tap():
    return band(noise(0.08), 400, 2500) * env(int(SR * 0.08), 0.0005, 0.012)


def s_thud():
    n = int(SR * 0.35)
    return tone(0.35, 110, 45) * env(n, 0.002, 0.08) + band(noise(0.35), 60, 400) * env(n, 0.001, 0.03) * 0.6


def s_impact():
    n = int(SR * 0.9)
    body = tone(0.9, 70, 35) * env(n, 0.001, 0.25)
    crack = band(noise(0.9), 800, 8000) * env(n, 0.0005, 0.04)
    tail = band(noise(0.9), 100, 900) * env(n, 0.01, 0.35) * 0.35
    return body + crack * 0.8 + tail


def s_boing():
    t = t_of(0.6)
    f = 180 * (1 + 0.35 * np.sin(2 * np.pi * 9 * t) * np.exp(-3 * t)) * (1 + 0.6 * np.exp(-8 * t))
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph) * env(len(t), 0.002, 0.25)


def s_spring():
    t = t_of(0.5)
    f = 420 + 380 * np.sin(2 * np.pi * 14 * t) * np.exp(-4 * t)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env(len(t), 0.002, 0.2) * 0.8


def s_chime():
    n = int(SR * 1.6)
    out = np.zeros(n)
    for k, (f, a) in enumerate(((880, 1.0), (1320, 0.5), (1760, 0.35), (2637, 0.2))):
        out += tone(1.6, f) * env(n, 0.002, 0.5 + 0.15 * k, 3) * a
    return out


def s_ding():
    n = int(SR * 1.0)
    return (tone(1.0, 1568) + 0.4 * tone(1.0, 3136) + 0.2 * tone(1.0, 4704)) * env(n, 0.001, 0.35, 3)


def s_footstep_soft():
    n = int(SR * 0.16)
    return band(noise(0.16), 150, 1400) * env(n, 0.004, 0.04) + tone(0.16, 90, 60) * env(n, 0.003, 0.03) * 0.5


def s_footstep_hard():
    n = int(SR * 0.18)
    return band(noise(0.18), 500, 5000) * env(n, 0.0008, 0.025) + tone(0.18, 150, 80) * env(n, 0.001, 0.03) * 0.6


def s_paws():
    out = np.zeros(int(SR * 0.6))
    for k, at in enumerate((0.0, 0.13, 0.27, 0.4)):
        s = band(noise(0.08), 200, 1800) * env(int(SR * 0.08), 0.003, 0.018) * (0.7 + 0.1 * k)
        i = int(at * SR)
        out[i:i + len(s)] += s
    return out


def s_rustle():
    n = int(SR * 0.9)
    x = band(noise(0.9), 1500, 7000)
    gate = np.repeat(RNG.random(int(0.9 * 60)) ** 3, int(SR / 60) + 1)[:n]
    return x * gate * np.sin(np.linspace(0, np.pi, n))


def s_dust_puff():
    n = int(SR * 0.45)
    return band(noise(0.45), 120, 1800) * env(n, 0.01, 0.12, 3)


def s_zap():
    n = int(SR * 0.35)
    return tone(0.35, 2400, 180, "saw") * env(n, 0.001, 0.15) * 0.6


def s_rise():
    n = int(SR * 1.4)
    up = np.linspace(0, 1, n) ** 2
    return (sweep_noise(1.4, 300, 6000, 0.5) * 0.7 + tone(1.4, 200, 1200, "saw") * 0.25) * up


def s_drop():
    n = int(SR * 0.9)
    return tone(0.9, 1800, 300, "tri") * env(n, 0.01, 0.6, 1.5) * 0.7


def s_slide_up():
    n = int(SR * 0.6)
    t = t_of(0.6)
    f = 400 * (4 ** (t / 0.6)) * (1 + 0.02 * np.sin(2 * np.pi * 6 * t))
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.linspace(0, np.pi, n)) ** 0.5


def s_bubble():
    n = int(SR * 0.12)
    return tone(0.12, 500, 1500) * env(n, 0.002, 0.05)


def s_squeak():
    n = int(SR * 0.25)
    return tone(0.25, 1600, 2600) * np.sin(np.linspace(0, np.pi, n)) * 0.7


def s_sparkle():
    n = int(SR * 1.2)
    out = np.zeros(n)
    for _ in range(14):
        at = RNG.random() * 0.9
        f = 2500 + RNG.random() * 3500
        s = tone(0.25, f) * env(int(SR * 0.25), 0.001, 0.06)
        i = int(at * SR)
        out[i:i + len(s)] += s[:n - i] * (0.3 + 0.7 * RNG.random())
    return out


def s_kick():
    n = int(SR * 0.4)
    return tone(0.4, 150, 45) * env(n, 0.001, 0.12)


def s_snare():
    n = int(SR * 0.3)
    return band(noise(0.3), 1200, 9000) * env(n, 0.001, 0.07) + tone(0.3, 200, 160) * env(n, 0.001, 0.04) * 0.5


def s_hihat():
    n = int(SR * 0.09)
    return band(noise(0.09), 6000, 11000) * env(n, 0.0005, 0.02)


def s_clap():
    out = np.zeros(int(SR * 0.3))
    for at in (0.0, 0.011, 0.022):
        s = band(noise(0.2), 900, 6000) * env(int(SR * 0.2), 0.0008, 0.03 if at < 0.02 else 0.07)
        i = int(at * SR)
        out[i:i + len(s)] += s
    return out


def s_wood_block():
    n = int(SR * 0.2)
    return (tone(0.2, 820) + 0.5 * tone(0.2, 2100)) * env(n, 0.0005, 0.03)


SOUNDS = [
    ("whoosh", "Whoosh", ("motion", "fast")), ("swish", "Swish", ("motion", "short")),
    ("pop", "Pop", ("cartoon", "appear")), ("click", "Click", ("ui",)), ("tick", "Tick", ("ui", "clock")),
    ("tap", "Tap", ("ui", "soft")), ("thud", "Thud", ("landing", "heavy")), ("impact", "Impact", ("hit", "heavy")),
    ("boing", "Boing", ("cartoon", "bounce")), ("spring", "Spring", ("cartoon", "bounce")),
    ("chime", "Chime", ("bell", "reveal")), ("ding", "Ding", ("bell", "ui")),
    ("footstep_soft", "Footstep (soft)", ("steps",)), ("footstep_hard", "Footstep (hard)", ("steps",)),
    ("paws", "Paw patter", ("steps", "animal")), ("rustle", "Rustle", ("grass", "nature")),
    ("dust_puff", "Dust puff", ("landing", "soft")), ("zap", "Zap", ("electric", "magic")),
    ("rise", "Riser", ("build-up",)), ("drop", "Falling whistle", ("cartoon", "fall")),
    ("slide_up", "Slide whistle up", ("cartoon", "jump")), ("bubble", "Bubble", ("water", "cartoon")),
    ("squeak", "Squeak", ("cartoon", "small")), ("sparkle", "Sparkle", ("magic", "reveal")),
    ("kick", "Kick drum", ("drum",)), ("snare", "Snare", ("drum",)), ("hihat", "Hi-hat", ("drum",)),
    ("clap", "Clap", ("drum", "hands")), ("wood_block", "Wood block", ("drum", "knock")),
]


def wav_bytes(x) -> bytes:
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm)
    return buf.getvalue()


LICENCE = """Outis bundled sound effects

Every file in this folder was synthesised by scripts/dev/sfx_bundle.py (noise and simple tones, fixed seed);
no recording or third-party sample was used.

To the extent possible under law, the authors have waived all copyright and related or neighbouring rights
to these sound files under the Creative Commons CC0 1.0 Universal Public Domain Dedication:
https://creativecommons.org/publicdomain/zero/1.0/

You may copy, modify, distribute and use them, even commercially, without asking permission or giving credit.
"""


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    rows = []
    for name, label, tags in SOUNDS:
        x = pad(norm(globals()["s_" + name]().astype(np.float64)))
        data = wav_bytes(x)
        with open(os.path.join(OUT, name + ".wav"), "wb") as fh:
            fh.write(data)
        rows.append({"name": name, "label": label, "tags": list(tags), "seconds": round(len(x) / SR, 3),
                     "sha256": hashlib.sha256(data).hexdigest(), "licence": "CC0-1.0"})
    with open(os.path.join(OUT, "SOUNDS.json"), "w", encoding="utf-8") as fh:
        json.dump({"licence": "CC0-1.0", "made_by": "scripts/dev/sfx_bundle.py", "sample_rate": SR,
                   "sounds": rows}, fh, indent=1)
        fh.write("\n")
    with open(os.path.join(OUT, "LICENSE.txt"), "w", encoding="utf-8") as fh:
        fh.write(LICENCE)
    total = sum(os.path.getsize(os.path.join(OUT, r["name"] + ".wav")) for r in rows)
    print(f"{len(rows)} sounds, {total / 1024:.0f} KB -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
