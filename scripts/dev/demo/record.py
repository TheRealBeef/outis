"""Record the README clip from the demo content, with a corner title per area. Replies are scripted; the app, its tools and its pages are real.

    python -m scripts.dev.demo.record [--out assets/demo] [--still assets/branding/outis-home.webp]

Starts its own Outis on a spare port with an empty data folder and removes both afterwards.
"""
from __future__ import annotations

import argparse
import io
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from PIL import Image
from playwright.sync_api import sync_playwright

from scripts.dev.demo.film import H, W, Film
from scripts.dev.demo.pictures import draw_all
from scripts.dev.demo.seed import Api, seed

ROOT = pathlib.Path(__file__).resolve().parents[3]
MODEL = "local model"
SUIT = "Design the Moon suits: four legs, one tail"

PAGES = {
    "Rocket plan 2": """To the [[Moon]] and back. Replaces [[Rocket plan 1]], which had 2.1 km/s and ended in the [[Pond]].

## Speed

| Leg | Needed | Planned |
|---|---|---|
| Ground to orbit | 9.4 km/s | 10.3 km/s |
| Orbit to the ground of the Moon | 5.9 km/s | 6.5 km/s |
| Moon to home | 2.8 km/s | 3.1 km/s |
| **Total** | **18.1 km/s** | **19.9 km/s** |

## Parts

- [[Rocket stages]]: three, each drops when empty
- [[Moon landing]]: four legs, for slopes up to 15 degrees
- [[Way home]]: hay for nine days, six needed

## Before launch

1. Test the [[Rocket fuel]]; hay burns slowly
2. Clear the [[Launch field]] and tell the [[Farmers]] it is a silo
3. Ask [[Gertrude]] for a day without birthdays""",
    "Rocket stages": """Three stages of [[Rocket plan 2]]; each drops when empty.

| Stage | Job | Speed | Drops |
|---|---|---|---|
| 1 Barn | Ground to orbit | 10.3 km/s | in the [[Pond]], on purpose |
| 2 Shed | Orbit to the [[Moon]] | 6.5 km/s | stays there, as a hayloft |
| 3 Bucket | Moon to home | 3.1 km/s | lands with the crew |

## Why three

- One heavy piece got 2.1 km/s: it carried its empty barn all the way
- Each stage lifts only what is still needed
- The last one is small enough for the [[Way home]]

## Still to check

1. Do the clamps open after [[Weather]]?
2. Does the shed stand on its legs? See [[Moon landing]]
3. Who sweeps the [[Pond]]?

Fuel: [[Rocket fuel]]. Built by [[Morris]], who has not seen it yet.""",
    "Moon landing": """How [[Rocket plan 2]] comes down on the [[Moon]].

- Four legs, 9 m apart; stands on slopes up to 15 degrees
- The legs fold: 9 m does not fit through the barn door
- Engine off at 1 m
- Tested on the hill in the [[North meadow]]

Part of [[Rocket stages]].""",
    "Way home": """From the [[Moon]] back to the [[Launch field]], for [[Rocket plan 2]].

- 3.1 km/s in the last of the [[Rocket stages]]
- [[Hay]] for nine days, six needed
- Lands in the [[Pond]], which we have practised""",
}
POINTS = ["At least 18.1 km/s in total, with 10% to spare", "Every leg has its own speed and fuel figure",
          "Lands upright on a slope of 15 degrees", "Brings the crew back, with hay for three extra days",
          "Rocket plan 1 stays readable, marked as replaced"]


