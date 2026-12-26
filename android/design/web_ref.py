"""Reference screenshots of the Outis web at phone width (390x844) for the Android design review.

Run both in the same shell (the sandbox gives each command its own network). Writes <out>/<screen>.png.
On a loaded machine page loads use domcontentloaded plus fixed waits.
"""
import sys

from playwright.sync_api import sync_playwright

BASE, OUT = sys.argv[1], sys.argv[2]


def shot(page, name, wait=1500):
    page.wait_for_timeout(wait)
    page.screenshot(path=f"{OUT}/{name}.png")
    print("saved", name, flush=True)


def go_home(page):
    page.goto(BASE + "/", wait_until="domcontentloaded")
    page.wait_for_timeout(4000)


def js(page, code):
    try:
        page.evaluate(code)
    except Exception as e:
        print("skip:", e)


with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    page = ctx.new_page()
    page.set_default_timeout(60000)
    page.goto(BASE + "/login", wait_until="domcontentloaded")
    page.wait_for_timeout(2000)
    shot(page, "login", 500)
    page.fill("#username", "e2e")
    page.fill("#password", "e2e-test-pass-123")
    page.keyboard.press("Enter")
    page.wait_for_timeout(6000)
    go_home(page)
    shot(page, "dashboard")
    page.mouse.click(364, 27)
    shot(page, "sidebar", 2000)
    try:
        page.get_by_text("E2E Hello chat").first.click()
        shot(page, "chat_messages", 4000)
        page.click("#message")
        page.keyboard.type("/")
        shot(page, "composer_popup")
    except Exception as e:
        print("skip chat:", e)
    for key, name in [("tasks", "tasks_list"), ("calendar", "tasks_calendar"), ("notes", "notes"), ("email", "email"),
                      ("memory", "memory"), ("projects", "projects"), ("automations", "automations"), ("library", "library"),
                      ("entities", "entities"), ("workspace", "workspace")]:
        go_home(page)
        js(page, f"import('/static/js/ui/window/registry.js').then(m => m.openWindow('{key}'))")
        shot(page, name, 3000)
    for settings_page, name in [("general", "settings"), ("notifications", "settings_notifications")]:
        go_home(page)
        js(page, f"import('/static/js/settings/toolSettings.js').then(m => m.openSettingsPage('{settings_page}'))")
        shot(page, name, 3000)
    browser.close()
