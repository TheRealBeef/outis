"""Video render self-test against the sandbox's own ffmpeg. The render graph leans on filter details that
change between ffmpeg releases (adelay timestamps, seeks in TS, VP9 through movie), and the sandbox image
follows Debian's ffmpeg, so run this after an image rebuild:

    docker exec -it outis python scripts/ops/video_selftest.py

It makes sources with known content in the sandbox (1 kHz beeps at whole seconds; a TS and a WebM), renders a few
edit lists with the app's own graph builder over the real sandbox transport, and checks each beep lands at its
expected time within one audio frame (onsets from ffmpeg's silencedetect). Exit 0 = all pass."""
from __future__ import annotations

import asyncio
import re
import shlex
import shutil
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.video import ffmpeg as F  # noqa: E402
from src.video import jobs as J  # noqa: E402
from src.video import spec as S  # noqa: E402

TOL = 1024 / 48000 + 0.005
BEEPS = "aevalsrc='if(lt(mod(t,1),0.1),0.8*sin(2*PI*1000*t),0)':s=48000:d=8"
SOURCES = {
    "c.mp4": f"-f lavfi -i testsrc2=s=320x180:r=25:d=8 -f lavfi -i \"{BEEPS}\" -c:v libx264 -g 25 -c:a aac -shortest",
    "c.ts": f"-f lavfi -i testsrc2=s=320x180:r=25:d=8 -f lavfi -i \"{BEEPS}\" -c:v libx264 -g 25 -c:a aac -shortest",
    "c.webm": f"-f lavfi -i testsrc2=s=320x180:r=25:d=8 -f lavfi -i \"{BEEPS}\" -c:v libvpx-vp9 -deadline realtime "
              "-c:a libopus -shortest",
    "b.wav": f"-f lavfi -i \"{BEEPS}\"",
}
CASES = [
    ("one sound from a seek", {"tracks": [{"kind": "video", "clips": [{"src": "c.mp4", "in": 1, "out": 5, "start": 2}]}]},
     [2, 3, 4, 5]),
    ("ducked bed alone", {"tracks": [{"kind": "audio", "clips": [{"src": "b.wav", "start": 1.5, "out": 3.5,
                                                                   "duck": True}]}]}, [1.5, 2.5, 3.5]),
    ("TS video clip (start time past 0)", {"tracks": [{"kind": "video", "clips": [
        {"src": "c.ts", "in": 2, "out": 6, "start": 1}]}]}, [1, 2, 3, 4]),
    ("WebM video clip", {"tracks": [{"kind": "video", "clips": [{"src": "c.webm", "in": 2, "out": 6, "start": 1}]}]},
     [1, 2, 3, 4]),
]


async def _run(remote: str, script: str, timeout: int = 300) -> str:
    res = await J.run_remote(f"cd {shlex.quote(remote)} || exit 1\n{script}\n", timeout=timeout)
    return str(res.get("output") or "") + str(res.get("error") or "")


def onsets(text: str) -> list:
    return [round(float(x), 3) for x in re.findall(r"silence_end:\s*([0-9.]+)", text)]


async def main() -> int:
    from src.sandbox.remote_shell import sandbox_path
    from src.workspace.files import default_root_path
    if not J.sandbox_ready():
        print("No sandbox container is set up.")
        return 2
    root = Path(default_root_path() or ".") / f".outis-video-selftest-{uuid.uuid4().hex[:8]}"
    root.mkdir(parents=True)
    try:
        remote = sandbox_path(str(root))
        if not remote:
            print(f"{root} is not in the shared workspace.")
            return 2
        print((await _run(remote, "ffmpeg -version | head -1")).strip())
        await _run(remote, "umask 0002\n" + "\n".join(f"ffmpeg -loglevel error -y {a} {n}" for n, a in SOURCES.items()))
        fails = 0
        for k, (name, raw, want) in enumerate(CASES):
            job = root / f"j{k}"
            (job / "in").mkdir(parents=True)
            spec, _n = S.validate(raw)
            rels = {}
            for i, src in enumerate(S.sources(spec), 1):
                rels[src] = f"in/{i:03d}{Path(src).suffix}"
                shutil.copy(root / src, job / rels[src])
            J._share_tree(job)
            rjob = sandbox_path(str(job))
            probed = await J.probe_many(rjob, list(rels.values()))
            inputs = {s: {"path": r, **probed.get(r, {})} for s, r in rels.items()}
            placed = S.place(spec, {s: probed.get(r, {}) for s, r in rels.items()})
            built = F.build(placed, {"inputs": inputs, "texts": {}, "anims": {}, "narration": {}, "captions": [],
                                     "chapters": None}, preview=True)
            (job / F.GRAPH_FILE).write_text(built["graph"])
            J._share_tree(job)
            await _run(rjob, f"umask 0002\n{shlex.join(built['argv'])} 2> {F.LOG_FILE}")
            text = await _run(rjob, f"ffmpeg -nostdin -hide_banner -i {built['out']} -vn -af "
                                    "silencedetect=n=-30dB:d=0.3 -f null - 2>&1")
            got = onsets(text)
            ok = len(got) >= len(want) and all(abs(g - w) <= TOL for g, w in zip(got, want))
            fails += not ok
            print(f"{'PASS' if ok else 'FAIL'} {name}: onsets {got[:len(want) + 1]} want {want}")
        return 1 if fails else 0
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
