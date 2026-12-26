"""Rerunnable performance measurements.

    python scripts/dev/perf/measure.py                       # empty install
    python scripts/dev/perf/measure.py --seed --frontend     # large data, full run
    python scripts/dev/perf/measure.py --seed --scale 0.1    # quick
    python scripts/dev/perf/measure.py --json out.json       # machine-readable


"""
from __future__ import annotations

import argparse
import json
import os
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

USER, PASSWORD = "admin", "Perf-pass-123!"
CLK_TCK = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100

BOOT_ENV = {
    "OUTIS_DISABLE_MCP": "1",
    "OUTIS_VECTOR_WARMUP": "0",
    "OUTIS_TOOL_INDEX_PREWARM": "0",
    "OUTIS_TICKTICK_SYNC": "0",
    "HF_HUB_OFFLINE": "1",
    "OPENBLAS_NUM_THREADS": "1",
    "OMP_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "CHROMADB_PORT": "1",
    "AUTH_ENABLED": "true",
    "LOCALHOST_BYPASS": "false",
}


BUDGETS = {
    "startup": {"ready_s": 15.0, "settle_s": 60.0, "boot_rss_mb": 450.0},
    "idle_cpu_pct": 5.0,
    "rss_after_mb": 700.0,
    "routes": {
        "chat list": (250, 1000),
        "long chat page": (150, 1000),
        "long chat full": (600, 2000),
        "wiki tree": (1500, 3000),
        "gallery first page": (400, 1500),
        "gallery next page": (400, 1500),
        "settings": (150, 1000),
        "calendar month": (600, 2000),
        "automations": (1000, 15000),
        "automation runs": (300, 1000),
    },
    "frontend": {"dcl_ms": 4000, "sidebar_rows_ms": 6000, "panel_open_ms": 4000},
}


def check(result: dict, budgets: dict = BUDGETS) -> list[str]:
    """Budget violations of a ``run`` result (empty = within budget)."""
    bad = []
    st = result.get("startup", {})
    for key, limit in budgets["startup"].items():
        if st.get(key) is not None and st[key] > limit:
            bad.append(f"startup {key} {st[key]} > {limit}")
    for key in ("idle", "idle_after_routes"):
        pct = (result.get(key) or {}).get("cpu_pct")
        if pct is not None and pct > budgets["idle_cpu_pct"]:
            bad.append(f"{key} CPU {pct}% > {budgets['idle_cpu_pct']}%")
    for key in ("after_routes", "after_frontend"):
        rss = (result.get(key) or {}).get("rss_mb")
        if rss is not None and rss > budgets["rss_after_mb"]:
            bad.append(f"{key} RSS {rss} MB > {budgets['rss_after_mb']} MB")
    for label, r in (result.get("routes") or {}).items():
        if r.get("status") != 200:
            bad.append(f"route {label} answered {r.get('status')}")
            continue
        median, first = budgets["routes"].get(label, (1000, 5000))
        if r["median_ms"] > median:
            bad.append(f"route {label} median {r['median_ms']} ms > {median} ms")
        if r["first_ms"] > first:
            bad.append(f"route {label} first call {r['first_ms']} ms > {first} ms")
    fe = result.get("frontend")
    if fe:
        fb = budgets["frontend"]
        for key in ("dcl_ms", "sidebar_rows_ms"):
            if fe["first_load"][key] > fb[key]:
                bad.append(f"frontend {key} {fe['first_load'][key]} > {fb[key]}")
        for label, pr in fe["panels"].items():
            if "open_ms" not in pr:
                bad.append(f"panel {label}: {pr}")
            elif pr["open_ms"] > fb["panel_open_ms"]:
                bad.append(f"panel {label} open {pr['open_ms']} ms > {fb['panel_open_ms']} ms")
    return bad


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def proc_stats(pid: int) -> dict:
    """RSS (MB) and CPU-seconds (user+system) of one process, from /proc."""
    rss = 0.0
    try:
        with open(f"/proc/{pid}/status", encoding="ascii") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    rss = int(line.split()[1]) / 1024
                    break
        with open(f"/proc/{pid}/stat", encoding="ascii") as fh:
            fields = fh.read().rsplit(")", 1)[1].split()
        cpu = (int(fields[11]) + int(fields[12])) / CLK_TCK
    except (OSError, IndexError, ValueError):
        return {"rss_mb": None, "cpu_s": None}
    return {"rss_mb": round(rss, 1), "cpu_s": round(cpu, 2)}


