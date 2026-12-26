"""Browser test kit: pooled app server fixture, Chromium launch, login, theme, screenshots."""

import glob
import json
import os
import re
import time
from pathlib import Path

import pytest

from tests.helpers.polling import POLL_TIMEOUT, poll, poll_py  # noqa: F401

sync_api = pytest.importorskip("playwright.sync_api")


def _chromium_path():
    env = os.environ.get("OUTIS_TEST_CHROMIUM")
    if env and os.path.exists(env):
        return env
    pattern = os.path.expanduser(
        "~/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell")
    hits = sorted(glob.glob(pattern))
    return hits[-1] if hits else None


@pytest.fixture
def app_server(request, app_server_pool, _module_app_server):
    """App server; yields ``(base_url, data_dir)``."""
    forced = os.environ.get("OUTIS_TEST_APP_SERVER_SHARED", "")
    shared = forced == "1" or (forced != "0" and getattr(request.module, "APP_SERVER_SHARED", False))
    if shared:
        server = _module_app_server.get("server")
        if server is None or not app_server_pool.matches(server):
            if server is not None:
                app_server_pool.release(server)
            server = _module_app_server["server"] = app_server_pool.acquire()
        yield server.base, server.data
        return
    server = app_server_pool.acquire()
    try:
        yield server.base, server.data
    finally:
        app_server_pool.release(server)


@pytest.fixture
def app_server_fresh(tmp_path):
    """Fresh server in ``tmp_path``, outside pool; for pre-boot data files."""
    from tests.helpers.app_server_pool import STOP_TIMEOUT, spawn

    server = spawn(tmp_path, data=tmp_path / "data")
    try:
        server.wait_ready()
        yield server.base, server.data
    finally:
        server.stop()
        server.reap(STOP_TIMEOUT)


SHOTS = os.environ.get("OUTIS_UX_SHOTS", "")
RENDERER_JS = "document.querySelector('script[src*=\"chat/renderer.js\"]').getAttribute('src')"


# finite running animations / transitions, capped so a stuck one cannot hang a test
_ANIMATIONS_DONE_JS = """(cap) => Promise.race([
  Promise.all(document.getAnimations()
    .filter(a => a.playState === 'running' && Number.isFinite(a.effect?.getComputedTiming?.().endTime))
    .map(a => a.finished.catch(() => null))),
  new Promise(r => setTimeout(r, cap)),
]).then(() => document.getAnimations().filter(a => a.playState === 'running'
    && Number.isFinite(a.effect?.getComputedTiming?.().endTime)).length)"""


def wait_animations(page, cap_ms=2000):
    """Wait until finite CSS animations / transitions end (endless spinners ignored), at most
    ``cap_ms``; returns how many were still running."""
    return page.evaluate(_ANIMATIONS_DONE_JS, cap_ms)


def _shot(page, name, *, settle=0, full_page=False, prefix="", target=None, animations=True):
    """Screenshot to ``$OUTIS_UX_SHOTS/<prefix><name>.png`` when set; no-op otherwise.

    ``settle`` ms wait first; ``animations`` then waits for running transitions to end
    (``wait_animations``); ``target`` = locator to shoot instead of the page.
    """
    shots = os.environ.get("OUTIS_UX_SHOTS", "") or SHOTS
    if not shots:
        return
    Path(shots).mkdir(parents=True, exist_ok=True)
    if settle:
        page.wait_for_timeout(settle)
    if animations:
        wait_animations(page)
    name = str(name)
    path = str(Path(shots) / f"{prefix}{name}{'' if name.endswith('.png') else '.png'}")
    if target is not None:
        target.screenshot(path=path)
    else:
        page.screenshot(path=path, full_page=full_page)


def _server_theme(ctx, base, theme):
    """Server theme record to match ``theme`` (it wins over localStorage at boot): a shared server
    keeps the last test's pick otherwise. ``"dark"`` clears it (the default theme)."""
    value = None if theme == "dark" else (LIGHT if theme == "light" else theme)
    for attempt in range(3):
        try:
            ctx.request.put(base + "/api/prefs/theme", data={"value": value})
            return
        except Exception:
            if attempt == 2:
                raise


def theme_init_script(theme):
    """Init script saving ``theme`` (``"light"`` or a ``{"name", "colors"}`` dict) before the app boots."""
    value = LIGHT if theme == "light" else theme
    return "try { localStorage.setItem('outis-theme', " + json.dumps(json.dumps(value)) + "); } catch (e) {}"


def _theme(page, name):
    """Switch theme as picker does (saved)."""
    page.evaluate("""async (name) => {
      const m = await import('/static/js/ui/theme/index.js');
      m.save(name, m.THEMES[name]);
      m.applyColors(m.THEMES[name]);
    }""", name)
    page.wait_for_timeout(400)
    page.evaluate("""async (name) => {
      const m = await import('/static/js/ui/theme/index.js');
      m.applyColors(m.THEMES[name]);
    }""", name)


