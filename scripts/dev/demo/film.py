"""Record a page to an animated WebP: a drawn pointer, human typing, waits without change cut short."""
from __future__ import annotations

import base64
import io
import pathlib

from PIL import Image

W, H = 1640, 940  # wide enough for the plan panel beside the chat
OUT_W = 1280
STILL_MS = 2200  # longest hold on an unchanged picture
STEP_MS = 80  # shortest frame
SPEED = 1.2

POINTER = """() => { if (document.getElementById('film-ptr')) return;
  const d = document.createElement('div'); d.id = 'film-ptr';
  d.style.cssText = 'position:fixed;left:0;top:0;z-index:2147483647;pointer-events:none;transition:transform .3s cubic-bezier(.3,.1,.2,1);transform:translate(900px,640px)';
  d.innerHTML = '<svg width="30" height="30" viewBox="0 0 24 24"><path d="M4 2l15 12-7 1 4 7-3 1.5-4-7-5 5z" fill="#fff" stroke="#111" stroke-width="1.4"/></svg>';
  document.body.appendChild(d); }"""


TITLE = """(title) => { document.getElementById('film-title')?.remove();
  const d = document.createElement('div'); d.id = 'film-title'; d.textContent = title;
  d.style.cssText = 'position:fixed;right:44px;bottom:14px;z-index:2147483646;pointer-events:none;padding:10px 22px 12px;border-radius:10px;'
    + 'background:var(--red);color:#fff;box-shadow:0 4px 18px rgba(0,0,0,.45);font:800 32px/1.15 var(--font-heading);transform-origin:100% 100%';
  document.body.appendChild(d);
  d.animate([{ transform: 'translateX(140%)' }, { transform: 'translateX(0) scale(1.35)', offset: .45 },
    { transform: 'scale(1.35)', offset: .75 }, { transform: 'scale(1)' }], { duration: 1000, easing: 'ease-out' }); }"""


class Film:
    def __init__(self, page):
        self.page, self.frames, self.done = page, [], False
        self.cdp = page.context.new_cdp_session(page)
        self.cdp.on("Page.screencastFrame", self._frame)

    def _frame(self, ev):
        self.frames.append((ev["metadata"]["timestamp"], base64.b64decode(ev["data"])))
        if not self.done:
            self.cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})

    def start(self, title: str):
        self.page.evaluate(POINTER)
        self.cdp.send("Page.startScreencast", {"format": "png", "maxWidth": W, "maxHeight": H})
        self.title(title)

    def title(self, text: str):
        """New corner title; it slides in large, then settles."""
        self.page.evaluate(TITLE, text)

    def stop(self):
        self.page.wait_for_timeout(300)
        self.done = True
        self.cdp.send("Page.stopScreencast")

    def point(self, target):
        """Pointer to a locator's middle."""
        target.scroll_into_view_if_needed()
        box = target.bounding_box()
        self.park(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    def park(self, x: float, y: float):
        """Pointer to a place of the page."""
        self.page.evaluate("([x, y]) => { document.getElementById('film-ptr').style.transform = `translate(${x}px, ${y}px)`; }", [x, y])
        self.page.wait_for_timeout(380)
        self.page.mouse.move(x, y)

    def click(self, target):
        self.point(target)
        target.click()

    def type(self, text: str, delay: int = 38):
        self.page.keyboard.type(text, delay=delay)

    def save(self, out: pathlib.Path, *, quality: int = 80, end_ms: int = 1300) -> dict:
        shots, times = [], []
        for ts, png in self.frames:
            if times and (ts - times[-1]) * 1000 < STEP_MS:
                shots[-1] = png
                continue
            shots.append(png)
            times.append(ts)
        size = (OUT_W, round(H * OUT_W / W))
        pics = [Image.open(io.BytesIO(s)).convert("RGB").resize(size, Image.LANCZOS) for s in shots]
        hold = [int(min(STILL_MS, int((b - a) * 1000)) / SPEED) for a, b in zip(times, times[1:])] + [end_ms]
        pics[0].save(out, save_all=True, append_images=pics[1:], duration=hold, loop=0, quality=quality, method=4)
        return {"frames": len(pics), "seconds": round(sum(hold) / 1000, 1), "kb": out.stat().st_size // 1024}