# Boot settings; existing keys win. No wiki embedding (model download).
BOOT_SETTINGS = {"wiki_vectors": False}


def _seed_boot_settings(data: Path) -> None:
    path = data / "settings.json"
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        saved = saved if isinstance(saved, dict) else {}
    except (FileNotFoundError, ValueError):
        saved = {}
    merged = {**BOOT_SETTINGS, **saved}
    if merged != saved:
        path.write_text(json.dumps(merged, indent=2), encoding="utf-8")


class Server:
    """One uvicorn process on a data dir; ``boot()`` returns startup numbers."""

    def __init__(self, data_dir: Path, extra_env: dict | None = None):
        self.data = Path(data_dir)
        self.port = _free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self.extra_env = extra_env or {}
        self.proc = None
        self.log_path = self.data.parent / "perf-server.log"

    def boot(self, timeout: float = 120.0) -> dict:
        import urllib.request
        env = dict(os.environ, **BOOT_ENV, OUTIS_DATA_DIR=str(self.data), APP_PORT=str(self.port))
        env.update(self.extra_env)
        env.pop("DATABASE_URL", None)
        self.data.mkdir(parents=True, exist_ok=True)
        _seed_boot_settings(self.data)
        log = open(self.log_path, "w")
        t0 = time.perf_counter()
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=str(REPO_ROOT), env=env, stdout=log, stderr=subprocess.STDOUT)
        deadline = t0 + timeout
        while time.perf_counter() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError("server exited: " + self.log_path.read_text(errors="replace")[-3000:])
            try:
                urllib.request.urlopen(self.base + "/login", timeout=2)
                break
            except Exception:
                time.sleep(0.05)
        else:
            raise RuntimeError("server did not answer in time")
        ready_s = time.perf_counter() - t0
        return {"ready_s": round(ready_s, 2), **{f"boot_{k}": v for k, v in proc_stats(self.proc.pid).items()}}

    def settle(self, quiet_pct: float = 5.0, step: float = 0.5, timeout: float = 180.0) -> dict:
        """Seconds until startup work done: two steps under ``quiet_pct`` CPU."""
        t0 = time.perf_counter()
        prev = self.stats()["cpu_s"] or 0.0
        quiet = 0
        while time.perf_counter() - t0 < timeout and quiet < 2:
            time.sleep(step)
            cur = self.stats()["cpu_s"] or 0.0
            quiet = quiet + 1 if (cur - prev) / step * 100 < quiet_pct else 0
            prev = cur
        st = self.stats()
        return {"settle_s": round(time.perf_counter() - t0 - quiet * step, 1),
                "settled_rss_mb": st["rss_mb"], "settled_cpu_s": st["cpu_s"]}

    def stats(self) -> dict:
        return proc_stats(self.proc.pid)

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(15)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def login(base: str):
    """Create the admin account (first run) and return a logged-in httpx client."""
    import httpx
    client = httpx.Client(base_url=base, timeout=60.0, follow_redirects=False)
    client.post("/api/auth/setup", json={"username": USER, "password": PASSWORD})
    r = client.post("/api/auth/login", json={"username": USER, "password": PASSWORD})
    r.raise_for_status()
    client.post("/api/auth/settings", json={"search_url": f"http://127.0.0.1:{_free_port()}",
                                           "search_fallback_chain": ["disabled"]})
    return client


def key_routes(long_chat_id: str | None) -> list[tuple[str, str]]:
    """(label, path) of the routes the main panels load first."""
    from datetime import date, timedelta
    first = date.today().replace(day=1)
    grid_start = first - timedelta(days=first.weekday() + 1)
    grid_end = grid_start + timedelta(days=42)
    routes = [
        ("chat list", "/api/sessions"),
        ("wiki tree", "/api/vault/tree"),
        ("gallery first page", "/api/gallery/library?offset=0&limit=60&sort=recent"),
        ("gallery next page", "/api/gallery/library?offset=60&limit=60&sort=recent"),
        ("settings", "/api/auth/settings"),
        ("calendar month", f"/api/calendar/events?start={grid_start.isoformat()}T00:00:00"
                           f"&end={grid_end.isoformat()}T00:00:00"),
        ("automations", "/api/automations"),
        ("automation runs", "/api/automations/runs/recent"),
    ]
    if long_chat_id:
        routes[1:1] = [("long chat page", f"/api/history/{long_chat_id}?limit=50"),
                       ("long chat full", f"/api/history/{long_chat_id}")]
    return routes