def _browser(p):
    chrome = _chromium_path()
    if not chrome:
        pytest.skip("no headless Chromium build")
    try:
        return p.chromium.launch(executable_path=chrome, args=["--disable-crash-reporter", "--no-zygote", "--disable-gpu"])
    except Exception as exc:
        pytest.skip(f"Chromium does not start here: {exc}")


HINT_SEEN_SCRIPT = "try { localStorage.setItem('outis-hint-drag-to-snap-seen', '1'); } catch (e) {}"
PCARD_OPEN_SCRIPT = "try { localStorage.setItem('outis.vault.pcardFolded', '0'); } catch (e) {}"


ADMIN_USER = "admin"
ADMIN_PASSWORD = "Smoke-pass-123!"


class _RequestOnly:
    """APIRequestContext seen as a context (``.request``, ``storage_state``)."""

    def __init__(self, request):
        self.request = request

    def storage_state(self):
        return self.request.storage_state()


_LOGIN_COOKIES = {}
LOGIN_LIMIT_WAIT_S = 65


def _post(ctx, url, creds):
    for attempt in range(3):
        try:
            return ctx.request.post(url, data=creds)
        except Exception:
            if attempt == 2:
                raise
    return None


def _authenticated(ctx, base):
    try:
        return bool(ctx.request.get(base + "/api/auth/status").json().get("authenticated"))
    except Exception:
        return False


def _setup_admin(ctx, base):
    """First-run admin (no-op once set up); the context stays logged out."""
    if not hasattr(ctx, "request"):
        ctx = _RequestOnly(ctx)
    _post(ctx, base + "/api/auth/setup", {"username": ADMIN_USER, "password": ADMIN_PASSWORD})


def _login(ctx, base, user=ADMIN_USER, password=ADMIN_PASSWORD):
    """Set up (first run) and log in; ``ctx`` = BrowserContext or APIRequestContext.

    Rides out the login limiter (429) on shared servers with the last good cookies.
    """
    # One-time tour hint steals Escape under load.
    if hasattr(ctx, "add_init_script"):
        ctx.add_init_script(HINT_SEEN_SCRIPT)
        ctx.add_init_script(PCARD_OPEN_SCRIPT)
    if not hasattr(ctx, "request"):
        ctx = _RequestOnly(ctx)
    creds = {"username": user, "password": password}
    _post(ctx, base + "/api/auth/setup", creds)
    deadline = None
    while True:
        resp = _post(ctx, base + "/api/auth/login", creds)
        if resp is None or resp.status != 429:
            break
        cached = _LOGIN_COOKIES.get((base, user))
        if cached and hasattr(ctx, "add_cookies"):
            ctx.add_cookies(cached)
            if _authenticated(ctx, base):
                return
        deadline = deadline or time.monotonic() + LOGIN_LIMIT_WAIT_S
        if time.monotonic() > deadline:
            break
        time.sleep(2)
    if resp is not None and resp.ok:
        try:
            _LOGIN_COOKIES[(base, user)] = ctx.storage_state()["cookies"]
        except Exception:
            pass


LIGHT = {"name": "light", "colors": {"bg": "#f3f5f7", "fg": "#26313a", "panel": "#ffffff",
                                     "border": "#cbd3da", "red": "#b34d5c"}}


VIEWPORTS = {"desk": {"width": 1280, "height": 900}, "phone": {"width": 390, "height": 844}}
PHONE_CONTEXT = {"is_mobile": True, "has_touch": True}
FAIL_ON = ("pageerror", "console", "5xx")
_CONSOLE_NOISE = (re.compile(r"^Failed to load resource: the server responded with a status of \d{3}"),)


def _allowed(text, allow):
    for pattern in allow:
        if isinstance(pattern, re.Pattern) and pattern.search(text):
            return True
        if isinstance(pattern, str) and pattern in text:
            return True
    return False


class _ErrorView:
    """``App.errors``: list-like, always current."""

    def __init__(self, app):
        self._app = app

    def append(self, text):
        self._app._note("pageerror", str(text))

    def __iter__(self):
        return iter(self._app._filtered())

    def __len__(self):
        return len(self._app._filtered())

    def __getitem__(self, index):
        return self._app._filtered()[index]

    def __bool__(self):
        return bool(self._app._filtered())

    def __eq__(self, other):
        return self._app._filtered() == (list(other) if isinstance(other, (list, tuple, _ErrorView)) else other)

    def __repr__(self):
        return repr(self._app._filtered())


