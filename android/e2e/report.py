#!/usr/bin/env python3
"""Run `am instrument -r` and turn its raw output into results.json + summary.md.

  report.py capture <raw-out> -- <command...>   run the command, tee its output, stamp each line
  report.py summarize <out-dir>                  parse every instrument-*.raw in <out-dir>

The raw output has no times, so `capture` writes `<raw-out>.times` (one epoch
time per line) and `summarize` takes each test's duration from its start and
end status blocks.

results.json:
  {"summary": {"total", "passed", "failed", "errors", "skipped", "crashed_run"},
   "tests": [{"class", "name", "status", "duration_s", "message", "stack", "screenshots": [...]}],
   "runs": [{"file", "result_code", "result_text"}]}
status is one of passed / failed / error / skipped / assumption_failed / incomplete.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

STATUS = {"0": "passed", "-1": "error", "-2": "failed", "-3": "skipped", "-4": "assumption_failed"}


def capture(raw_path: str, cmd: list[str]) -> int:
    with open(raw_path, "w") as raw, open(raw_path + ".times", "w") as times:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        assert p.stdout is not None
        cls = name = ""
        for line in p.stdout:
            raw.write(line)
            raw.flush()
            times.write(f"{time.time():.3f}\n")
            if line.startswith("INSTRUMENTATION_STATUS: test="):
                name = line.split("=", 1)[1].strip()
            elif line.startswith("INSTRUMENTATION_STATUS: class="):
                cls = line.split("=", 1)[1].strip().rsplit(".", 1)[-1]
            elif line.startswith("INSTRUMENTATION_STATUS_CODE:"):
                code = line.split(":", 1)[1].strip()
                if code != "1":
                    print(f"  {STATUS.get(code, code):>17}  {cls}.{name}", flush=True)
            elif line.startswith(("INSTRUMENTATION_RESULT", "INSTRUMENTATION_FAILED")):
                print(" ", line.rstrip(), flush=True)
        return p.wait()


def parse_raw(path: str):
    lines = open(path, errors="replace").read().split("\n")
    try:
        times = [float(x) for x in open(path + ".times").read().split()]
    except OSError:
        times = []
    tests, run = [], {"file": os.path.basename(path), "result_code": None, "result_text": ""}
    cur: dict = {}
    key = None
    started: dict = {}
    for i, line in enumerate(lines):
        t = times[i] if i < len(times) else None
        m = re.match(r"INSTRUMENTATION_STATUS: (\w+)=(.*)", line)
        if m:
            key = m.group(1)
            cur[key] = m.group(2)
            continue
        m = re.match(r"INSTRUMENTATION_STATUS_CODE: (-?\d+)", line)
        if m:
            code = m.group(1)
            ident = (cur.get("class", ""), cur.get("test", ""))
            if code == "1":
                started[ident] = t
            else:
                t0 = started.pop(ident, None)
                tests.append({
                    "class": ident[0], "name": ident[1], "status": STATUS.get(code, f"code {code}"),
                    "duration_s": round(t - t0, 2) if (t is not None and t0 is not None) else None,
                    "message": _first_line(cur.get("stack", "")),
                    "stack": cur.get("stack", ""),
                })
            cur, key = {}, None
            continue
        m = re.match(r"INSTRUMENTATION_(RESULT|CODE|FAILED): ?(.*)", line)
        if m:
            key = None
            if m.group(1) == "CODE":
                run["result_code"] = m.group(2).strip()
            else:
                run["result_text"] += line + "\n"
            continue
        if key and not line.startswith("INSTRUMENTATION_"):
            cur[key] = cur.get(key, "") + "\n" + line
        elif line.strip() and not line.startswith("INSTRUMENTATION_"):
            run["result_text"] += line + "\n"
    # A test that started but never ended: the process died under it.
    for (cls, name), _t0 in started.items():
        tests.append({"class": cls, "name": name, "status": "incomplete", "duration_s": None,
                      "message": "test started but never finished (process crash?)", "stack": ""})
    return tests, run


def _first_line(stack: str) -> str:
    for line in stack.strip().splitlines():
        if line.strip():
            return line.strip()[:500]
    return ""


def summarize(out_dir: str) -> int:
    raws = sorted(f for f in os.listdir(out_dir) if f.startswith("instrument-") and f.endswith(".raw"))
    all_tests, runs = [], []
    for f in raws:
        tests, run = parse_raw(os.path.join(out_dir, f))
        all_tests += tests
        runs.append(run)
    shots_dir = os.path.join(out_dir, "screenshots")
    shots = sorted(os.listdir(shots_dir)) if os.path.isdir(shots_dir) else []
    for t in all_tests:
        short = t["class"].rsplit(".", 1)[-1]
        prefix = f"{short}.{t['name']}__"
        t["screenshots"] = [f"screenshots/{s}" for s in shots if s.startswith(prefix)]
    bad = [t for t in all_tests if t["status"] not in ("passed", "skipped", "assumption_failed")]
    crashed_run = any("Process crashed" in r["result_text"] or "INSTRUMENTATION_FAILED" in r["result_text"]
                      for r in runs)
    summary = {
        "total": len(all_tests),
        "passed": sum(t["status"] == "passed" for t in all_tests),
        "failed": sum(t["status"] == "failed" for t in all_tests),
        "errors": sum(t["status"] in ("error", "incomplete") for t in all_tests),
        "skipped": sum(t["status"] in ("skipped", "assumption_failed") for t in all_tests),
        "crashed_run": crashed_run,
    }
    with open(os.path.join(out_dir, "results.json"), "w") as f:
        json.dump({"summary": summary, "tests": all_tests, "runs": runs}, f, indent=2)

    md = ["# Android e2e results", ""]
    md.append(f"{summary['passed']} passed, {summary['failed']} failed, {summary['errors']} errors, "
              f"{summary['skipped']} skipped, {summary['total']} total."
              + (" **An instrumentation run crashed.**" if crashed_run else ""))
    md += ["", "| Test | Status | Time (s) | Message |", "|---|---|---|---|"]
    for t in all_tests:
        short = t["class"].rsplit(".", 1)[-1]
        msg = (t["message"] or "").replace("|", "\\|")[:160]
        md.append(f"| {short}.{t['name']} | {t['status']} | {t['duration_s'] if t['duration_s'] is not None else ''} | {msg} |")
    if bad:
        md += ["", "## Failures", ""]
        for t in bad:
            short = t["class"].rsplit(".", 1)[-1]
            md += [f"### {short}.{t['name']} ({t['status']})", "", "```", (t["stack"] or t["message"]).strip()[:4000], "```"]
            md += [f"- [{s}]({s})" for s in t["screenshots"]] + [""]
    crash_file = os.path.join(out_dir, "crashes.txt")
    crash_lines = open(crash_file, errors="replace").read().splitlines() if os.path.exists(crash_file) else []
    fatal = [l for l in crash_lines if "AndroidRuntime" in l or "FATAL" in l]
    md += ["", f"## Crash lines ({len(crash_lines)} error lines, {len(fatal)} AndroidRuntime/FATAL)", ""]
    if fatal:
        md += ["```"] + fatal[:80] + ["```"]
    else:
        md.append("No AndroidRuntime / FATAL lines. All `E/` lines of the app: `crashes.txt`.")
    md += ["", "## Screenshots", ""]
    for t in all_tests:
        if t["screenshots"]:
            short = t["class"].rsplit(".", 1)[-1]
            md.append(f"- {short}.{t['name']}: " + ", ".join(f"[{os.path.basename(s)}]({s})" for s in t["screenshots"]))
    tour = [s for s in shots if s.startswith("tour__")]
    if tour:
        md += ["", f"## Screenshot tour ({sum(s.endswith('.png') for s in tour)} screens)", ""]
        md += [f"- [{s}](screenshots/{s})" for s in tour]
        notes = os.path.join(shots_dir, "tour__NOTES.txt")
        if os.path.exists(notes):
            md += ["", "Skipped steps:", "", "```", open(notes, errors="replace").read().strip()[:4000], "```"]
    for r in runs:
        if r["result_text"].strip():
            md += ["", f"## Runner output ({r['file']})", "", "```", r["result_text"].strip()[:3000], "```"]
    with open(os.path.join(out_dir, "summary.md"), "w") as f:
        f.write("\n".join(md) + "\n")
    print(f"  {summary['passed']} passed, {summary['failed']} failed, {summary['errors']} errors, "
          f"{summary['skipped']} skipped, {summary['total']} total")
    return 0 if (not bad and summary["total"] > 0 and not crashed_run) else 1


def main() -> int:
    if len(sys.argv) >= 4 and sys.argv[1] == "capture" and "--" in sys.argv:
        i = sys.argv.index("--")
        return capture(sys.argv[2], sys.argv[i + 1:])
    if len(sys.argv) == 3 and sys.argv[1] == "summarize":
        return summarize(sys.argv[2])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