def time_routes(client, routes, repeat: int = 5) -> dict:
    out = {}
    import httpx
    for label, path in routes:
        try:
            r = client.get(path)
            first_ms = r.elapsed.total_seconds() * 1000
            samples = []
            for _ in range(repeat):
                t0 = time.perf_counter()
                r = client.get(path)
                samples.append((time.perf_counter() - t0) * 1000)
        except httpx.TimeoutException:
            out[label] = {"path": path, "status": "timeout", "bytes": 0, "first_ms": float("inf"),
                          "median_ms": float("inf"), "p95_ms": float("inf"), "max_ms": float("inf")}
            continue
        samples.sort()
        out[label] = {"path": path, "status": r.status_code, "bytes": len(r.content),
                      "first_ms": round(first_ms, 1),
                      "median_ms": round(statistics.median(samples), 1),
                      "p95_ms": round(samples[min(len(samples) - 1, int(round(0.95 * (len(samples) - 1))))], 1),
                      "max_ms": round(samples[-1], 1)}
    return out


def idle_cpu(server: Server, seconds: float) -> dict:
    a = server.stats()
    time.sleep(seconds)
    b = server.stats()
    if a["cpu_s"] is None or b["cpu_s"] is None:
        return {"window_s": seconds, "cpu_pct": None}
    return {"window_s": seconds, "cpu_pct": round(100 * (b["cpu_s"] - a["cpu_s"]) / seconds, 2)}


_STRIPE = '.dock-stripe-btn[data-key="{}"]'
_SETTINGS_MENU = "#top-settings"
PANELS = [
    ("wiki", _STRIPE.format("library"), "#doclib-modal .vault-tree-row"),
    ("gallery", "js:gallery", "#gallery-grid .gallery-card, #gallery-grid .gallery-empty"),
    ("studio", _STRIPE.format("studio"), "#gallery-create-container .gcreate-tpl"),
    ("tasks", _STRIPE.format("tasks"), "#todos-modal .todo-row, #todos-modal .todos-empty"),
    ("automations", _STRIPE.format("automations"), "#automations-modal #automations-list .automation-card, #automations-modal .automations-empty"),
    ("settings", _SETTINGS_MENU, "#settings-modal:not(.hidden) .settings-layout"),
]
CLOSE_JS = """() => { document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})); }"""