class App:
    """Logged-in app page: ``page``, ``ctx``, ``base``, ``errors``, ``api()``.

    ``errors`` lists what ``fail_on`` watches (``pageerror``, ``console`` error
    lines, ``5xx`` responses) minus ``allow`` matches (substring or regex);
    ``check()`` (and leaving ``with``) fails on any.
    """

    def __init__(self, ctx, page, base, fail_on, allow):
        self.ctx, self.page, self.base = ctx, page, base.rstrip("/")
        self.fail_on, self.allow = tuple(fail_on), tuple(allow)
        self.all_errors = []
        self.watch(page)

    def watch(self, page):
        """Collect ``page``'s errors here too (a popup, a page of another context)."""
        page.on("pageerror", lambda e: self._note("pageerror", str(e)))
        page.on("console", self._console)
        page.on("response", self._response)
        return page

    def new_page(self, path="/", wait_until="networkidle"):
        """Second page in this context (same login), watched; ``path=None`` = no navigation."""
        page = self.watch(self.ctx.new_page())
        if path is not None:
            page.goto(self.base + path, wait_until=wait_until)
        return page

    def _note(self, kind, text):
        self.all_errors.append((kind, text))

    def _console(self, msg):
        if msg.type == "error" and not any(p.search(msg.text) for p in _CONSOLE_NOISE):
            self._note("console", msg.text)

    def _response(self, resp):
        if resp.status >= 500:
            self._note("5xx", f"{resp.request.method} {resp.url} -> {resp.status}")

    @property
    def errors(self):
        """Live view (re-filtered on each read); ``append(text)`` notes a page error from another page."""
        return _ErrorView(self)

    def _filtered(self):
        return [f"{kind}: {text}" for kind, text in self.all_errors
                if kind in self.fail_on and not _allowed(text, self.allow)]

    def check(self):
        assert not self.errors, "page errors:\n" + "\n".join(self.errors)

    def goto(self, path="/", wait_until="networkidle"):
        self.page.goto(self.base + path, wait_until=wait_until)
        return self.page

    def api(self, method, path, body=None, *, form=None, multipart=None, params=None, headers=None, ok=True):
        """JSON (else text) of ``METHOD base+path``; ``body`` goes as JSON. Asserts 2xx unless ``ok=False``."""
        kwargs = {}
        if body is not None:
            kwargs["data"] = json.dumps(body)
            kwargs["headers"] = {"Content-Type": "application/json", **(headers or {})}
        elif headers:
            kwargs["headers"] = headers
        if form is not None:
            kwargs["form"] = form
        if multipart is not None:
            kwargs["multipart"] = multipart
        if params is not None:
            kwargs["params"] = params
        resp = getattr(self.ctx.request, method.lower())(self.base + path, **kwargs)
        if ok:
            assert resp.ok, (method, path, resp.status, resp.text()[:500])
        try:
            return resp.json()
        except Exception:
            return resp.text()

    def close(self):
        try:
            self.ctx.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, *exc):
        try:
            if exc_type is None:
                self.check()
        finally:
            self.close()


RESOURCE_BUFFER_SCRIPT = "performance.setResourceTimingBufferSize(5000);"


def wide_resource_buffer(ctx):
    """Give every page of ``ctx`` a resource-timing buffer that holds all app modules; returns ``ctx``."""
    ctx.add_init_script(RESOURCE_BUFFER_SCRIPT)
    return ctx


def open_app(browser, base, viewport="desk", path="/", theme=None, fail_on=FAIL_ON, allow=(), *,
             login=True, user=ADMIN_USER, password=ADMIN_PASSWORD, wait_until="networkidle",
             init_scripts=(), **context):
    """New context + page, logged in, at ``base + path`` (``path=None``: no navigation yet).

    ``viewport``: ``"desk"`` (1280x900), ``"phone"`` (390x844, touch, mobile), a dict or ``(w, h)``.
    ``theme``: ``"light"`` / theme dict saved before boot, or another preset name applied after load;
    ``"light"`` / ``"dark"`` / dict also set the server's theme record (logged-in only).
    ``user`` / ``password``: log in as another (existing) user; a second ``open_app`` call is a
    second, separate session. ``login="form"``: first-run setup done but no session, so the app shows
    its login page; ``login=False``: nothing (the test drives setup and login itself).
    Extra keyword args go to ``browser.new_context``. Not for pages without the app shell (setContent
    harnesses).
    """
    if isinstance(viewport, str):
        if viewport == "phone":
            context = {**PHONE_CONTEXT, **context}
        viewport = VIEWPORTS[viewport]
    elif isinstance(viewport, (tuple, list)):
        viewport = {"width": viewport[0], "height": viewport[1]}
    ctx = wide_resource_buffer(browser.new_context(viewport=viewport, **context))
    for script in init_scripts:
        ctx.add_init_script(script)
    if theme == "light" or isinstance(theme, dict):
        ctx.add_init_script(theme_init_script(theme))
    page = ctx.new_page()
    app = App(ctx, page, base, fail_on, allow)
    if login == "form":
        _setup_admin(ctx, base)
    elif login:
        _login(ctx, base, user, password)
        if theme in ("light", "dark") or isinstance(theme, dict):
            _server_theme(ctx, base, theme)
    if path is not None:
        app.goto(path, wait_until=wait_until)
        if isinstance(theme, str) and theme not in ("light", "dark"):
            _theme(page, theme)
    return app
