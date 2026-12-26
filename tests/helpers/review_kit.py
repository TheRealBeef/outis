"""Review kit: a launched app + scripted model + seeded data, configured like the browser tests.

For review / jank / screenshot passes outside the test suite (and for tests that
need the whole stack). Uses ``app_server_pool.spawn`` (``server_env`` +
``TEST_SETTINGS`` merge: no internet search, boot work off), ``FakeLLMServer``
(internal side calls answered) and ``ApiSeeder``, so a pass sees the same app
the tests see instead of a hand-rolled server with a different config.

    with ReviewKit(tmp_dir, script=Script().text("Hello")) as kit, sync_playwright() as p:
        browser = p.chromium.launch()
        app = kit.open(browser, viewport="phone")       # open_app, logged in
        sid = kit.seed(app).chat("Trip", turns=[("user", "plan it")])
        ...

CLI (manual look): ``python -m tests.helpers.review_kit --root <dir> [--reply TEXT]``
prints the app URL, admin login and model URL, then serves until Ctrl-C.
Limits: one app server and one model per kit; data lives under ``root``.
"""

from __future__ import annotations

import argparse
import os
import time
import urllib.request
from pathlib import Path

from tests.helpers.app_server_pool import BOOT_TIMEOUT, STOP_TIMEOUT, spawn
from tests.helpers.browser import ADMIN_PASSWORD, ADMIN_USER, open_app
from tests.helpers.fake_llm import Script
from tests.helpers.fake_llm_server import FakeLLMServer
from tests.helpers.seed import FAKE_MODEL, ApiSeeder


class ReviewKit:
    def __init__(self, root, *, script: Script | None = None, flavour: str = "openai", env: dict | None = None,
                 models=(FAKE_MODEL,), **model_kw):
        self.root = Path(root)
        self.model = FakeLLMServer(script, models=models, flavour=flavour, **model_kw)
        self.env = dict(env or {})
        self.server = None

    @property
    def base(self) -> str:
        return self.server.base

    @property
    def data(self) -> Path:
        return self.server.data

    def start(self) -> "ReviewKit":
        self.model.start()
        environ = {**os.environ, **self.env}
        environ.pop("APP_PORT", None)
        self.server = spawn(self.root, environ)
        deadline = time.monotonic() + BOOT_TIMEOUT
        while True:
            try:
                urllib.request.urlopen(self.base + "/login", timeout=2)
                break
            except Exception:
                if self.server.proc.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("app server did not start:\n" + self.server.log_tail(2000))
                time.sleep(0.1)
        return self

    def stop(self) -> None:
        if self.server is not None:
            self.server.stop()
            self.server.reap(STOP_TIMEOUT)
            self.server = None
        self.model.stop()

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()

    def seed(self, ctx) -> ApiSeeder:
        """Seeder on ``ctx`` (App / context / request context) with the fake model as endpoint."""
        seeder = ApiSeeder(ctx, self.base, self.data)
        if not getattr(self, "_endpoint_added", False):
            seeder.endpoint(self.model.url, self.model.models[0])
            self._endpoint_added = True
        seeder.endpoint_url, seeder.model = self.model.url, self.model.models[0]
        return seeder

    def open(self, browser, **kw):
        """``open_app`` on this kit's server (logged in as admin)."""
        app = open_app(browser, self.base, **kw)
        self.seed(app)
        return app


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Launch the app with a scripted model for a manual review.")
    parser.add_argument("--root", required=True, help="directory for the data dir and server log")
    parser.add_argument("--reply", default="Done.", help="model answer")
    parser.add_argument("--flavour", default="openai", choices=("openai", "llamacpp", "ninfer"))
    args = parser.parse_args(argv)
    from playwright.sync_api import sync_playwright
    with ReviewKit(args.root, script=Script(default=args.reply), flavour=args.flavour) as kit, \
            sync_playwright() as p:
        request = p.request.new_context(base_url=kit.base)
        kit.seed(ApiSeeder(request, kit.base, kit.data).login().request)
        print(f"app   {kit.base}  ({ADMIN_USER} / {ADMIN_PASSWORD})", flush=True)
        print(f"model {kit.model.url}  data {kit.data}", flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