def frontend(base: str, long_chat_id: str | None, width: int = 1280, height: int = 800) -> dict:
    """First load and per-panel open times in headless Chromium."""
    from playwright.sync_api import sync_playwright
    out = {"viewport": f"{width}x{height}", "panels": {}}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": width, "height": height})
        page = ctx.new_page()
        page.request.post(base + "/api/auth/login", data={"username": USER, "password": PASSWORD})
        api_calls = []
        page.on("requestfinished", lambda req: api_calls.append(req) if "/api/" in req.url else None)
        t0 = time.perf_counter()
        page.goto(base + "/", wait_until="load")
        load_wall = time.perf_counter() - t0
        page.wait_for_selector("#session-list .session-item", state="attached", timeout=60000)
        sidebar_wall = time.perf_counter() - t0
        nav = page.evaluate("""() => { const n = performance.getEntriesByType('navigation')[0];
            return {dcl: n.domContentLoadedEventEnd, load: n.loadEventEnd,
                    resources: performance.getEntriesByType('resource').length,
                    transfer_kb: Math.round(performance.getEntriesByType('resource')
                        .reduce((a, r) => a + (r.transferSize || 0), 0) / 1024)}; }""")
        out["first_load"] = {"dcl_ms": round(nav["dcl"]), "load_ms": round(nav["load"]),
                             "load_wall_ms": round(load_wall * 1000),
                             "sidebar_rows_ms": round(sidebar_wall * 1000),
                             "sidebar_rows": page.locator("#session-list .session-item").count(),
                             "resources": nav["resources"], "transfer_kb": nav["transfer_kb"],
                             "api_calls": len(api_calls)}
        page.wait_for_load_state("networkidle")
        if long_chat_id:
            api_calls.clear()
            t0 = time.perf_counter()
            page.evaluate("id => document.querySelector(`#session-list .session-item[data-session-id=\"${id}\"]`).click()",
                          long_chat_id)
            page.wait_for_function(
                "() => document.querySelectorAll('#chat-history .msg').length > 0",
                timeout=60000)
            out["panels"]["long chat"] = _panel_result(page, t0, api_calls,
                                                      "#chat-history .msg")
            page.wait_for_load_state("networkidle")
        for label, opener, ready in PANELS:
            api_calls.clear()
            if not opener.startswith("js:") and not page.locator(opener).count():
                out["panels"][label] = {"skipped": f"{opener} missing"}
                continue
            t0 = time.perf_counter()
            if opener.startswith("js:"):
                page.evaluate("k => import('/static/js/ui/window/registry.js').then(m => m.openWindow(k))", opener[3:])
                if label == "gallery":
                    page.wait_for_selector("#gallery-photos", state="attached", timeout=60000)
                    page.evaluate("() => document.querySelector('#gallery-photos .gallery-tab[data-tab=images]')?.click()")
            else:
                page.evaluate("sel => document.querySelector(sel).click()", opener)
            if opener == _SETTINGS_MENU:
                page.wait_for_selector(".app-context-menu.top-bar-pop [role=menuitem]", timeout=10000)
                page.evaluate("() => document.querySelector('.app-context-menu.top-bar-pop [role=menuitem]').click()")
            try:
                page.wait_for_selector(ready, state="attached", timeout=60000)
            except Exception as exc:
                out["panels"][label] = {"error": str(exc).splitlines()[0]}
                page.evaluate(CLOSE_JS)
                continue
            out["panels"][label] = _panel_result(page, t0, api_calls, ready)
            page.wait_for_load_state("networkidle")
            out["panels"][label]["settled_ms"] = round((time.perf_counter() - t0) * 1000)
            page.evaluate(CLOSE_JS)
            page.keyboard.press("Escape")
        heap = page.evaluate("() => performance.memory ? Math.round(performance.memory.usedJSHeapSize / 1048576) : null")
        out["js_heap_mb"] = heap
        out["dom_nodes"] = page.evaluate("() => document.getElementsByTagName('*').length")
        browser.close()
    return out


def _panel_result(page, t0, api_calls, selector) -> dict:
    ms = round((time.perf_counter() - t0) * 1000)
    calls = []
    for req in list(api_calls):
        timing = req.timing or {}
        dur = timing.get("responseEnd", -1)
        path = req.url.split("//", 1)[-1].split("/", 1)[-1]
        calls.append({"path": "/" + path[:120], "ms": round(dur) if dur and dur > 0 else None})
    return {"open_ms": ms, "rows": page.locator(selector).count(), "api": calls}


def run(seed: bool, scale: float, do_frontend: bool, idle_s: float, repeat: int, keep: str | None,
        counts: dict | None = None, viewport: tuple = (1280, 800)) -> dict:
    tmp = keep or tempfile.mkdtemp(prefix="outis-perf-")
    data = Path(tmp) / "data"
    result = {"seeded": seed, "scale": scale if seed else 0, "python": sys.version.split()[0],
              "cpus": os.cpu_count(), "when": time.strftime("%Y-%m-%d %H:%M")}
    long_chat_id = None
    if seed and not (data / "app.db").exists():
        from scripts.dev.perf.seed import seed as do_seed
        t0 = time.perf_counter()
        info = do_seed(str(data), owner=USER, scale=scale, counts=counts)
        result["seed"] = {"wall_s": round(time.perf_counter() - t0, 1), **info}
    if seed:
        from scripts.dev.perf.seed import LONG_CHAT_ID
        long_chat_id = LONG_CHAT_ID
    server = Server(data)
    try:
        result["startup"] = server.boot()
        client = login(server.base)
        result["startup"].update(server.settle())
        result["idle"] = idle_cpu(server, idle_s)
        result["routes"] = time_routes(client, key_routes(long_chat_id), repeat=repeat)
        result["after_routes"] = server.stats()
        result["idle_after_routes"] = idle_cpu(server, idle_s)
        if do_frontend:
            result["frontend"] = frontend(server.base, long_chat_id, *viewport)
            result["after_frontend"] = server.stats()
    finally:
        server.stop()
    return result