def script():
    """The model's answers."""
    from tests.helpers.fake_llm import Script, Tools
    s = Script(default="Rocket plan 2 is ready.")
    s.tool("find_wiki", {"action": "read", "target": "Rocket plan 1"})
    s.tool("propose_plan", {
        "title": "Rocket plan 2: to the Moon and back",
        "goal": "Plan 1 had 2.1 km/s and no way home. The Moon and back takes 18.1 km/s, so this one plans every leg.",
        "steps": [{"text": "List why Rocket plan 1 ended in the pond"},
                  {"text": "Add up the speed for each leg: orbit, landing, way home"},
                  {"text": "Split the rocket into three stages that drop when empty; write Rocket stages"},
                  {"text": "Design four wide legs for a 15 degree slope; write Moon landing"},
                  {"text": "Plan the flight back and the hay for it; write Way home"},
                  {"text": "Write Rocket plan 2 with links to all three, mark Rocket plan 1 as replaced"}],
        "proposed_acceptance": POINTS, "risks": ["Hay burns slowly: test the fuel before the first launch"]})

    def tick(n, result):
        return ("update_steps", {"step": n, "done": True, "result": result})

    def write(title):
        return ("write_wiki", {"action": "write", "title": f"Rocket/{title}", "content": PAGES[title]})

    s.tools(tick(1, "One heavy piece, 2.1 of 18.1 km/s, no way home"))
    s.tools(tick(2, "9.4 + 5.9 + 2.8 = 18.1 km/s; 19.9 with 10% to spare"))
    s.tools(write("Rocket stages"), tick(3, "Saved [[Rocket stages]]"))
    s.tool("log_plan_item", {"kind": "workaround", "step": 4,
                             "text": "Legs 9 m apart don't fit through the barn door: they fold and open after launch"})
    s.tools(write("Moon landing"), tick(4, "Saved [[Moon landing]]"))
    s.tools(write("Way home"), tick(5, "Saved [[Way home]]"))
    s.tools(write("Rocket plan 2"), ("write_wiki", {"action": "append", "target": "Rocket plan 1", "content": "Replaced by [[Rocket plan 2]]."}),
            tick(6, "Saved [[Rocket plan 2]]"))
    s.text("Plan 1 was one heavy piece with 2.1 km/s. **Rocket plan 2** has three stages, 19.9 km/s and a way home. "
           "It is in the wiki with three new pages.", chunks=6)

    def points(call):
        """Tick every point with the evidence id of the pages just read."""
        text = "\n".join(str(m.get("content")) for m in call.messages)
        found = [re.search(r"\b(a[0-9a-f]{5})\b\W{1,4}" + re.escape(p[:30]), text) for p in POINTS]
        evidence = list(dict.fromkeys(re.findall(r"\bev[0-9a-f]{5,}\b", text)))[-1:]
        return Tools([("update_acceptance", {"ticks": [{"item": m[1], "met": True, "evidence": evidence} for m in found if m]})])

    s.tool("find_wiki", {"action": "read", "paths": [f"Rocket/{t}.md" for t in (*PAGES, "Rocket plan 1")]})
    s.fn(points)
    s.text("Checked against the pages: all five points hold.")
    s.when(user="[Plan check]", once=True).tool("report_plan_check", {"passed": True, "note": "Read the pages again: every point holds"})
    s.when(user="[Plan check]").text("The plan met its goal.")
    s.when(user=SUIT[:20], once=True).tool("ask_user", {"question": "Which colour for the Moon suits?", "scope": "project", "options": [
        {"label": "Patches"}, {"label": "Moon white"}, {"label": "Hay"}]})
    return s


def scene(page, film, base, sid, ids):
    page.goto(f"{base}/#open=library&graph=1")  # map without unlinked pages
    page.locator("button", has_text="Filters").locator("visible=true").first.click()
    page.locator("[data-toggle=orphans]").click()
    page.locator("button", has_text="Filters").locator("visible=true").first.click()
    page.locator("#doclib-modal [title^='Close']:visible, #doclib-modal [aria-label^='Close']:visible").first.click()
    page.evaluate("s => { location.hash = s }", sid)
    page.wait_for_timeout(1200)
    page.locator(".chat-type-btn").click()
    page.locator(".chat-type-box [data-type=plan]").click()
    page.locator(".chat-type-box [data-approval=ask]").click()
    page.keyboard.press("Escape")
    page.wait_for_timeout(3500)

    film.start("Plans")
    page.locator("#message").click()
    film.type("Why did our rocket plan fail? Make one that reaches the Moon", 16)
    page.keyboard.press("Enter")
    go = page.locator("button", has_text="Approve and run").locator("visible=true").first
    go.wait_for(timeout=15000)
    page.wait_for_timeout(1800)
    film.click(go)
    chip = page.locator(".plan-rail-chip:visible, .plan-rail-markers:visible").first
    chip.wait_for()
    if not page.locator(".plan-rail-open").count():
        film.click(chip)
    page.wait_for_selector("text=all five points hold", timeout=30000)
    page.wait_for_timeout(500)
    page.locator(".plan-rail-panel").get_by_text("barn door").locator("visible=true").first.evaluate(
        "e => e.scrollIntoView({ block: 'end', behavior: 'smooth' })")  # the workaround, under the ticked points
    page.wait_for_timeout(2300)

    film.title("Wiki")
    page.evaluate("location.hash = 'open=library&page=Rocket/Rocket plan 2.md'")
    link = page.locator(".cm-vpill[data-target='Rocket stages']").locator("visible=true").first
    link.wait_for(timeout=8000)
    page.wait_for_timeout(2100)
    film.click(link)
    page.wait_for_timeout(1700)
    page.evaluate("location.hash = 'open=library&graph=1'")
    page.wait_for_timeout(1700)

    film.title("Projects")
    page.evaluate("location.hash = 'open=projects'")
    page.wait_for_timeout(500)
    page.locator("[title*='ullscreen']:visible, [aria-label*='ullscreen']:visible").last.click()
    page.mouse.move(1450, 640)  # beside the cards: no hover
    page.wait_for_timeout(1900)
    for _ in range(20):
        page.mouse.wheel(0, 45)
        page.wait_for_timeout(70)
    page.wait_for_timeout(1300)
    film.click(page.get_by_text("Timeline", exact=True).locator("visible=true").first)
    page.wait_for_timeout(500)
    film.click(page.get_by_text("Building", exact=True).locator("visible=true").last)
    page.wait_for_timeout(900)
    film.click(page.get_by_text("Rocket to the Moon", exact=True).locator("visible=true").last)
    page.wait_for_timeout(500)
    film.park(1330, 640)
    page.wait_for_timeout(2200)
    film.stop()


