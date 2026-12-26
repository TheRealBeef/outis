"""App import footprint (RSS, modules, import time, memory).

    python scripts/dev/measure_import_footprint.py [--top 25] [--out FILE]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile

_PROBE = r'''
import json, os, sys, tracemalloc
tracemalloc.start(1)
os.environ.setdefault("OUTIS_TICKTICK_SYNC", "0")
import app  # noqa: F401
snap = tracemalloc.take_snapshot()
by_pkg = {}
for stat in snap.statistics("filename"):
    fn = stat.traceback[0].filename
    parts = fn.replace("\\", "/").split("/")
    pkg = "?"
    if fn.startswith("<"):
        pkg = fn.split(" ")[0].strip("<>") or "frozen"
    elif "site-packages" in parts:
        i = parts.index("site-packages")
        pkg = parts[i + 1] if i + 1 < len(parts) else "?"
    elif "lib" in parts and any(p.startswith("python3") for p in parts):
        pkg = "stdlib"
    else:
        root = os.getcwd().replace("\\", "/")
        rel = fn.replace("\\", "/")
        pkg = rel[len(root) + 1:].split("/")[0] if rel.startswith(root) else "other"
    pkg = pkg.split(".")[0]
    by_pkg[pkg] = by_pkg.get(pkg, 0) + stat.size
rss = 0
with open("/proc/self/status") as fh:
    for line in fh:
        if line.startswith("VmRSS:"):
            rss = int(line.split()[1]) // 1024
print(json.dumps({"rss_mb": rss, "modules": len(sys.modules),
                  "traced_mb": round(sum(by_pkg.values()) / 1e6, 1),
                  "by_pkg": sorted(by_pkg.items(), key=lambda kv: -kv[1])[:60]}))
'''


def _run(cmd, env):
    return subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=os.getcwd())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    env = dict(os.environ)
    env.setdefault("CHROMADB_PORT", "1")
    with tempfile.TemporaryDirectory() as data_dir:
        env["OUTIS_DATA_DIR"] = data_dir
        mem = _run([sys.executable, "-c", _PROBE], env)
        if mem.returncode != 0:
            sys.stderr.write(mem.stderr[-4000:])
            return 1
        stats = json.loads(mem.stdout.strip().splitlines()[-1])
        plain = _run([sys.executable, "-c",
                      "import os;os.environ.setdefault('OUTIS_TICKTICK_SYNC','0');import app,sys;"
                      "print([l for l in open('/proc/self/status') if l.startswith('VmRSS')][0].split()[1], len(sys.modules))"], env)
        imp = _run([sys.executable, "-X", "importtime", "-c",
                    "import os;os.environ.setdefault('OUTIS_TICKTICK_SYNC','0');import app"], env)
    cumulative = {}
    for line in imp.stderr.splitlines():
        if not line.startswith("import time:") or "|" not in line:
            continue
        try:
            head, cum_us, raw = line.split("|", 2)
            cum = int(cum_us.strip())
            name = raw.strip()
            if "." not in name:
                cumulative[name] = max(cumulative.get(name, 0), cum)
        except ValueError:
            continue
    rss_kb, n_mod = (plain.stdout.split() + ["0", "0"])[:2]
    import platform
    import time
    lines = ["# Import footprint of `app` (no server run). Rerun (todo S3a):",
             "#   python scripts/dev/measure_import_footprint.py --out scripts/dev/baselines/import-footprint-baseline.txt",
             f"# {time.strftime('%Y-%m-%d')}, Python {platform.python_version()}, {os.cpu_count()} CPUs. "
             ""
             "",
             f"RSS after import (MB): {int(rss_kb) // 1024}",
             f"Modules loaded: {n_mod}",
             f"Memory traced during import (MB): {stats['traced_mb']}",
             "", f"Top {args.top} top-level packages by cumulative import time (ms):"]
    for name, us in sorted(cumulative.items(), key=lambda kv: -kv[1])[:args.top]:
        lines.append(f"  {us / 1000:9.1f}  {name}")
    lines += ["", f"Top {args.top} packages by memory allocated during import (MB):"]
    for name, size in stats["by_pkg"][:args.top]:
        lines.append(f"  {size / 1e6:9.1f}  {name}")
    text = "\n".join(lines) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