def render(result: dict) -> str:
    lines = [f"seeded={result['seeded']} scale={result['scale']} python={result['python']} "
             f"cpus={result['cpus']} at {result['when']}"]
    if "seed" in result:
        lines.append(f"seed: {result['seed']['wall_s']} s {json.dumps(result['seed']['timings'])}")
    s = result["startup"]
    lines.append(f"startup: ready {s['ready_s']} s, RSS {s['boot_rss_mb']} MB, CPU {s['boot_cpu_s']} s")
    lines.append(f"startup settled (background work done) after a further {s['settle_s']} s: "
                 f"RSS {s['settled_rss_mb']} MB, CPU {s['settled_cpu_s']} s")
    lines.append(f"idle CPU: {result['idle']['cpu_pct']} % over {result['idle']['window_s']} s after settle, "
                 f"{result['idle_after_routes']['cpu_pct']} % after the route calls")
    lines.append(f"RSS after routes: {result['after_routes']['rss_mb']} MB")
    lines.append("routes (ms): first / median / p95 / max  [status, KB]")
    for label, r in result["routes"].items():
        lines.append(f"  {label:20s} {r['first_ms']:8.1f} {r['median_ms']:8.1f} {r['p95_ms']:8.1f} "
                     f"{r['max_ms']:8.1f}  [{r['status']}, {r['bytes'] // 1024}]")
    fe = result.get("frontend")
    if fe:
        f = fe["first_load"]
        lines.append(f"frontend {fe['viewport']}: DCL {f['dcl_ms']} ms, load {f['load_ms']} ms, sidebar rows "
                     f"{f['sidebar_rows']} at {f['sidebar_rows_ms']} ms, {f['resources']} resources, "
                     f"{f['transfer_kb']} KB, {f['api_calls']} API calls")
        for label, pr in fe["panels"].items():
            if "open_ms" in pr:
                slow = sorted((c for c in pr["api"] if c["ms"]), key=lambda c: -c["ms"])[:3]
                lines.append(f"  {label:12s} open {pr['open_ms']:6d} ms, settled {pr.get('settled_ms', '-')} ms, "
                             f"rows {pr['rows']}; slowest API: "
                             + ", ".join(f"{c['path']} {c['ms']}" for c in slow))
            else:
                lines.append(f"  {label:12s} {pr}")
        lines.append(f"  JS heap {fe['js_heap_mb']} MB, DOM nodes {fe['dom_nodes']}, "
                     f"server RSS after {result['after_frontend']['rss_mb']} MB")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seed", action="store_true", help="fill the data dir with scripts/dev/perf/seed.py first")
    ap.add_argument("--scale", type=float, default=1.0, help="seed size multiplier")
    ap.add_argument("--frontend", action="store_true", help="also time first load and panels in Chromium")
    ap.add_argument("--idle", type=float, default=10.0, help="idle CPU window, seconds")
    ap.add_argument("--repeat", type=int, default=5, help="timed calls per route")
    ap.add_argument("--keep", help="work dir to reuse (a seeded data dir there is not re-seeded)")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=COUNT",
                    help="override one seed count (see scripts/dev/perf/seed.py --help)")
    ap.add_argument("--json", help="also write the raw result here")
    ap.add_argument("--viewport", default="1280x800", help="browser size for --frontend, e.g. 390x844")
    ap.add_argument("--check", action="store_true", help="exit 1 when a budget (BUDGETS) is exceeded")
    args = ap.parse_args(argv)
    counts = dict(item.split("=", 1) for item in args.set)
    viewport = tuple(int(v) for v in args.viewport.lower().split("x", 1))
    result = run(args.seed, args.scale, args.frontend, args.idle, args.repeat, args.keep, counts, viewport)
    if args.json:
        Path(args.json).write_text(json.dumps(result, indent=2), encoding="utf-8")
    sys.stdout.write(render(result))
    bad = check(result)
    if bad:
        sys.stdout.write("over budget:\n" + "".join(f"  {b}\n" for b in bad))
    elif args.check:
        sys.stdout.write("all within budget\n")
    return 1 if (bad and args.check) else 0


if __name__ == "__main__":
    raise SystemExit(main())