def _page(browser, cookies: list[dict], w: int, h: int):
    """Signed-in page without floating boxes and the text cursor."""
    ctx = browser.new_context(viewport={"width": w, "height": h}, locale="en-GB")
    ctx.add_cookies(cookies)
    page = ctx.new_page()
    page.set_default_timeout(8000)
    page.add_init_script("document.addEventListener('DOMContentLoaded', () => { const s = document.createElement('style');"
                         "s.textContent = '.tour-hint, .chat-messenger, .cm-cursorLayer { display: none !important }'; document.head.append(s); })")
    return page


def still(page, base: str, sid: str, out: pathlib.Path) -> None:
    """The project board docked beside the finished chat."""
    page.goto(f"{base}/#{sid}")
    page.locator("text=all five points hold").first.wait_for()
    page.evaluate("location.hash = 'open=projects'")
    page.locator(".dockarea-menu-btn:visible").last.click()
    page.get_by_text("Dock left", exact=True).click()
    page.wait_for_timeout(2500)
    page.mouse.move(1300, 760)
    page.wait_for_timeout(600)
    Image.open(io.BytesIO(page.screenshot())).convert("RGB").save(out, quality=88, method=6)


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _chat(api: Api, url: str, project: str, name: str) -> str:
    made = api("POST", "/api/session", form={"name": name, "endpoint_url": url, "model": MODEL, "skip_validation": "true"})
    sid = made.get("id") or made["session"]["id"]
    api("POST", f"/api/projects/{project}/chats", {"session_id": sid})
    return sid


def record(out: pathlib.Path, home: pathlib.Path | None = None) -> dict:
    from tests.helpers.fake_llm_server import FakeLLMServer
    pictures = draw_all()
    data, port = pathlib.Path(tempfile.mkdtemp(prefix="outis-demo-")), _port()
    base = f"http://127.0.0.1:{port}"
    env = {**os.environ, "AUTH_ENABLED": "true", "OUTIS_DATA_DIR": str(data), "CHROMADB_PORT": "1",
           "DATABASE_URL": f"sqlite:///{data}/app.db", "PYTHONPATH": str(ROOT)}
    with open(data / "server.log", "w") as log:
        app = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)],
                               cwd=ROOT, env=env, stdout=log, stderr=log)
    model = None
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(base + "/api/health", timeout=2)
                break
            except OSError:
                time.sleep(0.5)
        api = Api(base)
        cookies = api.sign_in("outis")
        ids = seed(api, pictures)
        api("POST", "/api/auth/settings", {"lookout_mode": "off"})  # one scripted model: no second reader
        model = FakeLLMServer(script(), models=[MODEL], decode_tps=60, context=200_000).start()
        api("POST", "/api/model-endpoints", form={"name": "Local", "base_url": model.url, "skip_probe": "true", "pinned_models": MODEL})
        suits, sid = (_chat(api, model.url, ids["Rocket to the Moon"], name) for name in ("Moon suits", "To the Moon"))
        api.ask(suits, SUIT)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = _page(browser, cookies, W, H)
            film = Film(page)
            try:
                scene(page, film, base, sid, ids)
            except Exception:
                page.screenshot(path=str(out / "failed.png"))
                for call in model.script.calls[-1:]:
                    for r in call.tool_results:
                        print("tool:", str(r.get("content"))[:500], file=sys.stderr)
                raise
            if home:
                still(_page(browser, cookies, 1760, 990), base, sid, home)
            browser.close()
        return film.save(out / "outis.webp")
    finally:
        if model:
            model.stop()
        app.terminate()
        app.wait(10)
        shutil.rmtree(data, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=pathlib.Path, default=ROOT / "assets/demo")
    ap.add_argument("--still", type=pathlib.Path, help="also save a still of the board beside the chat, e.g. assets/branding/outis-home.webp")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    print(record(args.out, args.still))


if __name__ == "__main__":
    main()
